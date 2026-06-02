import os
from typing import Any

import anthropic
from dotenv import load_dotenv

load_dotenv()

DEFAULT_MODEL = "claude-sonnet-4-6"

_client: anthropic.Anthropic | None = None


def get_client() -> Any:
    global _client
    if _client is None:
        api_key = os.environ.get("ANTHROPIC_API_KEY")
        if not api_key:
            raise EnvironmentError(
                "ANTHROPIC_API_KEY no encontrada. Copia .env.example a .env y agrega tu clave."
            )
        _client = anthropic.Anthropic(api_key=api_key)

    try:
        from core.observabilidad import envolver_cliente_si_activo
        return envolver_cliente_si_activo(_client)
    except ImportError:
        return _client
