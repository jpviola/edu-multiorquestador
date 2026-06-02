from abc import ABC, abstractmethod


class Component(ABC):
    """
    Unidad mínima de procesamiento dentro de un Pipeline.
    Inspirado en el modelo de Componentes de Haystack 2.x.

    Contrato:
    - run() recibe **kwargs con el contexto acumulado del pipeline
    - run() devuelve un dict que se fusiona al contexto (las claves nuevas se agregan,
      las existentes se sobreescriben)
    """

    @abstractmethod
    def run(self, **kwargs) -> dict:
        pass

    def __repr__(self) -> str:
        return f"{self.__class__.__name__}()"
