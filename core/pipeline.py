from __future__ import annotations
from core.component import Component


class Pipeline:
    """
    Pipeline secuencial inspirado en Haystack 2.x.

    Cada componente recibe el contexto acumulado de los pasos anteriores y
    puede agregar o sobreescribir claves en ese contexto.

    Uso:
        pipeline = (
            Pipeline("mi_pipeline")
            .add("paso1", ComponenteA())
            .add("paso2", ComponenteB())
        )
        resultado = pipeline.run(input_inicial="valor")
    """

    def __init__(self, name: str = "pipeline"):
        self.name = name
        self._steps: list[tuple[str, Component]] = []

    def add(self, name: str, component: Component) -> Pipeline:
        self._steps.append((name, component))
        return self

    def run(self, **kwargs) -> dict:
        context = dict(kwargs)
        for step_name, component in self._steps:
            result = component.run(**context)
            if not isinstance(result, dict):
                raise TypeError(
                    f"El componente '{step_name}' devolvió {type(result).__name__}, se esperaba dict."
                )
            context.update(result)
        return context

    def __repr__(self) -> str:
        pasos = " → ".join(name for name, _ in self._steps)
        return f"Pipeline('{self.name}': {pasos or 'vacío'})"
