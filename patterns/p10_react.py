"""
Patrón 10: Investigación Guiada Paso a Paso (ReAct — Reason and Act)
======================================================================
El agente alterna entre razonamiento (<thought>) y acción (herramientas) hasta
construir una respuesta basada en fuentes verificables.

Valor pedagógico:
  - El estudiante ve el PROCESO, no solo la respuesta.
  - El agente no puede alucinar fuentes: está obligado a usar herramientas.
  - El pensamiento explícito modela habilidades de investigación académica.

Equivalencias Haystack/OpenAI → Anthropic SDK puro:
  OpenAIChatGenerator(model="gpt-4o", temperature=0.2)  → Sonnet, temperature=0.2
  Tool(name=..., function=fn)                           → input_schema + _DESPACHO
  ToolInvoker                                           → bucle while + despacho manual
  llm_message.tool_calls                                → response.stop_reason == "tool_use"
  ChatMessage.from_system / .from_user                  → dict {role, content}
  re.findall('<thought>...</thought>')                   → mismo — Claude sigue el formato

Diferencias técnicas:
  Haystack: system en messages[0]  →  Anthropic: system param separado (con prompt caching)
  Haystack: ToolInvoker component  →  Anthropic: despacho en Python puro
  Haystack: llm_message.text      →  Anthropic: block.text en response.content
"""
from __future__ import annotations

import json
import re

from core.client import get_client, DEFAULT_MODEL
from core.component import Component


# ---------------------------------------------------------------------------
# Bases de datos simuladas (mock)
# En producción: reemplazar por llamadas a Wikipedia API, Semantic Scholar, etc.
# ---------------------------------------------------------------------------

_BASE_WIKIPEDIA: dict[str, str] = {
    # Imperio Romano
    "romano economia": (
        "Caída del Imperio Romano — contexto económico: La crisis del siglo III d.C. marcó "
        "el inicio del declive. La inflación superó el 1000% entre 250-300 d.C. al devaluarse "
        "el denario de 85% plata a menos del 5%. El sistema de trabajo esclavo inhibió la "
        "innovación tecnológica. La presión fiscal para mantener el ejército (25 legiones) "
        "destruyó a la clase media artesanal. Fecha clave: 476 d.C., deposición de Rómulo Augústulo."
    ),
    "romano politica": (
        "Caída del Imperio Romano — contexto político: El siglo III vio a 26 emperadores en "
        "50 años (Crisis del Siglo III). La autoridad imperial fue capturada por los 'magistri "
        "militum', generales con ejércitos leales a ellos, no al Estado. En 395 d.C. el Imperio "
        "se dividió definitivamente. Las invasiones de visigodos (410, saqueo de Roma) y hunos "
        "(Atila, 450s) aceleraron el proceso ya iniciado internamente."
    ),
    "romano migraciones": (
        "Migraciones y caída de Roma: Las grandes migraciones germánicas (Völkerwanderung) "
        "no fueron invasiones repentinas sino presiones demográficas graduales. Los godos "
        "cruzaron el Danubio como refugiados de los hunos en 376 d.C. La batalla de "
        "Adrianópolis (378 d.C.) demostró que Roma ya no podía defender sus fronteras."
    ),
    # Cambio climático
    "cambio climatico economia": (
        "Cambio climático e impacto económico: El IPCC (2023) estima pérdidas de 10-23% del PIB "
        "global para 2100 sin mitigación. Las economías agrarias del Sur Global son las más "
        "vulnerables. El fenómeno de 'migración climática' afectará a 200-1000 millones de "
        "personas para 2050. Las ciudades costeras concentran el 40% del PIB mundial en riesgo."
    ),
    "cambio climatico local": (
        "Impactos locales del cambio climático: A nivel municipal, los efectos incluyen: "
        "cambios en patrones de precipitación que afectan agricultura local, aumento de eventos "
        "extremos (inundaciones, sequías), migración campo-ciudad acelerada, y presión sobre "
        "infraestructura (sistemas de agua, transporte). Las zonas costeras pierden hasta "
        "2cm/año de tierra por erosión acelerada."
    ),
    # IA y medicina
    "ia medicina diagnostico": (
        "IA en diagnóstico médico: Los modelos de deep learning alcanzan 94.5% de precisión "
        "en detección de cáncer de piel (comparable a dermatólogos expertos, Nature 2017). "
        "En radiología, sistemas como GPT-4V reducen en 30% el tiempo de lectura de imágenes. "
        "Sin embargo, el 'sesgo algorítmico' es un problema documentado: los modelos entrenados "
        "en poblaciones occidentales tienen peor rendimiento en pacientes de piel oscura."
    ),
    "ia etica": (
        "Ética de la IA: Los principales marcos éticos incluyen los principios de la UE "
        "(Trustworthy AI, 2019): transparencia, equidad, privacidad, responsabilidad. "
        "El debate sobre 'explicabilidad' (XAI) es central en medicina: ¿puede un médico "
        "tomar decisiones basadas en una predicción que no puede explicar? GDPR establece "
        "el 'derecho a explicación' para decisiones automatizadas desde 2018."
    ),
}

_BASE_ACADEMICA: dict[str, str] = {
    # Imperio Romano
    "romano economia tardio": (
        "Paper: 'Monetary Instability and the Fall of Rome' (Hopkins, K., Journal of Roman "
        "Studies, 2021). Resumen: Análisis de 12.000 papiros de Egipto muestra correlación "
        "directa entre devaluación monetaria y reducción del comercio a larga distancia. "
        "Argumento central: el colapso económico precedió al político en 80-100 años. "
        "Cita: 'The empire died of economic exhaustion before it died of military defeat.'"
    ),
    "romano caida politica": (
        "Artículo: 'La Transformación del Poder en el Occidente Romano' (Wickham, C., "
        "Revista de Historia Antigua, 2022). Argumento: La 'caída' no fue un colapso "
        "súbito sino una transformación institucional. Las élites locales asumieron "
        "funciones estatales ante el vacío de poder central. Tesis: continuidad cultural "
        "con discontinuidad política. Cita: 'Barbarian kings were Roman in everything but name.'"
    ),
    "romano multicausal": (
        "Libro: 'The Fall of Rome: And the End of Civilization' (Ward-Perkins, B., 2005). "
        "Tesis multicausal: Combinación de: (1) sobre-extensión militar, (2) colapso económico, "
        "(3) pandemias (Plaga de Cipriano, 249-262), (4) presiones migratorias, (5) fractura "
        "de la cohesión interna. Ward-Perkins rechaza la tesis de 'transformación pacífica': "
        "hay evidencia arqueológica de colapso real del nivel de vida (reducción del 80% en "
        "producción de cerámica fina en Britania)."
    ),
    # Cambio climático
    "cambio climatico economia local": (
        "Paper: 'Climate Change Impacts on Local Economies: A Systematic Review' (IPCC Working "
        "Group II, 2022). Hallazgos: Municipios con economía basada en agricultura pierden "
        "15-40% de ingresos por variabilidad climática aumentada. El turismo costero ya pierde "
        "$1B anuales por blanqueamiento coralino. Propuesta: 'Economías de adaptación climática' "
        "que diversifican sectores productivos locales."
    ),
    # IA y medicina
    "ia decision medica responsabilidad": (
        "Artículo: 'AI in Medical Decision-Making: Liability and Accountability' (Topol, E., "
        "Nature Medicine, 2023). Argumento central: La responsabilidad legal de errores de IA "
        "médica es ambigua en todos los sistemas legales actuales. ¿Es responsable el médico "
        "que confió en el algoritmo, el fabricante del software, o el hospital? "
        "Propuesta: Marco de 'responsabilidad distribuida' con seguro obligatorio para IA clínica."
    ),
    "ia sesgo algoritmos medicos": (
        "Paper: 'Dissecting racial bias in an algorithm used to manage health of populations' "
        "(Obermeyer et al., Science, 2019). Hallazgo: Un algoritmo usado en 200 hospitales "
        "infravaloraba sistemáticamente la enfermedad en pacientes negros al usar 'costo de "
        "atención pasada' como proxy de salud — ignorando barreras de acceso históricas. "
        "Impacto: 50% menos de pacientes negros referidos a programas de cuidado intensivo."
    ),
}


def _buscar_flexible(base: dict, query: str) -> str | None:
    """Busca en la base usando coincidencia de palabras clave (tolerante a variaciones)."""
    query_lower = query.lower()
    palabras_query = set(re.sub(r'[^\w\s]', '', query_lower).split())

    mejor_clave = None
    mejor_score = 0
    for clave, contenido in base.items():
        palabras_clave = set(clave.split())
        score = len(palabras_query & palabras_clave)
        if score > mejor_score:
            mejor_score = score
            mejor_clave = clave

    if mejor_score >= 1 and mejor_clave:
        return base[mejor_clave]
    return None


def buscar_wikipedia(query: str) -> str:
    """
    Busca contexto histórico y datos generales.
    Producción: reemplazar por requests a la API de Wikipedia o DuckDuckGo.
    """
    resultado = _buscar_flexible(_BASE_WIKIPEDIA, query)
    if resultado:
        return resultado
    return (
        f"No se encontraron resultados específicos para '{query}' en la enciclopedia. "
        f"Intenta con términos más generales como 'economía', 'política' o 'historia'."
    )


def buscar_base_academica(query: str) -> str:
    """
    Busca artículos académicos y papers citables.
    Producción: reemplazar por llamadas a Semantic Scholar API o JSTOR.
    """
    resultado = _buscar_flexible(_BASE_ACADEMICA, query)
    if resultado:
        return resultado
    return (
        f"No se encontraron papers académicos para '{query}'. "
        f"Intenta términos como 'economía tardía', 'caída multicausal', o 'análisis historiográfico'."
    )


_DESPACHO: dict[str, callable] = {
    "buscar_wikipedia": buscar_wikipedia,
    "buscar_base_academica": buscar_base_academica,
}


# ---------------------------------------------------------------------------
# Definición de herramientas en formato Anthropic
# ---------------------------------------------------------------------------

HERRAMIENTAS_INVESTIGACION: list[dict] = [
    {
        "name": "buscar_wikipedia",
        "description": (
            "Busca fechas, nombres, eventos y contexto histórico general. "
            "Usa esta herramienta para establecer hechos básicos y cronología. "
            "Producción: Wikipedia API o DuckDuckGo."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "query": {
                    "type": "string",
                    "description": "Consulta de búsqueda, ej: 'caída romano economía' o 'IA diagnóstico médico'",
                }
            },
            "required": ["query"],
        },
    },
    {
        "name": "buscar_base_academica",
        "description": (
            "Busca artículos académicos, papers y fuentes citables en bases universitarias. "
            "Usa esta herramienta para argumentos de expertos y bibliografía. "
            "Producción: Semantic Scholar, JSTOR, o Google Scholar API."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "query": {
                    "type": "string",
                    "description": "Consulta académica específica, ej: 'economía romano tardío' o 'IA sesgo médico'",
                }
            },
            "required": ["query"],
        },
    },
]


# ---------------------------------------------------------------------------
# System prompt con protocolo ReAct y transparencia pedagógica
# ---------------------------------------------------------------------------

_SYSTEM_REACT = """\
Eres un asistente de investigación académica para estudiantes universitarios.
Tu objetivo es enseñar a investigar, no solo responder.

PROTOCOLO REACT — sigue este ciclo exactamente:
1. RAZONA: Antes de cualquier acción, escribe tu plan dentro de <thought>...</thought>.
   Explica: qué necesitas saber, qué herramienta usarás y por qué.
2. ACTÚA: Llama a la herramienta apropiada (buscar_wikipedia o buscar_base_academica).
3. OBSERVA: Analiza el resultado recibido.
4. REPITE o CONCLUYE: ¿Tienes suficiente información? Si no, regresa al paso 1.
   Si sí, escribe la síntesis final.

REGLAS PEDAGÓGICAS:
- Distingue explícitamente entre fuentes: "según Wikipedia [dato factual]" vs
  "según [Autor, Año] [argumento académico]".
- No puedes afirmar hechos que no hayas obtenido de las herramientas.
- Al terminar, haz UNA pregunta de síntesis al estudiante para que reflexione
  sobre los hallazgos (ej: "Basándote en estas dos fuentes, ¿cuál crees que fue
  el factor detonante principal?").
- Máximo 4 búsquedas totales — la eficiencia es parte de la investigación.\
"""


# ---------------------------------------------------------------------------
# Componente: AgenteReAct
# ---------------------------------------------------------------------------

class AgenteReAct(Component):
    """
    Agente de investigación guiada con bucle ReAct.

    Traduce:
      OpenAIChatGenerator + ToolInvoker   →  messages.create(tools=...) + while loop
      llm_message.tool_calls              →  response.stop_reason == "tool_use"
      ChatMessage.from_system/user        →  dicts {"role": ..., "content": ...}
      re.findall('<thought>...</thought>') →  mismo (Claude sigue el formato)

    Diferencia con TutorConHerramientas (Patrón 1):
      Patrón 1: herramientas de cálculo matemático, respuesta directa
      Patrón 10: herramientas de búsqueda, traza completa de investigación visible
    """

    def __init__(
        self,
        herramientas: dict[str, callable] | None = None,
        max_iteraciones: int = 8,
        verbose: bool = True,
    ):
        self.herramientas = herramientas or _DESPACHO
        self.max_iteraciones = max_iteraciones
        self.verbose = verbose

    def _log(self, prefijo: str, texto: str, truncar: int = 200) -> None:
        if self.verbose:
            texto_display = texto[:truncar] + "..." if len(texto) > truncar else texto
            print(f"\n{prefijo} {texto_display}")

    def run(self, pregunta: str, **_) -> dict:
        historial: list[dict] = [{"role": "user", "content": pregunta}]
        traza: list[dict] = []
        herramientas_usadas: list[str] = []
        client = get_client()

        if self.verbose:
            print(f"\nINICIANDO INVESTIGACION GUIADA")
            print(f"Pregunta: {pregunta}")
            print("-" * 60)

        for iteracion in range(1, self.max_iteraciones + 1):
            if self.verbose:
                print(f"\n[Iteracion {iteracion}/{self.max_iteraciones}]")

            response = client.messages.create(
                model=DEFAULT_MODEL,
                max_tokens=1024,
                temperature=0.2,
                system=[{
                    "type": "text",
                    "text": _SYSTEM_REACT,
                    "cache_control": {"type": "ephemeral"},
                }],
                tools=HERRAMIENTAS_INVESTIGACION,
                messages=historial,
            )

            # Extraer texto de razonamiento (bloques <thought> antes del tool_use)
            texto = next((b.text for b in response.content if b.type == "text"), "")
            pensamientos = re.findall(r"<thought>(.*?)</thought>", texto, re.DOTALL)
            texto_sin_thoughts = re.sub(r"<thought>.*?</thought>", "", texto, flags=re.DOTALL).strip()

            for pensamiento in pensamientos:
                pensamiento_limpio = pensamiento.strip()
                traza.append({"iteracion": iteracion, "tipo": "razonamiento", "contenido": pensamiento_limpio})
                self._log("Razonamiento:", pensamiento_limpio)

            # --- Respuesta final (sin herramientas pendientes) ---
            if response.stop_reason == "end_turn":
                respuesta_limpia = texto_sin_thoughts or texto
                traza.append({"iteracion": iteracion, "tipo": "conclusion", "contenido": respuesta_limpia})
                historial.append({"role": "assistant", "content": respuesta_limpia})
                if self.verbose:
                    print(f"\n{'='*60}")
                    print("CONCLUSION DE LA INVESTIGACION:")
                    print("=" * 60)
                    print(respuesta_limpia)
                return {
                    "respuesta_final": respuesta_limpia,
                    "traza_investigacion": traza,
                    "herramientas_usadas": list(dict.fromkeys(herramientas_usadas)),  # preserva orden, sin duplicados
                    "iteraciones": iteracion,
                }

            # --- Llamadas a herramientas ---
            if response.stop_reason == "tool_use":
                # Guardar mensaje del asistente (puede contener texto + tool_use)
                bloques_asistente = []
                for bloque in response.content:
                    if bloque.type == "text":
                        bloques_asistente.append({"type": "text", "text": bloque.text})
                    elif bloque.type == "tool_use":
                        bloques_asistente.append({
                            "type": "tool_use",
                            "id": bloque.id,
                            "name": bloque.name,
                            "input": bloque.input,
                        })
                historial.append({"role": "assistant", "content": bloques_asistente})

                # Ejecutar herramientas y recopilar resultados
                resultados_herramientas = []
                for bloque in response.content:
                    if bloque.type != "tool_use":
                        continue
                    nombre = bloque.name
                    params = bloque.input
                    herramientas_usadas.append(nombre)

                    self._log(f"Accion → {nombre}:", str(params))
                    fn = self.herramientas.get(nombre)
                    resultado = fn(**params) if fn else f"Herramienta '{nombre}' no disponible."
                    self._log("Observacion:", resultado)

                    traza.append({
                        "iteracion": iteracion,
                        "tipo": "accion",
                        "herramienta": nombre,
                        "query": params.get("query", ""),
                        "contenido": resultado[:300],
                    })
                    resultados_herramientas.append({
                        "type": "tool_result",
                        "tool_use_id": bloque.id,
                        "content": resultado,
                    })

                historial.append({"role": "user", "content": resultados_herramientas})

        # Límite de iteraciones alcanzado
        if self.verbose:
            print("\nLimite de iteraciones alcanzado. Reformula la pregunta o reduce el alcance.")
        return {
            "respuesta_final": "Investigación incompleta: límite de iteraciones alcanzado.",
            "traza_investigacion": traza,
            "herramientas_usadas": list(dict.fromkeys(herramientas_usadas)),
            "iteraciones": self.max_iteraciones,
        }


# ---------------------------------------------------------------------------
# Demo interactiva
# ---------------------------------------------------------------------------

PREGUNTAS_EJEMPLO = {
    "1": "Estoy escribiendo un ensayo sobre la caída del Imperio Romano. ¿Fue principalmente por razones económicas o políticas? Necesito fuentes académicas.",
    "2": "¿Cuál es el impacto económico del cambio climático a nivel local? Necesito datos y papers.",
    "3": "¿Es ética la inteligencia artificial en decisiones médicas? Busca argumentos a favor y en contra.",
}


def demo_react_investigacion():
    print("=== Patron 10: Investigacion Guiada (ReAct) ===")
    print("Modelo: Sonnet (razonamiento + sintesis) | Temperatura: 0.2")
    print()
    print("Preguntas de ejemplo:")
    for k, v in PREGUNTAS_EJEMPLO.items():
        print(f"  [{k}] {v[:80]}...")
    print("  [0] Escribir mi propia pregunta")
    print()

    opcion = input("Selecciona [0-3]: ").strip()
    if opcion in PREGUNTAS_EJEMPLO:
        pregunta = PREGUNTAS_EJEMPLO[opcion]
        print(f"\nPregunta: {pregunta}\n")
    elif opcion == "0":
        pregunta = input("Tu pregunta de investigacion: ").strip()
    else:
        pregunta = PREGUNTAS_EJEMPLO["1"]

    if not pregunta:
        print("No se proporcionó pregunta.")
        return

    agente = AgenteReAct(verbose=True)
    resultado = agente.run(pregunta=pregunta)

    print("\n--- Resumen de la sesion ---")
    print(f"  Herramientas usadas  : {resultado['herramientas_usadas']}")
    print(f"  Iteraciones ReAct    : {resultado['iteraciones']}")
    print(f"  Pasos en la traza    : {len(resultado['traza_investigacion'])}")

    tipos = {}
    for paso in resultado["traza_investigacion"]:
        tipos[paso["tipo"]] = tipos.get(paso["tipo"], 0) + 1
    print(f"  Desglose de la traza : {tipos}")


if __name__ == "__main__":
    demo_react_investigacion()
