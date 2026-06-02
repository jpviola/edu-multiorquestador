"""
Patrón 6: Refinamiento Progresivo de Proyectos (Iterative Refinement)
======================================================================
El mismo esqueleto de bucle que el Patrón 4, con tres cambios:

  Patrón 4                     │ Patrón 6
  ─────────────────────────────┼──────────────────────────────────────
  Input: respuesta corta        │ Input: documento completo (ensayo, código)
  Salida: is_correct (bool)     │ Salida: score 0-10
  Condición de salida: racha>=N │ Condición de salida: score >= umbral
  Feedback: pista socrática     │ Feedback: mejoras accionables por versión
  Estado: racha + error_previo  │ Estado: versión actual + historial

El bucle while en Python gestiona el estado.
EvaluadorCalidad gestiona la evaluación con rubrica.

Equivalencias Haystack/OpenAI → Anthropic SDK puro:
  ConditionalRouter(score >= umbral → done, score < umbral → refine)
      → if score >= umbral_calidad: break
  OpenAIGenerator(model='gpt-4o', temperature=0.3) → Sonnet, temperature=0.3
  OpenAIGenerator(model='gpt-4o-mini', temperature=0.1) → Haiku, temperature=0.1
"""
from __future__ import annotations

import json

from core.client import get_client, DEFAULT_MODEL
from core.component import Component
from core.observabilidad import registrar_scores_patron6
from patterns.p02_evaluacion_secuencial import RUBRICA_DEFAULT, ENSAYO_EJEMPLO


MODEL_EVALUACION = "claude-haiku-4-5-20251001"

# ---------------------------------------------------------------------------
# Componente: Evaluador de Calidad con Rúbrica
# ---------------------------------------------------------------------------

_SYSTEM_EVALUADOR = """\
Eres un evaluador académico experto. Evalúas la calidad de un documento (ensayo, código, proyecto)
contra una rúbrica específica.

Tu evaluación debe ser rigurosa pero formativa. No evalúes el esfuerzo, evalúa el resultado.

Devuelve ÚNICAMENTE JSON sin markdown:
{
  "score": <número decimal 0.0-10.0>,
  "fortalezas": ["lo que el documento hace bien", "..."],
  "mejoras_necesarias": [
    "mejora específica con instrucción de CÓMO implementarla",
    "..."
  ],
  "feedback_version": "Párrafo breve de 2-3 oraciones sobre el estado actual del documento y el gap hasta el umbral."
}\
"""


class EvaluadorCalidad(Component):
    """
    Evalúa la calidad de un documento contra una rúbrica.

    Usa Haiku para la evaluación estructurada (rápido, JSON consistente).
    El score determina si el bucle continúa o se detiene.

    Diferencia con Patrón 4:
      Patrón 4: is_correct (bool)    → streak logic
      Patrón 6: score (float 0-10)   → threshold logic
    """

    def run(
        self,
        version_actual: str,
        rubrica: str = RUBRICA_DEFAULT,
        historial_versiones: list | None = None,
        umbral_calidad: float = 8.0,
        **_,
    ) -> dict:
        n_version = len(historial_versiones or []) + 1
        contexto_historial = ""
        if historial_versiones:
            scores_previos = [f"v{h['version']}: {h['score']}/10" for h in historial_versiones[-3:]]
            contexto_historial = f"\nProgresión de versiones anteriores: {' → '.join(scores_previos)}"

        prompt = (
            f"Rúbrica de evaluación:\n{rubrica}\n\n"
            f"Versión {n_version} del documento:{contexto_historial}\n\n"
            f"{version_actual}\n\n"
            f"Umbral de calidad requerido: {umbral_calidad}/10"
        )

        response = get_client().messages.create(
            model=MODEL_EVALUACION,
            max_tokens=512,
            temperature=0.1,
            system=[{"type": "text", "text": _SYSTEM_EVALUADOR, "cache_control": {"type": "ephemeral"}}],
            messages=[{"role": "user", "content": prompt}],
        )
        texto = response.content[0].text.strip()
        if "```" in texto:
            texto = texto[texto.find("{") : texto.rfind("}") + 1]
        try:
            datos = json.loads(texto)
        except json.JSONDecodeError:
            datos = {
                "score": 5.0,
                "fortalezas": [],
                "mejoras_necesarias": ["Revisa el documento siguiendo la rúbrica."],
                "feedback_version": texto,
            }

        score = float(datos.get("score", 5.0))
        return {
            "score": score,
            "cumple_umbral": score >= umbral_calidad,
            "fortalezas": datos.get("fortalezas", []),
            "mejoras_necesarias": datos.get("mejoras_necesarias", []),
            "feedback_version": datos.get("feedback_version", ""),
        }


# ---------------------------------------------------------------------------
# Generador de Feedback de Refinamiento (Sonnet — mejor redacción pedagógica)
# ---------------------------------------------------------------------------

_SYSTEM_FEEDBACK = """\
Eres un mentor académico senior. Tu tarea es transformar los resultados de una evaluación
en instrucciones de mejora claras, específicas y motivadoras para el estudiante.
El estudiante leerá esto y producirá la siguiente versión de su trabajo.
Usa Markdown. Tono: exigente pero alentador.\
"""


class GeneradorFeedbackRefinamiento(Component):
    """
    Convierte el JSON de evaluación en instrucciones de mejora Markdown.

    Usa Sonnet (misma elección que el Sintetizador del Patrón 2)
    porque requiere redacción pedagógica de calidad, no solo estructura JSON.
    """

    def run(
        self,
        score: float,
        fortalezas: list,
        mejoras_necesarias: list,
        feedback_version: str,
        n_version: int,
        umbral_calidad: float,
        **_,
    ) -> dict:
        gap = umbral_calidad - score
        prompt = (
            f"El documento alcanzó {score}/10. Umbral requerido: {umbral_calidad}/10. "
            f"Gap restante: {gap:.1f} puntos.\n\n"
            f"Fortalezas identificadas: {json.dumps(fortalezas, ensure_ascii=False)}\n\n"
            f"Mejoras necesarias: {json.dumps(mejoras_necesarias, ensure_ascii=False)}\n\n"
            f"Resumen del evaluador: {feedback_version}\n\n"
            f"Genera instrucciones para que el estudiante produzca la Versión {n_version + 1}. "
            f"Sé específico: dile exactamente qué cambiar y cómo."
        )

        response = get_client().messages.create(
            model=DEFAULT_MODEL,
            max_tokens=512,
            temperature=0.3,
            system=[{"type": "text", "text": _SYSTEM_FEEDBACK, "cache_control": {"type": "ephemeral"}}],
            messages=[{"role": "user", "content": prompt}],
        )
        return {"feedback_refinamiento": response.content[0].text}


# ---------------------------------------------------------------------------
# Bucle de Refinamiento (mismo esqueleto que Patrón 4, condición de salida diferente)
# ---------------------------------------------------------------------------

def ejecutar_bucle_refinamiento(
    version_inicial: str,
    rubrica: str = RUBRICA_DEFAULT,
    umbral_calidad: float = 8.0,
    max_versiones: int = 5,
    interactivo: bool = True,
) -> dict:
    """
    Bucle de refinamiento progresivo.

    Equivalencia con Patrón 4:
      while racha < objetivo_racha  →  while score < umbral_calidad
      racha = 0 si falla            →  score acumula (nunca regresa)
      error_previo → next problem   →  feedback_version → next revision
      ConditionalRouter is_correct  →  if score >= umbral_calidad: break

    La clave pedagógica: el historial completo de versiones se pasa al evaluador
    en cada iteración, permitiéndole reconocer progresión y evitar feedback repetitivo.
    """
    evaluador = EvaluadorCalidad()
    generador_feedback = GeneradorFeedbackRefinamiento()

    version_actual = version_inicial
    historial: list[dict] = []

    print(f"OBJETIVO: Alcanzar {umbral_calidad}/10. Máximo {max_versiones} versiones.\n")

    for n_version in range(1, max_versiones + 1):
        print(f"\n{'='*50}")
        print(f"VERSIÓN {n_version}")
        print(f"{'='*50}")

        # Evaluar versión actual
        eval_result = evaluador.run(
            version_actual=version_actual,
            rubrica=rubrica,
            historial_versiones=historial,
            umbral_calidad=umbral_calidad,
        )

        score = eval_result["score"]
        historial.append({
            "version": n_version,
            "score": score,
            "texto": version_actual,
        })

        print(f"Score: {score}/10  |  Umbral: {umbral_calidad}/10")
        print(f"Fortalezas: {eval_result['fortalezas']}")
        print(f"Mejoras: {eval_result['mejoras_necesarias']}")
        print(f"\n{eval_result['feedback_version']}")

        # Condición de salida: score >= umbral (equivalente a racha >= N en Patrón 4)
        if eval_result["cumple_umbral"]:
            print(f"\nCALIDAD ALCANZADA. {score}/10 >= {umbral_calidad}/10")
            print(f"Documento aprobado en la Versión {n_version}.")
            break

        if n_version == max_versiones:
            print(f"\nMáximo de versiones ({max_versiones}) alcanzado. Score final: {score}/10")
            break

        # Generar instrucciones para la siguiente versión
        fb = generador_feedback.run(
            score=score,
            fortalezas=eval_result["fortalezas"],
            mejoras_necesarias=eval_result["mejoras_necesarias"],
            feedback_version=eval_result["feedback_version"],
            n_version=n_version,
            umbral_calidad=umbral_calidad,
        )
        print(f"\n{fb['feedback_refinamiento']}")

        if not interactivo:
            break  # En modo no interactivo, hacer una sola iteración

        # Pedir siguiente versión al estudiante
        print(f"\n[Produce la Versión {n_version + 1} basándote en las instrucciones anteriores.]")
        print("[Pega el texto y escribe 'FIN' en una línea aparte para continuar, o 'salir' para terminar.]\n")
        lineas = []
        while True:
            linea = input()
            if linea.strip().lower() == "salir":
                print("Sesión de refinamiento interrumpida.")
                return {"historial": historial, "score_final": score, "completado": False}
            if linea.strip().upper() == "FIN":
                break
            lineas.append(linea)
        version_actual = "\n".join(lineas).strip()
        if not version_actual:
            print("No se proporcionó texto. Terminando.")
            break

    score_final = historial[-1]["score"] if historial else 0
    scores_progresion = [f"v{h['version']}: {h['score']}" for h in historial]
    print(f"\nProgresión: {' → '.join(scores_progresion)}")

    return {
        "historial": historial,
        "score_final": score_final,
        "completado": score_final >= umbral_calidad,
        "total_versiones": len(historial),
    }


# ---------------------------------------------------------------------------
# Demo interactiva
# ---------------------------------------------------------------------------

def demo_refinamiento_progresivo():
    print("=== Patrón 6: Refinamiento Progresivo de Proyectos ===")
    print("Modelos: Haiku (evaluador) | Sonnet (feedback de mejora)\n")

    opcion = input("¿Usar ensayo de ejemplo? [S/n]: ").strip().lower()
    if opcion in ("n", "no"):
        print("Pega tu texto. Escribe 'FIN' en una línea aparte:\n")
        lineas = []
        while True:
            linea = input()
            if linea.strip().upper() == "FIN":
                break
            lineas.append(linea)
        version_inicial = "\n".join(lineas).strip()
    else:
        version_inicial = ENSAYO_EJEMPLO
        print(f"Usando ensayo de ejemplo.\n")

    try:
        umbral_str = input("Umbral de calidad 0-10 (Enter para 8.0): ").strip()
        umbral = float(umbral_str) if umbral_str else 8.0
    except ValueError:
        umbral = 8.0

    resultado = ejecutar_bucle_refinamiento(
        version_inicial=version_inicial,
        umbral_calidad=umbral,
        max_versiones=5,
    )
    registrar_scores_patron6(resultado)

    print(f"\nResultado final: {'APROBADO' if resultado['completado'] else 'No alcanzado'}")
    print(f"Score final: {resultado['score_final']}/10 en {resultado['total_versiones']} versiones")


if __name__ == "__main__":
    demo_refinamiento_progresivo()
