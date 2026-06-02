"""
Patrón 5: Revisión por Pares con IA (Review and Critique)
==========================================================
Un agente "juez" evalúa el trabajo del estudiante contra criterios específicos,
proporciona retroalimentación accionable, y el ciclo se repite hasta aprobar.

Flujo (cíclico):
  trabajo_estudiante → JuezEvaluador
        ↑                    |
        |            ¿aprobado?
        |             No → feedback específico → estudiante mejora → vuelve al inicio
        └─────────────── Sí → trabajo aprobado, FIN

Caso de uso: código de programación, ensayos, proyectos de ingeniería.
Fase 2 del roadmap.

TODO: Implementar ciclo juez-retroalimentación con condición de aprobación.
"""
from core.component import Component


class JuezEvaluador(Component):
    def run(self, trabajo: str, rubrica: dict, **kwargs) -> dict:
        raise NotImplementedError("Patrón 5 — Fase 2")
