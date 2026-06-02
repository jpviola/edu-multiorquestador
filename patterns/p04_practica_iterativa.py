"""
Patrón 4: Práctica Iterativa con Dominio (Loop)
================================================
El estudiante practica un concepto hasta demostrar dominio: N respuestas
correctas CONSECUTIVAS. Cualquier fallo reinicia la racha.

Arquitectura híbrida (misma que Haystack):
  Componentes  →  GeneradorProblema + EvaluadorRespuesta (lógica de evaluación)
  while Python →  bucle de estado (racha, error_previo, intentos)

Equivalencias Haystack/OpenAI → Anthropic SDK puro:
  ConditionalRouter(routes=[{is_correct → success}, {!is_correct → retry}])
      → if/else en Python (el Router de Haystack ES un if/else, no más)
  OpenAIGenerator(temperature=0.0, json_object)   → Haiku, temperature=0.0
  OpenAIGenerator(problem_generator, temperature=0.7) → Haiku, temperature=0.7

Mejora sobre el Haystack original:
  LLM determina correctitud  →  SymPy verifica exactitud matemática
                                  + Haiku genera solo el feedback pedagógico
  Esto elimina alucinaciones matemáticas en la evaluación (mismo principio que Patrón 1).

Patrón 6 (Refinamiento Progresivo) usa el mismo esqueleto —
ver p06_refinamiento_progresivo.py.
"""
from __future__ import annotations

import json

from core.client import get_client
from core.component import Component
from core.observabilidad import registrar_scores_patron4
from patterns.p01_tutor import verificar_equivalencia  # SymPy reutilizado del Patrón 1


MODEL_PRACTICA = "claude-haiku-4-5-20251001"


# ---------------------------------------------------------------------------
# Componente 1: Generador de Problemas Adaptativos
# ---------------------------------------------------------------------------

_SYSTEM_GENERADOR = """\
Eres un generador de problemas de cálculo diferencial para estudiantes universitarios.
Genera problemas claros con solución única y verificable.

Reglas de formato de la solución — CRÍTICO para verificación automática:
  CORRECTO: "6*x + 5", "3*cos(x)", "2*x**2 + x", "exp(x)*(x + 1)"
  INCORRECTO: "6x + 5", "3cos(x)", "2x^2 + x"  (Python/SymPy no los parsea)

Devuelve ÚNICAMENTE JSON sin markdown:
{
  "enunciado": "Enuncia el problema claramente, sin la solución.",
  "solucion": "solución en formato Python/SymPy válido",
  "concepto_clave": "el concepto matemático que practica este problema"
}\
"""


class GeneradorProblema(Component):
    """
    Genera problemas adaptativos.
    Si `error_previo` está presente, el siguiente problema ataca esa debilidad específica
    (scaffolding pedagógico — mismo mecanismo que el Haystack original).
    """

    def run(
        self,
        tema: str,
        nivel: str = "principiante",
        error_previo: str = "",
        **_,
    ) -> dict:
        if error_previo:
            instruccion = (
                f"El estudiante necesita reforzar: '{error_previo}'. "
                f"Genera un problema de nivel {nivel} sobre {tema} "
                f"que específicamente practique y supere ese error."
            )
        else:
            instruccion = (
                f"Genera un problema de nivel {nivel} sobre {tema}. "
                f"Debe ser directo y resoluble en 2-3 pasos."
            )

        response = get_client().messages.create(
            model=MODEL_PRACTICA,
            max_tokens=256,
            temperature=0.7,
            system=[{"type": "text", "text": _SYSTEM_GENERADOR, "cache_control": {"type": "ephemeral"}}],
            messages=[{"role": "user", "content": instruccion}],
        )
        texto = response.content[0].text.strip()
        if "```" in texto:
            texto = texto[texto.find("{") : texto.rfind("}") + 1]
        try:
            datos = json.loads(texto)
        except json.JSONDecodeError:
            datos = {
                "enunciado": f"Deriva f(x) = x^2 + 3x",
                "solucion": "2*x + 3",
                "concepto_clave": tema,
            }
        return {
            "enunciado": datos.get("enunciado", ""),
            "solucion": datos.get("solucion", ""),
            "concepto_clave": datos.get("concepto_clave", tema),
        }


# ---------------------------------------------------------------------------
# Componente 2: Evaluador de Respuestas
# ---------------------------------------------------------------------------

_SYSTEM_EVALUADOR = """\
Eres un tutor de cálculo diferencial evaluando la respuesta de un estudiante.
Recibirás el problema, la respuesta del estudiante, y si la verificación matemática
automática pudo determinar si es correcta.

Tu tarea:
1. Si la verificación automática dio resultado definitivo, úsalo como verdad.
2. Si no hay verificación automática, determina tú si es matemáticamente correcta.
3. Genera una pista socrática si es incorrecta — NO des la respuesta directamente.
4. Si es correcta, felicita brevemente.

Devuelve ÚNICAMENTE JSON sin markdown:
{
  "is_correct": true o false,
  "feedback": "Pista socrática de 1-2 oraciones si es incorrecto, o felicitación breve si es correcto.",
  "error_type": "Descripción breve del error conceptual (ej: 'No aplicó la regla de la cadena') o 'Ninguno'"
}\
"""


class EvaluadorRespuesta(Component):
    """
    Evalúa la respuesta del estudiante.

    Dos capas (mejor que el Haystack original que usa solo LLM):
    1. SymPy: verificación matemática exacta (sin alucinaciones)
    2. Claude Haiku: feedback pedagógico socrático

    ConditionalRouter de Haystack → resultado["is_correct"] booleano en Python.
    """

    def run(
        self,
        enunciado: str,
        solucion: str,
        respuesta_estudiante: str,
        **_,
    ) -> dict:
        # --- Capa 1: SymPy (verdad matemática exacta) ---
        es_correcto_sympy: bool | None = None
        try:
            resultado_sympy = verificar_equivalencia(respuesta_estudiante, solucion)
            es_correcto_sympy = "CORRECTO" in resultado_sympy
        except Exception:
            pass  # SymPy no pudo parsear — Claude decide

        contexto_verificacion = ""
        if es_correcto_sympy is True:
            contexto_verificacion = "La verificación matemática automática confirma: RESPUESTA CORRECTA."
        elif es_correcto_sympy is False:
            contexto_verificacion = "La verificación matemática automática confirma: RESPUESTA INCORRECTA."

        # --- Capa 2: Claude Haiku (feedback pedagógico) ---
        prompt = (
            f"Problema: {enunciado}\n"
            f"Respuesta del estudiante: {respuesta_estudiante}\n"
            f"{contexto_verificacion}"
        )
        response = get_client().messages.create(
            model=MODEL_PRACTICA,
            max_tokens=256,
            temperature=0.0,  # Evaluación determinista — mismo que Haystack temperature=0.0
            system=[{"type": "text", "text": _SYSTEM_EVALUADOR, "cache_control": {"type": "ephemeral"}}],
            messages=[{"role": "user", "content": prompt}],
        )
        texto = response.content[0].text.strip()
        if "```" in texto:
            texto = texto[texto.find("{") : texto.rfind("}") + 1]
        try:
            evaluacion = json.loads(texto)
        except json.JSONDecodeError:
            evaluacion = {"is_correct": False, "feedback": texto, "error_type": "Error al parsear evaluación"}

        # SymPy tiene prioridad sobre la opinión del LLM (evita alucinaciones matemáticas)
        is_correct = es_correcto_sympy if es_correcto_sympy is not None else evaluacion.get("is_correct", False)

        return {
            "is_correct": is_correct,
            "feedback": evaluacion.get("feedback", ""),
            "error_type": evaluacion.get("error_type", "Desconocido"),
        }


# ---------------------------------------------------------------------------
# Bucle de Dominio (el equivalente al while + ConditionalRouter de Haystack)
# ---------------------------------------------------------------------------

def ejecutar_bucle_practica(
    tema: str,
    objetivo_racha: int = 3,
    max_intentos: int = 15,
    verbose: bool = True,
) -> dict:
    """
    Bucle de práctica iterativa con dominio por racha consecutiva.

    Equivalencia directa con el código Haystack:
      while streak < target_streak:         →  while racha < objetivo_racha
      ConditionalRouter (retry path)        →  else: racha = 0; error_previo = error_type
      ConditionalRouter (success path)      →  if is_correct: racha += 1
      feedback_context (Haystack variable)  →  error_previo (variable Python local)

    La condición de salida es doble:
      - Éxito: racha >= objetivo_racha
      - Seguridad: intentos >= max_intentos (evita bucles infinitos)
    """
    generador = GeneradorProblema()
    evaluador = EvaluadorRespuesta()

    racha = 0
    intentos = 0
    error_previo = ""
    historial: list[dict] = []

    print(f"OBJETIVO: Resuelve {objetivo_racha} problemas consecutivos sobre '{tema}'.")
    print(f"Límite: {max_intentos} intentos. Cualquier fallo reinicia la racha.\n")

    while racha < objetivo_racha and intentos < max_intentos:
        intentos += 1
        nivel = "intermedio" if racha >= 1 else "principiante"

        # Generar problema — adaptativo si hay error previo (scaffolding)
        gen = generador.run(tema=tema, nivel=nivel, error_previo=error_previo)
        enunciado = gen["enunciado"]
        solucion = gen["solucion"]

        print(f"\n--- Problema {intentos}  |  Racha: {racha}/{objetivo_racha} ---")
        print(f"Tutor: {enunciado}")
        if verbose:
            print(f"[Concepto: {gen['concepto_clave']}]")

        respuesta = input("Tu respuesta: ").strip()
        if respuesta.lower() in ("salir", "exit", "quit"):
            print("Sesión interrumpida.")
            break

        # Evaluar (SymPy + Haiku)
        eval_result = evaluador.run(
            enunciado=enunciado,
            solucion=solucion,
            respuesta_estudiante=respuesta,
        )

        historial.append({
            "intento": intentos,
            "enunciado": enunciado,
            "respuesta": respuesta,
            "is_correct": eval_result["is_correct"],
            "error_type": eval_result["error_type"],
        })

        if eval_result["is_correct"]:
            # ConditionalRouter "success" path
            racha += 1
            error_previo = ""
            print(f"Correcto. {eval_result['feedback']}")
            print(f"Racha: {racha}/{objetivo_racha}")
        else:
            # ConditionalRouter "retry" path — racha reiniciada
            racha = 0
            error_previo = eval_result["error_type"]
            print(f"Incorrecto. {eval_result['feedback']}")
            print(f"Racha reiniciada. Debilidad identificada: '{error_previo}'")
            print(f"El próximo problema practicará específicamente eso.")

    # Resultado final
    dominio_alcanzado = racha >= objetivo_racha
    if dominio_alcanzado:
        print(f"\nDOMINIO ALCANZADO. Resolviste {objetivo_racha} problemas consecutivos.")
        print(f"'{tema}' se puede marcar como dominado en tu perfil de aprendizaje.")
    else:
        print(f"\nSesión terminada ({intentos} intentos). Intenta otra sesión para alcanzar el dominio.")

    return {
        "dominio_alcanzado": dominio_alcanzado,
        "racha_final": racha,
        "total_intentos": intentos,
        "historial": historial,
    }


# ---------------------------------------------------------------------------
# Demo interactiva
# ---------------------------------------------------------------------------

def demo_practica_iterativa():
    print("=== Patrón 4: Práctica Iterativa con Dominio ===")
    print("Modelos: Haiku (generador + evaluador) | SymPy (verificación exacta)\n")

    tema = input("Tema de práctica (Enter para 'derivadas de polinomios'): ").strip()
    if not tema:
        tema = "derivadas de polinomios y regla de la potencia"

    try:
        racha_str = input("Racha para dominio (Enter para 3): ").strip()
        objetivo_racha = int(racha_str) if racha_str else 3
    except ValueError:
        objetivo_racha = 3

    resultado = ejecutar_bucle_practica(tema=tema, objetivo_racha=objetivo_racha)
    registrar_scores_patron4(resultado)

    print("\n--- Resumen de sesión ---")
    correctas = sum(1 for h in resultado["historial"] if h["is_correct"])
    total = resultado["total_intentos"]
    print(f"  Respuestas correctas: {correctas}/{total}")
    if resultado["historial"]:
        errores = [h["error_type"] for h in resultado["historial"] if not h["is_correct"]]
        if errores:
            print(f"  Errores más frecuentes: {set(errores)}")


if __name__ == "__main__":
    demo_practica_iterativa()
