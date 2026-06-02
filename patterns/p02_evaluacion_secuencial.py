"""
Patrón 2: Evaluación Secuencial (Multi-Agent Sequential)
=========================================================
Cuatro agentes especializados evalúan un ensayo universitario en secuencia fija.
Cada agente solo evalúa su dimensión — ninguno intenta "ver todo".

Flujo:
  VerificadorFormato → AnalizadorContenido → RevisorGramatica → Sintetizador

Diferenciación de modelos:
  Agentes 1-3  →  Claude Haiku  (temperatura 0.1, JSON estructurado, barato y rápido)
  Agente 4     →  Claude Sonnet (temperatura 0.3, Markdown pedagógico, mejor redacción)

Equivalencias Haystack/OpenAI → Anthropic SDK puro:
  OpenAIGenerator(model="gpt-4o-mini", temperature=0.1, json_object) → Haiku, temp=0.1
  OpenAIGenerator(model="gpt-4o",      temperature=0.3)              → Sonnet, temp=0.3
  PromptBuilder(template="{{var}}")                                   → system + user msg
  Pipeline.connect("llm.replies", "next_prompt.var")                 → contexto acumulado
"""
import json

from core.client import get_client, DEFAULT_MODEL
from core.component import Component
from core.observabilidad import registrar_scores_patron2
from core.pipeline import Pipeline


MODEL_EVALUACION = "claude-haiku-4-5-20251001"

# ---------------------------------------------------------------------------
# Constantes reutilizables
# ---------------------------------------------------------------------------

RUBRICA_DEFAULT = """\
- Formato (20%): Mínimo 150 palabras, uso correcto de normas APA,
  estructura clara (introducción, desarrollo, conclusión).
- Contenido (50%): Tesis clara, argumentos sólidos respaldados por evidencia,
  análisis crítico (no solo opinión personal).
- Gramática y Estilo (30%): Ortografía impecable, sintaxis correcta,
  tono académico formal (evitar "yo creo" o "en mi opinión").\
"""

ENSAYO_EJEMPLO = """\
La inteligencia artificial en la educacion.
La IA esta cambiando todo. En mi opinion es buena porque ayuda a los estudiantes.
Por ejemplo, ChatGPT puede hacer tareas. Esto es util.
Sin embargo, algunos dicen que es trampa. Yo creo que no, porque aprendes mas rapido.
En conclusion, la IA es el futuro de las escuelas y todos deberian usarla sin limites.\
"""


# ---------------------------------------------------------------------------
# Helper: llamada a un agente evaluador con Haiku
# ---------------------------------------------------------------------------

def _evaluar(system_prompt: str, prompt_usuario: str) -> str:
    """
    Llama a Claude Haiku con temperatura baja para salida JSON consistente.
    Equivalente a OpenAIGenerator(model='gpt-4o-mini', temperature=0.1, json_object).
    """
    response = get_client().messages.create(
        model=MODEL_EVALUACION,
        max_tokens=512,
        temperature=0.1,
        system=[{"type": "text", "text": system_prompt, "cache_control": {"type": "ephemeral"}}],
        messages=[{"role": "user", "content": prompt_usuario}],
    )
    texto = response.content[0].text.strip()
    if "```" in texto:
        inicio = texto.find("{")
        fin = texto.rfind("}") + 1
        texto = texto[inicio:fin]
    return texto


def _parsear_json(texto: str, fallback: dict) -> dict:
    try:
        return json.loads(texto)
    except json.JSONDecodeError:
        return fallback


# ---------------------------------------------------------------------------
# Agente 1: Verificador de Formato y Estructura
# ---------------------------------------------------------------------------

class VerificadorFormato(Component):
    """
    Evalúa ÚNICAMENTE formato y estructura académica.
    No evalúa contenido ni gramática.
    """

    _SYSTEM = """\
Eres un evaluador estricto de formato académico universitario.
Analiza el ensayo basándote ÚNICAMENTE en los criterios de formato de la rúbrica.
No evalúes contenido, argumentos ni gramática.

Devuelve ÚNICAMENTE un JSON válido sin markdown con esta estructura exacta:
{
  "score": <número entero del 1 al 10>,
  "issues": ["problema de formato específico 1", "problema 2"],
  "feedback": "Comentario breve y constructivo sobre el formato"
}\
"""

    def run(self, ensayo: str, rubrica: str = RUBRICA_DEFAULT, **_) -> dict:
        prompt = f"Rúbrica de Formato:\n{rubrica}\n\nEnsayo del estudiante:\n{ensayo}"
        texto = _evaluar(self._SYSTEM, prompt)
        resultado = _parsear_json(texto, {"score": 5, "issues": [], "feedback": texto})
        return {"eval_formato": resultado, "score_formato": resultado.get("score", 5)}


# ---------------------------------------------------------------------------
# Agente 2: Analizador de Contenido y Argumentación
# ---------------------------------------------------------------------------

class AnalizadorContenido(Component):
    """
    Evalúa ÚNICAMENTE contenido, tesis y calidad de argumentación.
    Opera de forma independiente — no lee la evaluación de formato.
    """

    _SYSTEM = """\
Eres un evaluador experto en contenido y argumentación académica universitaria.
Analiza el ensayo basándote ÚNICAMENTE en los criterios de contenido de la rúbrica.
No evalúes gramática ni formato estructural.

Devuelve ÚNICAMENTE un JSON válido sin markdown con esta estructura exacta:
{
  "score": <número entero del 1 al 10>,
  "strengths": ["fortaleza argumentativa 1", "fortaleza 2"],
  "weaknesses": ["debilidad o falacia lógica 1", "debilidad 2"],
  "feedback": "Comentario breve sobre la solidez del argumento"
}\
"""

    def run(self, ensayo: str, rubrica: str = RUBRICA_DEFAULT, **_) -> dict:
        prompt = f"Rúbrica de Contenido:\n{rubrica}\n\nEnsayo del estudiante:\n{ensayo}"
        texto = _evaluar(self._SYSTEM, prompt)
        resultado = _parsear_json(texto, {"score": 5, "strengths": [], "weaknesses": [], "feedback": texto})
        return {"eval_contenido": resultado, "score_contenido": resultado.get("score", 5)}


# ---------------------------------------------------------------------------
# Agente 3: Revisor de Gramática y Estilo
# ---------------------------------------------------------------------------

class RevisorGramatica(Component):
    """
    Evalúa ÚNICAMENTE gramática, ortografía y tono académico.
    Opera de forma independiente — no lee evaluaciones previas.
    """

    _SYSTEM = """\
Eres un corrector de estilo académico profesional para nivel universitario.
Analiza el ensayo basándote ÚNICAMENTE en gramática, ortografía y tono formal.
No evalúes contenido ni formato estructural.

Devuelve ÚNICAMENTE un JSON válido sin markdown con esta estructura exacta:
{
  "score": <número entero del 1 al 10>,
  "corrections": [
    "Error específico → Corrección propuesta (ej: 'esta cambiando' → 'está cambiando')"
  ],
  "feedback": "Comentario breve sobre el tono académico del texto"
}
Lista máximo 3 errores más críticos para no abrumar al estudiante.\
"""

    def run(self, ensayo: str, rubrica: str = RUBRICA_DEFAULT, **_) -> dict:
        prompt = f"Rúbrica de Gramática y Estilo:\n{rubrica}\n\nEnsayo del estudiante:\n{ensayo}"
        texto = _evaluar(self._SYSTEM, prompt)
        resultado = _parsear_json(texto, {"score": 5, "corrections": [], "feedback": texto})
        return {"eval_gramatica": resultado, "score_gramatica": resultado.get("score", 5)}


# ---------------------------------------------------------------------------
# Agente 4: Sintetizador — El "Profesor"
# ---------------------------------------------------------------------------

class Sintetizador(Component):
    """
    Consolida las tres evaluaciones en un informe pedagógico Markdown.
    Usa Claude Sonnet (temperatura 0.3) para mejor redacción empática.

    Equivalente al OpenAIGenerator(model='gpt-4o', temperature=0.3) del Haystack original.
    """

    _SYSTEM = """\
Eres un profesor universitario empático pero riguroso.
Consolidarás las evaluaciones de tres especialistas en un único reporte formativo para el estudiante.
Usa Markdown. Mantén tono constructivo, profesional y motivador.\
"""

    def run(
        self,
        eval_formato: dict,
        eval_contenido: dict,
        eval_gramatica: dict,
        score_formato: int = 5,
        score_contenido: int = 5,
        score_gramatica: int = 5,
        eval_plagio: dict | None = None,
        **_,
    ) -> dict:
        # Calificación ponderada calculada en Python — nunca dejamos que el LLM haga matemáticas
        ponderada = round(score_formato * 0.20 + score_contenido * 0.50 + score_gramatica * 0.30, 1)

        # Sección de integridad académica — solo se incluye cuando el análisis de plagio está presente
        seccion_plagio = ""
        instruccion_plagio = ""
        if eval_plagio:
            riesgo = eval_plagio.get("riesgo_plagio", "bajo")
            seccion_plagio = f"\nANÁLISIS DE INTEGRIDAD ACADÉMICA:\n{json.dumps(eval_plagio, ensure_ascii=False, indent=2)}\n"
            if riesgo in ("medio", "alto"):
                instruccion_plagio = (
                    "\n0. **⚠ Integridad Académica** — El análisis detectó indicadores de riesgo "
                    f"**{riesgo}**. Menciona brevemente los fragmentos sospechosos y recuerda "
                    "al estudiante las políticas de honestidad académica, con tono formativo "
                    "(no acusatorio). Indica que es un análisis automático, no una conclusión definitiva."
                )

        prompt = f"""\
Consolida estas evaluaciones en un reporte formativo para el estudiante.

EVALUACIÓN DE FORMATO (20%):
{json.dumps(eval_formato, ensure_ascii=False, indent=2)}

EVALUACIÓN DE CONTENIDO (50%):
{json.dumps(eval_contenido, ensure_ascii=False, indent=2)}

EVALUACIÓN DE GRAMÁTICA Y ESTILO (30%):
{json.dumps(eval_gramatica, ensure_ascii=False, indent=2)}{seccion_plagio}

Genera el reporte en Markdown con estas secciones en este orden:{instruccion_plagio}
1. **Saludo y comentario general** (1-2 oraciones alentadoras sobre el esfuerzo del estudiante).
2. **Calificación Final** — Muestra el cálculo ponderado:
   Formato {score_formato}/10 × 20% + Contenido {score_contenido}/10 × 50% + Gramática {score_gramatica}/10 × 30% = **{ponderada}/10**
3. **Puntos Fuertes** (viñetas con lo que el estudiante hizo bien).
4. **Áreas de Mejora Accionables** (viñetas específicas — dile CÓMO mejorar, no solo qué mejorar).
5. **Próximo Paso** (una tarea concreta y realista para la siguiente versión del ensayo).\
"""

        response = get_client().messages.create(
            model=DEFAULT_MODEL,
            max_tokens=1024,
            temperature=0.3,
            system=[{"type": "text", "text": self._SYSTEM, "cache_control": {"type": "ephemeral"}}],
            messages=[{"role": "user", "content": prompt}],
        )

        return {"feedback_final": response.content[0].text}


# ---------------------------------------------------------------------------
# Pipeline factory
# ---------------------------------------------------------------------------

def crear_pipeline_evaluacion() -> Pipeline:
    """
    Construye el pipeline de evaluación secuencial.

    Traducción de Haystack:
      evaluation_pipeline.add_component(...)  →  Pipeline.add(...)
      pipeline.connect("a.replies", "b.var")  →  contexto acumulado automáticamente
    """
    return (
        Pipeline("evaluacion_ensayo")
        .add("formato",   VerificadorFormato())
        .add("contenido", AnalizadorContenido())
        .add("gramatica", RevisorGramatica())
        .add("sintesis",  Sintetizador())
    )


# ---------------------------------------------------------------------------
# Demo interactiva
# ---------------------------------------------------------------------------

def demo_evaluacion():
    print("=== Patrón 2: Evaluación Secuencial ===")
    print("Modelos: Haiku (evaluadores 1-3) | Sonnet (sintetizador)")
    print()

    opcion = input("¿Usar ensayo de ejemplo? [S/n]: ").strip().lower()
    if opcion in ("n", "no"):
        print("Pega el ensayo a evaluar. Escribe 'FIN' en una línea aparte cuando termines:\n")
        lineas = []
        while True:
            linea = input()
            if linea.strip().upper() == "FIN":
                break
            lineas.append(linea)
        ensayo = "\n".join(lineas).strip()
    else:
        ensayo = ENSAYO_EJEMPLO
        print(f"Usando ensayo de ejemplo:\n{ensayo}\n")

    if not ensayo:
        print("No se proporcionó texto.")
        return

    rubrica_opcion = input("¿Usar rúbrica por defecto? [S/n]: ").strip().lower()
    rubrica = RUBRICA_DEFAULT if rubrica_opcion not in ("n", "no") else input("Pega tu rúbrica:\n")

    print("\nEvaluando en 4 etapas...")
    print("  [1/4] Formato y estructura    (Haiku)")
    print("  [2/4] Contenido y argumentos  (Haiku)")
    print("  [3/4] Gramática y estilo       (Haiku)")
    print("  [4/4] Síntesis pedagógica     (Sonnet)\n")

    pipeline = crear_pipeline_evaluacion()
    resultado = pipeline.run(ensayo=ensayo, rubrica=rubrica)
    registrar_scores_patron2(resultado)

    scores = {
        "Formato":   resultado.get("score_formato", "?"),
        "Contenido": resultado.get("score_contenido", "?"),
        "Gramática": resultado.get("score_gramatica", "?"),
    }
    print(f"Scores intermedios → {scores}\n")
    print("=" * 60)
    print("REPORTE FINAL PARA EL ESTUDIANTE")
    print("=" * 60)
    print(resultado["feedback_final"])
    print("=" * 60)


# =============================================================================
# EXTENSIONES DE PLATAFORMA
# =============================================================================
# Tres componentes que llevan el Patrón 2 de script a servicio de producción:
#   RubricaLoader       — Componente 0: carga rúbrica por assignment_id
#   VerificadorPlagio   — Componente 1: análisis heurístico de integridad académica
#   GuardadorEvaluacion — Componente 7: persiste resultado en Qdrant
# =============================================================================

# ---------------------------------------------------------------------------
# Componente 0: Cargador de Rúbricas dinámico
# ---------------------------------------------------------------------------

# Rúbricas por asignatura — en producción: consulta PostgreSQL o un ORM
RUBRICA_STORE: dict[str, str] = {
    "ensayo_general": RUBRICA_DEFAULT,
    "historia_arte_renacimiento": """\
- Contexto histórico (25%): Ubicación temporal y geográfica del período, mecenazgo.
- Análisis de obras (45%): Descripción formal, iconografía y relación con el contexto.
- Fuentes primarias (20%): Citas de tratadistas del período (Vasari, Alberti, etc.).
- Redacción académica (10%): Tono formal, mínimo 500 palabras, citas en Chicago Author-Date.\
""",
    "filosofia_etica": """\
- Presentación del problema ético (20%): Definición clara del dilema moral.
- Argumentación filosófica (50%): Aplicación rigurosa de al menos 2 teorías éticas.
- Refutación de objeciones (20%): Consideración y respuesta a posturas contrarias.
- Formato APA 7 (10%): Citas en texto y bibliografía correctas.\
""",
}


class RubricaLoader(Component):
    """
    Carga la rúbrica de evaluación por assignment_id.
    En producción: consulta PostgreSQL/Django ORM.
    En demo: diccionario RUBRICA_STORE en memoria.

    Permite que un mismo pipeline evalúe cualquier asignatura sin modificar
    los agentes evaluadores — solo cambia el assignment_id en pipeline.run().
    """

    def __init__(self, store: dict[str, str] | None = None):
        self.store = store or RUBRICA_STORE

    def run(self, assignment_id: str = "ensayo_general", **_) -> dict:
        rubrica = self.store.get(assignment_id, RUBRICA_DEFAULT)
        return {"rubrica": rubrica, "assignment_id": assignment_id}


# ---------------------------------------------------------------------------
# Componente 1: Verificador de Plagio / Integridad Académica
# ---------------------------------------------------------------------------

class VerificadorPlagio(Component):
    """
    Analiza el ensayo en busca de indicadores de plagio o generación por IA.

    IMPORTANTE — Limitaciones honestas:
    - Es análisis heurístico basado en patrones lingüísticos, NO consulta bases de datos.
    - No puede verificar contra Turnitin, Google Scholar ni internet.
    - Para certificación legal de plagio: integrar Turnitin API, iThenticate, etc.
    - Un riesgo "medio" o "alto" es una señal de alerta, no una conclusión definitiva.
    """

    _SYSTEM = """\
Eres un sistema de análisis de integridad académica. Analiza el ensayo en busca de:
1. Fragmentos con cambios abruptos de registro (sugieren copia de múltiples fuentes).
2. Ausencia de voz propia: frases genéricas, sin ejemplos personales ni postura clara.
3. Patrones de texto generado por IA: estructura excesivamente simétrica, falta de imprecisiones naturales.
4. Afirmaciones de autoridad sin cita: "según estudios", "los expertos dicen" sin referencia.

Devuelve ÚNICAMENTE un JSON válido sin markdown:
{
  "riesgo_plagio": "bajo|medio|alto",
  "indicadores": ["descripción del indicador detectado 1", "..."],
  "fragmentos_sospechosos": ["fragmento textual literal si existe (max 2)"],
  "analisis": "Breve explicación de tu evaluación (2-3 oraciones).",
  "nota_tecnica": "Análisis heurístico. Para certificación, usar Turnitin u herramienta especializada."
}\
"""

    def run(self, ensayo: str, **_) -> dict:
        texto = _evaluar(self._SYSTEM, f"Analiza este ensayo:\n{ensayo}")
        resultado = _parsear_json(texto, {
            "riesgo_plagio": "no_analizado",
            "indicadores": [],
            "fragmentos_sospechosos": [],
            "analisis": texto,
            "nota_tecnica": "Error al parsear resultado.",
        })
        return {"eval_plagio": resultado, "riesgo_plagio": resultado.get("riesgo_plagio", "bajo")}


# ---------------------------------------------------------------------------
# Componente 7: Guardador de Evaluaciones en Qdrant
# ---------------------------------------------------------------------------

try:
    from qdrant_client import QdrantClient as _QdrantClient
    from qdrant_client.models import PayloadSchemaType as _PST, PointStruct as _PS
    _QDRANT_DISPONIBLE = True
except ImportError:
    _QDRANT_DISPONIBLE = False


class GuardadorEvaluacion(Component):
    """
    Persiste la evaluación completa en Qdrant — colección edu_evaluaciones.

    Conecta el Patrón 2 con la infraestructura del Patrón 1:
    el mismo Qdrant que guarda sesiones de tutoría guarda las evaluaciones,
    permitiendo consultas cruzadas como "progreso de María en ensayos este semestre".

    Uso:
        # Con Docker:
        guardador = GuardadorEvaluacion()
        # Testing sin Docker:
        guardador = GuardadorEvaluacion.en_memoria()
    """

    COLECCION = "edu_evaluaciones"

    def __init__(self, qdrant_url: str = "http://localhost:6333", api_key: str | None = None):
        if not _QDRANT_DISPONIBLE:
            raise ImportError("pip install 'qdrant-client'")
        self._url = qdrant_url
        self._api_key = api_key
        self._client: "_QdrantClient | None" = None
        self._coleccion_lista = False

    @classmethod
    def en_memoria(cls) -> "GuardadorEvaluacion":
        """Instancia en RAM para testing/CI sin Docker."""
        inst = cls.__new__(cls)
        inst._url = ":memory:"
        inst._api_key = None
        inst._client = _QdrantClient(":memory:")
        inst._coleccion_lista = False
        return inst

    @property
    def client(self) -> "_QdrantClient":
        if self._client is None:
            kwargs: dict = {"url": self._url}
            if self._api_key:
                kwargs["api_key"] = self._api_key
            self._client = _QdrantClient(**kwargs)
        return self._client

    def _ensure_collection(self) -> None:
        if self._coleccion_lista:
            return
        nombres = [c.name for c in self.client.get_collections().collections]
        if self.COLECCION not in nombres:
            self.client.create_collection(
                collection_name=self.COLECCION,
                vectors_config={},  # Payload-only — mismo patrón que GestorMemoriaQdrant
            )
            import warnings as _w
            with _w.catch_warnings():
                _w.simplefilter("ignore")
                try:
                    self.client.create_payload_index(
                        collection_name=self.COLECCION,
                        field_name="student_id",
                        field_schema=_PST.KEYWORD,
                    )
                    self.client.create_payload_index(
                        collection_name=self.COLECCION,
                        field_name="assignment_id",
                        field_schema=_PST.KEYWORD,
                    )
                except Exception:
                    pass
        self._coleccion_lista = True

    def run(
        self,
        student_id: str = "anonimo",
        assignment_id: str = "ensayo_general",
        feedback_final: str = "",
        score_formato: int = 0,
        score_contenido: int = 0,
        score_gramatica: int = 0,
        eval_formato: dict | None = None,
        eval_contenido: dict | None = None,
        eval_gramatica: dict | None = None,
        riesgo_plagio: str = "no_analizado",
        **_,
    ) -> dict:
        import uuid as _uuid
        from datetime import datetime as _dt

        self._ensure_collection()
        score_final = round(score_formato * 0.20 + score_contenido * 0.50 + score_gramatica * 0.30, 1)
        evaluacion_id = str(_uuid.uuid4())

        self.client.upsert(
            collection_name=self.COLECCION,
            points=[
                _PS(
                    id=evaluacion_id,
                    payload={
                        "student_id": student_id,
                        "assignment_id": assignment_id,
                        "fecha": _dt.now().strftime("%Y-%m-%d %H:%M"),
                        "score_final": score_final,
                        "score_formato": score_formato,
                        "score_contenido": score_contenido,
                        "score_gramatica": score_gramatica,
                        "riesgo_plagio": riesgo_plagio,
                        "feedback_final": feedback_final,
                        # JSONs de evaluación detallada guardados como strings
                        "eval_formato": json.dumps(eval_formato or {}, ensure_ascii=False),
                        "eval_contenido": json.dumps(eval_contenido or {}, ensure_ascii=False),
                        "eval_gramatica": json.dumps(eval_gramatica or {}, ensure_ascii=False),
                    },
                    vector={},
                )
            ],
        )
        return {"evaluacion_id": evaluacion_id, "score_final": score_final, "guardado": True}


# ---------------------------------------------------------------------------
# Pipeline factory extendido: 7 componentes
# ---------------------------------------------------------------------------

def crear_pipeline_plataforma(
    guardador: "GuardadorEvaluacion | None" = None,
    rubrica_store: "dict[str, str] | None" = None,
) -> Pipeline:
    """
    Pipeline completo para producción: 7 componentes.

    Uso:
        pipeline = crear_pipeline_plataforma(
            guardador=GuardadorEvaluacion.en_memoria()
        )
        resultado = pipeline.run(
            ensayo=texto,
            student_id="maria_001",
            assignment_id="historia_arte_renacimiento",
        )

    Los parámetros student_id y assignment_id se pasan en pipeline.run()
    (no en el factory) — el pipeline los propaga automáticamente a los
    componentes que los necesiten (RubricaLoader, GuardadorEvaluacion).
    """
    return (
        Pipeline("evaluacion_plataforma")
        .add("rubrica",   RubricaLoader(store=rubrica_store))
        .add("plagio",    VerificadorPlagio())
        .add("formato",   VerificadorFormato())
        .add("contenido", AnalizadorContenido())
        .add("gramatica", RevisorGramatica())
        .add("sintesis",  Sintetizador())
        .add("guardar",   guardador or GuardadorEvaluacion.en_memoria())
    )


# ---------------------------------------------------------------------------
# Demo de la plataforma completa
# ---------------------------------------------------------------------------

def demo_evaluacion_plataforma():
    print("=== Patrón 2 — Plataforma: RubricaLoader + Plagio + GuardadorEvaluacion ===")
    print("7 componentes | Haiku (evaluadores) + Sonnet (síntesis)\n")

    student_id   = input("ID estudiante (Enter para 'demo_001'): ").strip() or "demo_001"
    assignment_id = input(
        f"Assignment ID {list(RUBRICA_STORE.keys())} (Enter para 'ensayo_general'): "
    ).strip() or "ensayo_general"

    opcion = input("¿Usar ensayo de ejemplo? [S/n]: ").strip().lower()
    ensayo = ENSAYO_EJEMPLO if opcion not in ("n", "no") else input("Pega el ensayo (una línea):\n")

    print(f"\nPipeline: rubrica → plagio → formato → contenido → gramatica → sintesis → guardar")
    print(f"  assignment_id = '{assignment_id}' | student_id = '{student_id}'\n")

    pipeline = crear_pipeline_plataforma(guardador=GuardadorEvaluacion.en_memoria())
    resultado = pipeline.run(ensayo=ensayo, student_id=student_id, assignment_id=assignment_id)
    registrar_scores_patron2(resultado, riesgo_plagio=resultado.get("riesgo_plagio", ""))

    print(f"\n[Plagio]  riesgo = {resultado.get('riesgo_plagio', '?')}")
    print(f"[Scores]  formato={resultado.get('score_formato')} | "
          f"contenido={resultado.get('score_contenido')} | "
          f"gramatica={resultado.get('score_gramatica')}")
    print(f"[Final]   score = {resultado.get('score_final')}/10")
    print(f"[Qdrant]  evaluacion_id = {resultado.get('evaluacion_id')}\n")
    print("=" * 60)
    print("REPORTE FINAL")
    print("=" * 60)
    print(resultado["feedback_final"])
    print("=" * 60)


if __name__ == "__main__":
    demo_evaluacion()
