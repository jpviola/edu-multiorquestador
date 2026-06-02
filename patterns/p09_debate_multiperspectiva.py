"""
Patrón 9: Debate Académico Multiperspectiva (Swarm)
====================================================
Arquitectura Fan-out / Fan-in:
  Fan-out: ThreadPoolExecutor envía el tema a N perspectivas simultáneamente
  Fan-in:  str.join() une las N respuestas
  Síntesis: Claude Sonnet genera síntesis pedagógica con pregunta socrática

Equivalencias Haystack/OpenAI → Anthropic SDK puro:
  OpenAIGenerator(gpt-4o-mini, temp=0.7) × N  → Haiku × N, temp=0.7
  OpenAIGenerator(gpt-4o, temp=0.3)           → Sonnet, temp=0.3
  StringJoiner(separator="---")               → "\n\n---\n\n".join(...)
  pipeline.connect("a.replies", "joiner")     → ThreadPoolExecutor.submit() → dict
  Pipeline ejecuta ramas en paralelo          → ThreadPoolExecutor (mismo mecanismo interno de Haystack)

Diferencia técnica con Haystack:
  Haystack usa su propio executor interno.
  Aquí usamos directamente concurrent.futures.ThreadPoolExecutor — mismo resultado,
  sin la capa de abstracción del framework.
"""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, as_completed

from core.client import get_client, DEFAULT_MODEL
from core.component import Component


MODEL_PERSPECTIVA = "claude-haiku-4-5-20251001"   # Rápido y bueno en juego de roles
# DEFAULT_MODEL (claude-sonnet-4-6) para el moderador


# ---------------------------------------------------------------------------
# System prompts de perspectivas filosóficas
# ---------------------------------------------------------------------------

_SYSTEM_UTILITARISTA = """\
Eres un filósofo utilitarista (John Stuart Mill, Peter Singer).
Tu ÚNICO criterio de evaluación: ¿Esta acción maximiza el bienestar general
y minimiza el sufrimiento para el mayor número de personas?
Ignora las reglas rígidas si el resultado neto es positivo.
Basa tu argumento en datos, consecuencias y eficiencia agregada.
Responde en máximo 3 oraciones con un argumento utilitarista sólido y específico.\
"""

_SYSTEM_DEONTOLOGICA = """\
Eres un filósofo deontológico (Immanuel Kant).
Tu ÚNICO criterio de evaluación: ¿Esta acción respeta deberes universales,
derechos humanos y la autonomía de las personas, independientemente de las consecuencias?
Las personas son fines en sí mismas, jamás medios. Las reglas morales son absolutas.
Aplica el imperativo categórico y el principio de humanidad.
Responde en máximo 3 oraciones con un argumento deontológico sólido y específico.\
"""

_SYSTEM_VIRTUD = """\
Eres un filósofo de la ética de la virtud (Aristóteles, Alasdair MacIntyre).
Tu ÚNICO criterio de evaluación: ¿Esta acción refleja las virtudes de un buen carácter?
¿Contribuye a la eudaimonía (florecimiento humano) del individuo y de la comunidad?
No preguntes "¿qué debo hacer?" sino "¿qué persona virtuosa haría esto?".
Considera la prudencia (phronesis), la justicia y el bien común.
Responde en máximo 3 oraciones con un argumento desde la ética de la virtud.\
"""

_SYSTEM_LEGAL = """\
Eres un experto en derecho, regulación y cumplimiento normativo (Compliance).
Tu ÚNICO criterio de evaluación: ¿Qué dicen las leyes y regulaciones vigentes?
¿Quién es legalmente responsable si algo sale mal? ¿Cuáles son los riesgos de litigación?
Ignora la filosofía abstracta; céntrate en viabilidad legal, responsabilidad civil
y marcos regulatorios actuales (GDPR, derechos del paciente, normativas sectoriales).
Responde en máximo 3 oraciones con un argumento legal/regulatorio concreto.\
"""

PERSPECTIVAS_DEFAULT: dict[str, str] = {
    "Utilitarista":       _SYSTEM_UTILITARISTA,
    "Deontológica":       _SYSTEM_DEONTOLOGICA,
    "Ética de la Virtud": _SYSTEM_VIRTUD,
    "Legal/Regulatoria":  _SYSTEM_LEGAL,
}


# ---------------------------------------------------------------------------
# System prompt del Moderador
# ---------------------------------------------------------------------------

_SYSTEM_MODERADOR = """\
Eres un profesor universitario experto en pensamiento crítico y ética aplicada.
Acabas de moderar un debate entre expertos de distintas escuelas filosóficas.
Tu tarea es generar una síntesis pedagógica para el estudiante.

Estructura en Markdown — exactamente en este orden:
1. **El Nudo del Debate**: Un párrafo breve que explique POR QUÉ este tema es
   genuinamente complejo y por qué estas perspectivas chocan (tensión real, no superficial).
2. **Resumen de Posturas**: Una viñeta por perspectiva, máximo 1 línea cada una.
3. **Pregunta para ti**: Una pregunta socrática profunda dirigida al estudiante
   invitándole a tomar posición o identificar una falla en algún argumento.
   NO des la respuesta — el objetivo es que el estudiante piense.

Tono: académico, equilibrado, estimulante. Reconoce la tensión real sin resolver el debate.\
"""


# ---------------------------------------------------------------------------
# Helper: llama a una perspectiva desde un thread
# ---------------------------------------------------------------------------

def _llamar_perspectiva(nombre: str, system: str, topic: str) -> tuple[str, str]:
    """
    Ejecuta en un thread del pool.
    El cliente Anthropic es thread-safe para llamadas concurrentes.
    Retorna (nombre, respuesta) para reconstruir el orden.
    """
    response = get_client().messages.create(
        model=MODEL_PERSPECTIVA,
        max_tokens=256,
        temperature=0.7,
        system=[{"type": "text", "text": system, "cache_control": {"type": "ephemeral"}}],
        messages=[{"role": "user", "content": f"Tema del estudiante: {topic}"}],
    )
    return nombre, response.content[0].text


# ---------------------------------------------------------------------------
# Componente principal
# ---------------------------------------------------------------------------

class DebateMultiperspectiva(Component):
    """
    Implementa el patrón Fan-out / Fan-in usando ThreadPoolExecutor.

    Fan-out  → ThreadPoolExecutor.submit() × N perspectivas (en paralelo)
    Fan-in   → "\n\n---\n\n".join(respuestas) — equivalente a StringJoiner de Haystack
    Síntesis → Claude Sonnet (temperatura 0.3) genera informe pedagógico

    Las perspectivas son configurables: pasa tu propio dict {nombre: system_prompt}
    para adaptar el debate a cualquier dominio (filosofía, política, economía, etc.).
    """

    def __init__(
        self,
        perspectivas: dict[str, str] | None = None,
        verbose: bool = True,
    ):
        self.perspectivas = perspectivas or PERSPECTIVAS_DEFAULT
        self.verbose = verbose

    def run(self, topic: str, **_) -> dict:
        n = len(self.perspectivas)

        if self.verbose:
            print(f"\nTema: '{topic}'")
            print(f"Consultando {n} perspectivas en paralelo ({MODEL_PERSPECTIVA})...\n")

        # --- Fan-out (paralelo) ---
        # ThreadPoolExecutor con max_workers=N garantiza que todas las llamadas
        # se lancen simultáneamente, igual que el executor interno de Haystack.
        respuestas: dict[str, str] = {}

        with ThreadPoolExecutor(max_workers=n) as executor:
            futures = {
                executor.submit(_llamar_perspectiva, nombre, sistema, topic): nombre
                for nombre, sistema in self.perspectivas.items()
            }
            for future in as_completed(futures):
                nombre_resultado, texto = future.result()
                respuestas[nombre_resultado] = texto
                if self.verbose:
                    print(f"  [{nombre_resultado}] {texto[:90]}...")

        # Reordenar según el orden original de PERSPECTIVAS_DEFAULT
        respuestas_ordenadas = {
            nombre: respuestas[nombre]
            for nombre in self.perspectivas
            if nombre in respuestas
        }

        # --- Fan-in (StringJoiner de Haystack → str.join en Python) ---
        debate_unido = "\n\n---\n\n".join(
            f"PERSPECTIVA {nombre.upper()}:\n{texto}"
            for nombre, texto in respuestas_ordenadas.items()
        )

        # --- Síntesis (Moderador — Sonnet, temperatura 0.3) ---
        if self.verbose:
            print(f"\nSintetizando con {DEFAULT_MODEL} (temperatura 0.3)...")

        mod_response = get_client().messages.create(
            model=DEFAULT_MODEL,
            max_tokens=1024,
            temperature=0.3,
            system=[{
                "type": "text",
                "text": _SYSTEM_MODERADOR,
                "cache_control": {"type": "ephemeral"},
            }],
            messages=[{
                "role": "user",
                "content": (
                    f"Tema del estudiante: {topic}\n\n"
                    f"Posturas del debate:\n{debate_unido}"
                ),
            }],
        )

        return {
            "sintesis": mod_response.content[0].text,
            "perspectivas_individuales": respuestas_ordenadas,
            "num_perspectivas": n,
        }


# ---------------------------------------------------------------------------
# Temas de ejemplo
# ---------------------------------------------------------------------------

TEMAS_EJEMPLO: dict[str, str] = {
    "1": (
        "¿Debería permitirse que una IA tome decisiones autónomas sobre triaje médico "
        "en salas de emergencia cuando hay escasez de recursos?"
    ),
    "2": (
        "¿Es ético que las universidades usen datos de comportamiento de los estudiantes "
        "(tiempo en plataforma, patrones de error) para personalizar la educación?"
    ),
    "3": (
        "¿Deberían las universidades publicar todo su material educativo gratuitamente "
        "en internet para democratizar el acceso al conocimiento?"
    ),
    "4": (
        "¿Es legítimo que los algoritmos de contratación filtren currículums automáticamente "
        "antes de que un humano los vea?"
    ),
}


# ---------------------------------------------------------------------------
# Demo interactiva
# ---------------------------------------------------------------------------

def demo_debate_multiperspectiva():
    print("=== Patron 9: Debate Academico Multiperspectiva ===")
    print(f"Modelos: {MODEL_PERSPECTIVA} x{len(PERSPECTIVAS_DEFAULT)} (paralelo) | {DEFAULT_MODEL} (moderador)")
    print()
    print("Temas de ejemplo:")
    for k, v in TEMAS_EJEMPLO.items():
        print(f"  [{k}] {v[:80]}...")
    print("  [0] Escribir mi propio tema")
    print()

    opcion = input("Selecciona [0-4]: ").strip()
    if opcion in TEMAS_EJEMPLO:
        topic = TEMAS_EJEMPLO[opcion]
        print(f"\nTema: {topic}\n")
    elif opcion == "0":
        topic = input("Tu tema o pregunta etica: ").strip()
    else:
        topic = TEMAS_EJEMPLO["1"]

    if not topic:
        print("No se proporcionó tema.")
        return

    agente = DebateMultiperspectiva(verbose=True)
    resultado = agente.run(topic=topic)

    print("\n" + "=" * 70)
    print("SINTESIS PEDAGOGICA DEL DEBATE")
    print("=" * 70)
    print(resultado["sintesis"])
    print("=" * 70)
    print(f"\nPerspectivas consultadas: {list(resultado['perspectivas_individuales'].keys())}")


if __name__ == "__main__":
    demo_debate_multiperspectiva()
