"""
Multi-Orquestador Educativo
===========================
Plataforma de agentes de IA para educación.
Arquitectura inspirada en Haystack 2.x, implementada con Anthropic SDK puro.

Uso:
    python main.py
"""
import sys

from core.observabilidad import flush, init_langfuse, traza_sesion


MENU = """
╔══════════════════════════════════════════════════╗
║        MULTI-ORQUESTADOR EDUCATIVO               ║
║        Patrones de Agentes de IA                 ║
╠══════════════════════════════════════════════════╣
║  FASE 1 — Implementados                          ║
║  [1]   Tutor Individual (básico)                 ║
║  [1t]  Tutor Cálculo + SymPy (ReAct)             ║
║  [1m]  Tutor con Memoria JSON                    ║
║  [1mq] Tutor con Memoria Qdrant                  ║
║  [2]   Evaluación Secuencial (4 agentes)         ║
║  [2p]  Evaluación Plataforma (7 agentes)         ║
║  [7]   Coordinador de Tutores (Coordinator)      ║
╠══════════════════════════════════════════════════╣
║  FASE 2 — Implementados                          ║
║  [4]  Práctica Iterativa con Dominio             ║
║  [6]  Refinamiento Progresivo de Proyectos       ║
║  FASE 2 — Próximamente                           ║
║  [3]  Análisis Paralelo   [5]  Revisión por Pares║
╠══════════════════════════════════════════════════╣
║  FASE 3 — Implementados                          ║
║  [9]  Debate Multiperspectiva (Swarm)            ║
║  [10] Investigacion Guiada (ReAct)               ║
║  FASE 3 — Proximo                                ║
║  [8]  Descomposicion Jerarquica                  ║
╠══════════════════════════════════════════════════╣
║  [obs] Demo / verificación Langfuse              ║
║  [0] Salir                                       ║
╚══════════════════════════════════════════════════╝
"""

PATRONES_IMPLEMENTADOS = {"1", "1t", "1m", "1mq", "2", "2p", "4", "6", "7", "9", "10", "obs"}


def main():
    init_langfuse(silent=True)

    while True:
        print(MENU)
        opcion = input("Opción: ").strip()

        if opcion == "0":
            print("Hasta luego.")
            sys.exit(0)

        if opcion not in PATRONES_IMPLEMENTADOS:
            print(f"\n  Patrón {opcion} aún no implementado (ver roadmap en los stubs).\n")
            input("  [Enter para volver al menú]")
            continue

        try:
            with traza_sesion(f"menu_patron_{opcion}", patron=opcion):
                if opcion == "1":
                    from patterns.p01_tutor import demo_tutor
                    demo_tutor()
                elif opcion == "1t":
                    from patterns.p01_tutor import demo_tutor_calculo
                    demo_tutor_calculo()
                elif opcion == "1m":
                    from patterns.p01_tutor import demo_tutor_memoria
                    demo_tutor_memoria()
                elif opcion == "1mq":
                    from patterns.p01_tutor import demo_tutor_memoria_qdrant
                    demo_tutor_memoria_qdrant()
                elif opcion == "2":
                    from patterns.p02_evaluacion_secuencial import demo_evaluacion
                    demo_evaluacion()
                elif opcion == "2p":
                    from patterns.p02_evaluacion_secuencial import demo_evaluacion_plataforma
                    demo_evaluacion_plataforma()
                elif opcion == "4":
                    from patterns.p04_practica_iterativa import demo_practica_iterativa
                    demo_practica_iterativa()
                elif opcion == "6":
                    from patterns.p06_refinamiento_progresivo import demo_refinamiento_progresivo
                    demo_refinamiento_progresivo()
                elif opcion == "7":
                    from patterns.p07_coordinador import demo_coordinador
                    demo_coordinador()
                elif opcion == "9":
                    from patterns.p09_debate_multiperspectiva import demo_debate_multiperspectiva
                    demo_debate_multiperspectiva()
                elif opcion == "10":
                    from patterns.p10_react import demo_react_investigacion
                    demo_react_investigacion()
                elif opcion == "obs":
                    from core.observabilidad import demo_observabilidad
                    demo_observabilidad()
        finally:
            flush()


if __name__ == "__main__":
    main()
