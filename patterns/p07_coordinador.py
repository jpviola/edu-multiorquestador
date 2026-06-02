"""
Patrón 7: Coordinador de Tutores Especializados (Coordinator)
=============================================================
Un agente central clasifica la consulta del estudiante y la enruta
dinámicamente al tutor especializado más apropiado.

Flujo:
  consulta → ClasificadorMateria → TutorEspecializado (seleccionado dinámicamente)

Ventaja: escalable a muchas materias sin cambiar el punto de entrada del estudiante.
"""
import json
from core.client import get_client, DEFAULT_MODEL
from core.component import Component
from patterns.p01_tutor import TutorIndividual


# ---------------------------------------------------------------------------
# Registro de tutores disponibles
# ---------------------------------------------------------------------------

TUTORES: dict[str, TutorIndividual] = {
    "matematicas": TutorIndividual("Matemáticas, Álgebra y Cálculo", "universitario"),
    "historia": TutorIndividual("Historia Universal y Regional", "universitario"),
    "literatura": TutorIndividual("Literatura y Análisis Textual", "universitario"),
    "quimica": TutorIndividual("Química General y Orgánica", "universitario"),
    "fisica": TutorIndividual("Física: Mecánica y Electromagnetismo", "universitario"),
    "programacion": TutorIndividual("Programación, Algoritmos y Estructuras de Datos", "universitario"),
    "escritura_academica": TutorIndividual("Escritura Académica, APA y MLA", "universitario"),
    "habilidades_estudio": TutorIndividual("Técnicas de Estudio y Gestión del Aprendizaje", "universitario"),
}

_SYSTEM_CLASIFICADOR = """\
Eres un clasificador de consultas educativas. Tu único trabajo es determinar la materia
de la consulta del estudiante eligiendo UNA de las siguientes claves:

  - matematicas   : álgebra, cálculo, estadística, geometría, trigonometría
  - historia      : eventos históricos, civilizaciones, guerras, movimientos sociales
  - literatura    : análisis literario, autores, obras, géneros narrativos
  - quimica       : reacciones, elementos, compuestos, fórmulas, estequiometría
  - fisica        : mecánica, termodinámica, electromagnetismo, óptica, ondas
  - programacion  : código, algoritmos, lenguajes de programación, debugging
  - escritura_academica : formato APA/MLA, citas, bibliografía, estructura de ensayos
  - habilidades_estudio : técnicas de memorización, gestión del tiempo, ansiedad ante exámenes

Responde ÚNICAMENTE con un JSON válido:
{"materia": "<clave>", "confianza": <0.0-1.0>}

Si la consulta no encaja claramente en ninguna, usa "habilidades_estudio" como fallback.\
"""


class ClasificadorMateria(Component):
    """Clasifica la consulta y devuelve la clave de materia con nivel de confianza."""

    def run(self, consulta: str, **kwargs) -> dict:
        response = get_client().messages.create(
            model=DEFAULT_MODEL,
            max_tokens=80,
            system=[{
                "type": "text",
                "text": _SYSTEM_CLASIFICADOR,
                "cache_control": {"type": "ephemeral"},
            }],
            messages=[{"role": "user", "content": consulta}],
        )
        try:
            datos = json.loads(response.content[0].text)
            materia = datos.get("materia", "habilidades_estudio")
            confianza = float(datos.get("confianza", 0.5))
        except (json.JSONDecodeError, ValueError):
            materia = "habilidades_estudio"
            confianza = 0.3

        return {"materia_detectada": materia, "confianza_clasificacion": confianza}


class CoordinadorTutores(Component):
    """
    Coordina la clasificación y enrutamiento al tutor apropiado.

    Combina ClasificadorMateria con el registro de TUTORES para
    entregar la respuesta en un solo paso desde la perspectiva del estudiante.
    """

    def __init__(self, tutores: dict[str, TutorIndividual] | None = None):
        self.clasificador = ClasificadorMateria()
        self.tutores = tutores or TUTORES

    def run(self, consulta: str, **kwargs) -> dict:
        clasificacion = self.clasificador.run(consulta=consulta)
        materia = clasificacion["materia_detectada"]

        tutor = self.tutores.get(materia, self.tutores["habilidades_estudio"])
        resultado_tutor = tutor.run(pregunta=consulta)

        return {
            "respuesta": resultado_tutor["respuesta"],
            "materia_detectada": materia,
            "confianza_clasificacion": clasificacion["confianza_clasificacion"],
        }


# ---------------------------------------------------------------------------
# Demo interactiva
# ---------------------------------------------------------------------------

def demo_coordinador():
    print("=== Patrón 7: Coordinador de Tutores Especializados ===")
    print("Haz cualquier pregunta académica. El sistema enruta al tutor correcto.")
    print("Escribe 'salir' para terminar.\n")

    coordinador = CoordinadorTutores()

    while True:
        consulta = input("Estudiante: ").strip()
        if consulta.lower() in ("salir", "exit", "quit"):
            break
        if not consulta:
            continue

        resultado = coordinador.run(consulta=consulta)

        materia = resultado["materia_detectada"]
        confianza = resultado["confianza_clasificacion"]
        print(f"\n[→ {materia} | confianza: {confianza:.0%}]")
        print(f"\nTutor: {resultado['respuesta']}\n")


if __name__ == "__main__":
    demo_coordinador()
