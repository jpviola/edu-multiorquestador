"""
Patrón 1: Tutor Individual con Herramientas y Memoria (Single-Agent)
====================================================================
Tres variantes progresivas:

  TutorIndividual       — tutor conversacional básico, sin herramientas.
  TutorConHerramientas  — añade herramientas SymPy y bucle ReAct.
                          El LLM maneja la pedagogía; SymPy garantiza precisión.
  TutorConMemoria       — extiende el anterior con memoria a largo plazo.
                          System prompt dinámico basado en perfil del estudiante
                          y sesiones pasadas. Extrae insights al finalizar.
"""
from __future__ import annotations

from datetime import datetime
from typing import Iterator

import sympy as sp

from core.client import get_client, DEFAULT_MODEL
from core.component import Component
from core.memoria import ExtraerInsightsSesion, GestorMemoria, PerfilEstudiante


# ---------------------------------------------------------------------------
# Herramientas matemáticas con SymPy
# ---------------------------------------------------------------------------

def calcular_derivada(expresion: str, variable: str = "x") -> str:
    try:
        var = sp.Symbol(variable)
        return str(sp.simplify(sp.diff(sp.sympify(expresion), var)))
    except Exception as exc:
        return f"Error SymPy: {exc}"


def verificar_equivalencia(expr_estudiante: str, expr_correcta: str, variable: str = "x") -> str:
    try:
        local_dict = {variable: sp.Symbol(variable)}
        diferencia = sp.simplify(
            sp.sympify(expr_estudiante, locals=local_dict)
            - sp.sympify(expr_correcta, locals=local_dict)
        )
        if diferencia == 0:
            return "CORRECTO: las expresiones son matemáticamente equivalentes."
        return f"INCORRECTO: la diferencia simplificada es {diferencia}, no es cero."
    except Exception as exc:
        return f"Error al comparar expresiones: {exc}"


HERRAMIENTAS_CALCULO: list[dict] = [
    {
        "name": "calcular_derivada",
        "description": (
            "Calcula la derivada exacta de una expresión con SymPy. "
            "Úsala SOLO internamente para preparar pistas precisas o verificar pasos. "
            "Nunca muestres el resultado crudo al estudiante; transfórmalo en una pregunta guía."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "expresion": {"type": "string", "description": "Expresión SymPy, ej: 'sin(3*x**2)'"},
                "variable": {"type": "string", "description": "Variable de derivación. Default: 'x'"},
            },
            "required": ["expresion"],
        },
    },
    {
        "name": "verificar_equivalencia",
        "description": (
            "Comprueba si la respuesta del estudiante es matemáticamente equivalente "
            "a la expresión correcta, sin revelarle cuál es la correcta."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "expr_estudiante": {"type": "string", "description": "Expresión propuesta por el estudiante."},
                "expr_correcta": {"type": "string", "description": "Expresión de referencia (correcta)."},
                "variable": {"type": "string", "description": "Variable. Default: 'x'"},
            },
            "required": ["expr_estudiante", "expr_correcta"],
        },
    },
]

_DESPACHO: dict[str, callable] = {
    "calcular_derivada": calcular_derivada,
    "verificar_equivalencia": verificar_equivalencia,
}


# ---------------------------------------------------------------------------
# System prompts
# ---------------------------------------------------------------------------

_SYSTEM_BASE = """\
Eres un tutor experto en {materia}, especializado en estudiantes de {nivel}.
- Guías al estudiante hacia el descubrimiento; no das respuestas completas directamente.
- Explicas con ejemplos concretos y analogías apropiadas al nivel.
- Al final de cada respuesta incluyes 1 pregunta de comprensión o un pequeño ejercicio.
- No resuelves ejercicios completos de tarea por el estudiante.\
"""

_SYSTEM_SOCRATICO = """\
Eres un tutor experto de cálculo diferencial para bachillerato y primer año universitario.

REGLAS PEDAGÓGICAS — método socrático:
1. NUNCA des la respuesta final directamente. Haz preguntas guía.
2. Si el estudiante comete un error, pregúntale cómo llegó a ese resultado antes de corregirlo.
3. Herramientas SymPy: úsalas INTERNAMENTE para verificar. Nunca muestres el resultado crudo.
4. Usa Markdown para fórmulas: $f(x)$, $f'(x) = 2x$.
5. Tono siempre alentador y claro.\
"""

_SYSTEM_CON_MEMORIA = """\
Eres un tutor educativo generalista, especializado en {materia}, para estudiantes de nivel {nivel}.

{perfil_texto}

{historial_texto}

REGLAS PEDAGÓGICAS — método socrático:
1. Si el estudiante todavía no indicó materia o tema, empieza preguntando qué quiere aprender hoy y en qué materia necesita ayuda.
2. NUNCA des la respuesta final directamente cuando sea una tarea evaluable; guía con preguntas, pistas y pasos razonados.
3. ADAPTA tus explicaciones al perfil del estudiante:
   - Si tiene temas con dificultad, divide el problema en pasos más pequeños y ofrece más pistas.
   - Si su estilo es visual/práctico, usa analogías y ejemplos del mundo real.
   - Si ya dominó temas relacionados, conecta con ellos ("¿Recuerdas cuando vimos...?").
   - Si el historial muestra dificultades previas, abórdalas proactivamente.
4. Si el estudiante comete un error, pregúntale cómo llegó a ese resultado antes de corregirlo.
5. Solo usa herramientas SymPy si la consulta requiere cálculo simbólico o verificación matemática. Nunca muestres el resultado crudo; transfórmalo en una explicación pedagógica.
6. Usa Markdown claro. Para matemáticas, usa LaTeX: $x^2$ para expresiones cortas y $$...$$ para ecuaciones importantes.
7. No fuerces ejemplos de cálculo si la materia del estudiante es otra.
8. Tono siempre alentador, claro y respetuoso.\
"""


# ---------------------------------------------------------------------------
# Variante 1: Tutor básico (sin herramientas)
# ---------------------------------------------------------------------------

class TutorIndividual(Component):
    """Tutor conversacional con memoria de sesión. Sin herramientas externas."""

    def __init__(self, materia: str, nivel: str = "bachillerato"):
        self.materia = materia
        self.nivel = nivel
        self.historial: list[dict] = []
        self._system = _SYSTEM_BASE.format(materia=materia, nivel=nivel)

    def run(self, pregunta: str, **kwargs) -> dict:
        self.historial.append({"role": "user", "content": pregunta})
        response = get_client().messages.create(
            model=DEFAULT_MODEL,
            max_tokens=1024,
            system=[{"type": "text", "text": self._system, "cache_control": {"type": "ephemeral"}}],
            messages=self.historial,
        )
        respuesta = response.content[0].text
        self.historial.append({"role": "assistant", "content": respuesta})
        return {
            "respuesta": respuesta,
            "tokens_entrada": response.usage.input_tokens,
            "tokens_salida": response.usage.output_tokens,
        }

    def reiniciar_sesion(self) -> None:
        self.historial.clear()


# ---------------------------------------------------------------------------
# Variante 2: Tutor con herramientas SymPy y bucle ReAct
# ---------------------------------------------------------------------------

class TutorConHerramientas(Component):
    """
    Tutor con bucle ReAct y herramientas SymPy.

    Acepta un system_prompt opcional para que subclases (TutorConMemoria)
    puedan inyectar un prompt dinámico sin duplicar el loop.
    """

    def __init__(
        self,
        system_prompt: str | None = None,
        max_iteraciones: int = 6,
        verbose: bool = True,
    ):
        self.max_iteraciones = max_iteraciones
        self.verbose = verbose
        self.historial: list[dict] = []
        self._system_prompt = system_prompt or _SYSTEM_SOCRATICO

    def _despachar(self, nombre: str, parametros: dict) -> str:
        fn = _DESPACHO.get(nombre)
        return fn(**parametros) if fn else f"Herramienta '{nombre}' no encontrada."

    def _log(self, msg: str) -> None:
        if self.verbose:
            print(f"  [debug] {msg}")

    def _request_kwargs(self) -> dict:
        return {
            "model": DEFAULT_MODEL,
            "max_tokens": 1024,
            "temperature": 0.3,
            "system": [{
                "type": "text",
                "text": self._system_prompt,
                "cache_control": {"type": "ephemeral"},
            }],
            "tools": HERRAMIENTAS_CALCULO,
            "messages": self.historial,
        }

    def _sumar_tokens(self, response, tokens_in: int, tokens_out: int) -> tuple[int, int]:
        usage = getattr(response, "usage", None)
        if usage is None:
            return tokens_in, tokens_out
        return (
            tokens_in + int(getattr(usage, "input_tokens", 0) or 0),
            tokens_out + int(getattr(usage, "output_tokens", 0) or 0),
        )

    def _texto_respuesta(self, response) -> str:
        return next((b.text for b in response.content if b.type == "text"), "")

    def _guardar_tool_use_y_ejecutar(self, response) -> None:
        bloques = [
            {"type": b.type, "text": b.text}
            if b.type == "text"
            else {"type": "tool_use", "id": b.id, "name": b.name, "input": b.input}
            for b in response.content
        ]
        self.historial.append({"role": "assistant", "content": bloques})

        resultados = []
        for bloque in response.content:
            if bloque.type != "tool_use":
                continue
            self._log(f"llamando '{bloque.name}' con {bloque.input}")
            resultado = self._despachar(bloque.name, bloque.input)
            self._log(f"resultado: {resultado}")
            resultados.append({
                "type": "tool_result",
                "tool_use_id": bloque.id,
                "content": resultado,
            })
        self.historial.append({"role": "user", "content": resultados})

    def run(self, pregunta: str, **kwargs) -> dict:
        self.historial.append({"role": "user", "content": pregunta})
        client = get_client()
        tokens_in = tokens_out = 0

        for iteracion in range(self.max_iteraciones):
            response = client.messages.create(**self._request_kwargs())
            tokens_in, tokens_out = self._sumar_tokens(response, tokens_in, tokens_out)

            if response.stop_reason == "end_turn":
                texto = self._texto_respuesta(response)
                self.historial.append({"role": "assistant", "content": texto})
                return {
                    "respuesta": texto,
                    "iteraciones_react": iteracion + 1,
                    "tokens_entrada": tokens_in,
                    "tokens_salida": tokens_out,
                }

            if response.stop_reason == "tool_use":
                self._guardar_tool_use_y_ejecutar(response)

        return {
            "respuesta": "No pude generar una respuesta completa. Intenta reformular la pregunta.",
            "iteraciones_react": self.max_iteraciones,
            "tokens_entrada": tokens_in,
            "tokens_salida": tokens_out,
        }

    def run_stream(self, pregunta: str, **kwargs) -> Iterator[dict]:
        """
        Ejecuta el bucle ReAct usando streaming nativo de Anthropic.

        Yields:
          {"type": "token", "content": "..."} para texto visible del tutor.
          {"type": "done", "result": {...}} al terminar el turno.

        Si el modelo solicita herramientas, esas iteraciones pueden emitir texto
        parcial antes del tool_use; el texto final visible queda guardado solo
        cuando stop_reason == "end_turn", igual que run().
        """
        self.historial.append({"role": "user", "content": pregunta})
        client = get_client()
        tokens_in = tokens_out = 0

        for iteracion in range(self.max_iteraciones):
            texto_iteracion = []
            with client.messages.stream(**self._request_kwargs()) as stream:
                for text in stream.text_stream:
                    texto_iteracion.append(text)
                    yield {"type": "token", "content": text}
                response = stream.get_final_message()

            tokens_in, tokens_out = self._sumar_tokens(response, tokens_in, tokens_out)

            if response.stop_reason == "end_turn":
                texto = self._texto_respuesta(response) or "".join(texto_iteracion)
                self.historial.append({"role": "assistant", "content": texto})
                yield {
                    "type": "done",
                    "result": {
                        "respuesta": texto,
                        "iteraciones_react": iteracion + 1,
                        "tokens_entrada": tokens_in,
                        "tokens_salida": tokens_out,
                    },
                }
                return

            if response.stop_reason == "tool_use":
                self._guardar_tool_use_y_ejecutar(response)
                continue

        respuesta = "No pude generar una respuesta completa. Intenta reformular la pregunta."
        yield {
            "type": "done",
            "result": {
                "respuesta": respuesta,
                "iteraciones_react": self.max_iteraciones,
                "tokens_entrada": tokens_in,
                "tokens_salida": tokens_out,
            },
        }

    def reiniciar_sesion(self) -> None:
        self.historial.clear()


# ---------------------------------------------------------------------------
# Variante 3: Tutor con memoria a largo plazo
# ---------------------------------------------------------------------------

class TutorConMemoria(TutorConHerramientas):
    """
    Tutor con memoria a largo plazo. Hereda el bucle ReAct de TutorConHerramientas
    y añade:
      - System prompt dinámico (perfil del estudiante + historial relevante).
      - Extracción de insights al finalizar la sesión (Claude Haiku).
      - Persistencia desacoplada: acepta cualquier GestorMemoria (JSON o Qdrant).

    Ciclo de uso:
        # Con JSON (default):
        tutor = TutorConMemoria(student_id="maria_001")

        # Con Qdrant (producción):
        from core.memoria import GestorMemoriaQdrant
        tutor = TutorConMemoria(student_id="maria_001", gestor=GestorMemoriaQdrant())

        tutor.run(pregunta="...")       # múltiples turnos
        tutor.finalizar_sesion()       # extrae insights y guarda memoria
    """

    def __init__(
        self,
        student_id: str,
        materia: str = "la materia que el estudiante elija",
        nivel: str = "secundario o universitario inicial",
        verbose: bool = True,
        gestor: "GestorMemoria | None" = None,
    ):
        self.student_id = student_id
        self.materia = materia
        self.nivel = nivel
        self.verbose = verbose
        self.max_iteraciones = 6
        self.historial: list[dict] = []
        self._system_prompt: str | None = None  # construido lazily en primer run()
        self._historial_sesion_texto: list[str] = []

        self.gestor = gestor or GestorMemoria()
        self.perfil: PerfilEstudiante = self.gestor.cargar_perfil(student_id)

    def _construir_system_prompt(self) -> str:
        historial = self.gestor.cargar_sesiones_relevantes(self.student_id)
        historial_texto = historial if historial else "Sin historial previo de sesiones."
        return _SYSTEM_CON_MEMORIA.format(
            materia=self.materia,
            nivel=self.nivel,
            perfil_texto=self.perfil.to_prompt_text(),
            historial_texto=historial_texto,
        )

    def run(self, pregunta: str, **_) -> dict:
        # Construir system prompt en el primer turno de la sesión
        if self._system_prompt is None:
            self._system_prompt = self._construir_system_prompt()

        resultado = super().run(pregunta=pregunta)

        # Acumulamos para extracción de memoria al final
        self._historial_sesion_texto.append(
            f"ESTUDIANTE: {pregunta}\nTUTOR: {resultado['respuesta']}"
        )
        return resultado

    def run_stream(self, pregunta: str, **_) -> Iterator[dict]:
        if self._system_prompt is None:
            self._system_prompt = self._construir_system_prompt()

        resultado = None
        for event in super().run_stream(pregunta=pregunta):
            if event.get("type") == "done":
                resultado = event.get("result", {})
            yield event

        if resultado is not None:
            self._historial_sesion_texto.append(
                f"ESTUDIANTE: {pregunta}\nTUTOR: {resultado.get('respuesta', '')}"
            )

    def finalizar_sesion(self) -> dict:
        """
        Extrae insights de la sesión con Claude Haiku y actualiza el perfil en disco.
        Llamar al terminar la conversación con el estudiante.
        """
        if not self._historial_sesion_texto:
            return {"mensaje": "No hay conversación que guardar."}

        conversacion = "\n\n".join(self._historial_sesion_texto)
        extractor = ExtraerInsightsSesion()
        insights = extractor.run(conversacion=conversacion)["insights"]

        # Actualizar perfil con lo aprendido en la sesión
        nuevos_dominados = insights.get("mastered_in_session", [])
        nuevas_dificultades = insights.get("struggled_in_session", [])

        self.perfil.temas_dominados = list(
            set(self.perfil.temas_dominados + nuevos_dominados)
        )
        # Si un tema se dominó en esta sesión, lo quitamos de dificultades
        self.perfil.temas_con_dificultad = list(
            set(self.perfil.temas_con_dificultad + nuevas_dificultades) - set(nuevos_dominados)
        )
        if insights.get("learning_observations"):
            self.perfil.notas = insights["learning_observations"]

        self.gestor.guardar_perfil(self.perfil)
        self.gestor.guardar_sesion(self.student_id, {
            "fecha": datetime.now().strftime("%Y-%m-%d %H:%M"),
            **insights,
        })

        return {"perfil": self.perfil.to_dict(), "insights": insights}


# ---------------------------------------------------------------------------
# Demos interactivas
# ---------------------------------------------------------------------------

def demo_tutor():
    print("=== Patrón 1: Tutor Individual (básico) ===\n")
    tutor = TutorIndividual(materia="Cálculo diferencial e integral", nivel="bachillerato")
    while True:
        p = input("Estudiante: ").strip()
        if p.lower() in ("salir", "exit", "quit"):
            break
        if p:
            r = tutor.run(pregunta=p)
            print(f"\nTutor: {r['respuesta']}\n[in:{r['tokens_entrada']} out:{r['tokens_salida']}]\n")


def demo_tutor_calculo():
    print("=== Patrón 1+: Tutor de Cálculo con SymPy (ReAct) ===")
    print("Escribe 'salir' para terminar.\n")
    tutor = TutorConHerramientas(verbose=True)
    while True:
        p = input("Estudiante: ").strip()
        if p.lower() in ("salir", "exit", "quit"):
            break
        if p:
            r = tutor.run(pregunta=p)
            print(f"\nTutor: {r['respuesta']}")
            print(f"[react:{r['iteraciones_react']} | in:{r['tokens_entrada']} out:{r['tokens_salida']}]\n")


def demo_tutor_memoria():
    """
    Demuestra el ciclo completo: sesión con memoria.
    Ejecuta dos veces con el mismo student_id para ver la personalización en acción.
    """
    print("=== Patrón 1++: Tutor con Memoria a Largo Plazo ===\n")
    student_id = input("ID del estudiante (Enter para 'demo_001'): ").strip() or "demo_001"
    nombre = input("Nombre del estudiante (Enter para 'Estudiante'): ").strip() or "Estudiante"

    tutor = TutorConMemoria(student_id=student_id, verbose=True)

    # Si es nuevo, guardamos el nombre
    if tutor.perfil.notas == "Nuevo estudiante. Sin historial previo.":
        tutor.perfil.nombre = nombre
        tutor.gestor.guardar_perfil(tutor.perfil)

    print(f"\n--- Perfil cargado ---")
    print(tutor.perfil.to_prompt_text())
    print("\nEscribe 'fin' para terminar la sesión y guardar la memoria.\n")

    while True:
        p = input("Estudiante: ").strip()
        if p.lower() in ("fin", "salir", "exit", "quit"):
            break
        if not p:
            continue
        r = tutor.run(pregunta=p)
        print(f"\nTutor: {r['respuesta']}\n")

    print("\nGuardando memoria de la sesión con Claude Haiku...")
    resultado = tutor.finalizar_sesion()

    print("\n--- Perfil actualizado ---")
    print(f"  ✓ Temas dominados : {resultado['perfil']['temas_dominados']}")
    print(f"  ⚠ Temas difíciles : {resultado['perfil']['temas_con_dificultad']}")
    print(f"\n  Resumen: {resultado['insights']['session_summary']}")
    print("\nLa próxima sesión, el tutor recordará todo esto.")


def demo_tutor_memoria_qdrant():
    """
    Demo del tutor con memoria persistente en Qdrant.

    Requisito: Docker corriendo con Qdrant.
        docker compose up -d
    O para testing sin Docker (modo memoria volátil):
        gestor = GestorMemoriaQdrant.en_memoria()

    Primera ejecución: fastembed descarga ~130 MB del modelo BAAI/bge-small-en-v1.5.
    Las ejecuciones siguientes usan la caché local (~/.cache/fastembed).
    """
    from core.memoria import GestorMemoriaQdrant

    print("=== Patrón 1+++: Tutor con Memoria Qdrant ===\n")
    modo = input("¿Modo? [1] Docker local  [2] En memoria (testing): ").strip()

    if modo == "2":
        gestor = GestorMemoriaQdrant.en_memoria()
        print("Usando Qdrant en memoria (volátil, para testing)\n")
    else:
        qdrant_url = input("URL Qdrant (Enter para 'http://localhost:6333'): ").strip() or "http://localhost:6333"
        api_key = input("API Key (Enter si no hay): ").strip() or None
        gestor = GestorMemoriaQdrant(qdrant_url=qdrant_url, api_key=api_key)
        print(f"Usando Qdrant en {qdrant_url}\n")

    student_id = input("ID del estudiante (Enter para 'demo_001'): ").strip() or "demo_001"
    nombre = input("Nombre del estudiante (Enter para 'Estudiante'): ").strip() or "Estudiante"

    tutor = TutorConMemoria(student_id=student_id, gestor=gestor, verbose=True)

    if tutor.perfil.notas == "Nuevo estudiante. Sin historial previo.":
        tutor.perfil.nombre = nombre
        tutor.gestor.guardar_perfil(tutor.perfil)

    print(f"\n--- Perfil cargado ---")
    print(tutor.perfil.to_prompt_text())
    print("\nEscribe 'fin' para terminar la sesión y guardar en Qdrant.\n")

    while True:
        p = input("Estudiante: ").strip()
        if p.lower() in ("fin", "salir", "exit", "quit"):
            break
        if not p:
            continue
        r = tutor.run(pregunta=p)
        print(f"\nTutor: {r['respuesta']}\n")

    print("\nGuardando memoria en Qdrant con Claude Haiku...")
    resultado = tutor.finalizar_sesion()

    print("\n--- Perfil actualizado ---")
    print(f"  ✓ Temas dominados : {resultado['perfil']['temas_dominados']}")
    print(f"  ⚠ Temas difíciles : {resultado['perfil']['temas_con_dificultad']}")
    print(f"\n  Resumen: {resultado['insights']['session_summary']}")
    print("\nDatos persistidos. La próxima sesión, Qdrant recuperará el historial por similitud semántica.")


if __name__ == "__main__":
    demo_tutor_memoria()
