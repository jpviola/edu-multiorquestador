from __future__ import annotations

import json
import os
from copy import deepcopy
from datetime import datetime, timezone
from typing import Any, Protocol


SESSION_TTL_SECONDS = int(os.getenv("SESSION_TTL_SECONDS", "86400"))


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def empty_session_state(
    student_id: str,
    session_id: str,
    student_name: str | None = None,
    subject: str | None = None,
    level: str | None = None,
) -> dict[str, Any]:
    return {
        "student_id": student_id,
        "session_id": session_id,
        "student_name": student_name or "Estudiante",
        "subject": subject or "la materia que el estudiante elija",
        "level": level or "secundario o universitario inicial",
        "historial": [],
        "historial_sesion_texto": [],
        "turns": 0,
        "created_at": _now_iso(),
        "updated_at": _now_iso(),
    }


class SessionStore(Protocol):
    name: str

    async def get(self, session_id: str) -> dict[str, Any] | None:
        ...

    async def save(self, session_id: str, state: dict[str, Any], ttl_seconds: int = SESSION_TTL_SECONDS) -> None:
        ...

    async def delete(self, session_id: str) -> None:
        ...

    async def close(self) -> None:
        ...


class InMemorySessionStore:
    name = "memory"

    def __init__(self) -> None:
        self._data: dict[str, dict[str, Any]] = {}

    async def get(self, session_id: str) -> dict[str, Any] | None:
        state = self._data.get(session_id)
        return deepcopy(state) if state else None

    async def save(self, session_id: str, state: dict[str, Any], ttl_seconds: int = SESSION_TTL_SECONDS) -> None:
        state["updated_at"] = _now_iso()
        self._data[session_id] = deepcopy(state)

    async def delete(self, session_id: str) -> None:
        self._data.pop(session_id, None)

    async def close(self) -> None:
        return None


class RedisSessionStore:
    name = "redis"

    def __init__(self, redis_client: Any, prefix: str = "edu:tutor") -> None:
        self._redis = redis_client
        self._prefix = prefix

    def _key(self, session_id: str) -> str:
        return f"{self._prefix}:{session_id}"

    async def get(self, session_id: str) -> dict[str, Any] | None:
        raw = await self._redis.get(self._key(session_id))
        if not raw:
            return None
        return json.loads(raw)

    async def save(self, session_id: str, state: dict[str, Any], ttl_seconds: int = SESSION_TTL_SECONDS) -> None:
        state["updated_at"] = _now_iso()
        await self._redis.set(self._key(session_id), json.dumps(state, ensure_ascii=False), ex=ttl_seconds)

    async def delete(self, session_id: str) -> None:
        await self._redis.delete(self._key(session_id))

    async def close(self) -> None:
        await self._redis.aclose()


async def create_session_store() -> SessionStore:
    redis_url = os.getenv("REDIS_URL", "redis://localhost:6379/0")
    require_redis = os.getenv("REQUIRE_REDIS", "false").lower() in ("1", "true", "yes")

    try:
        import redis.asyncio as redis

        client = redis.from_url(redis_url, decode_responses=True)
        await client.ping()
        return RedisSessionStore(client)
    except Exception as exc:
        if require_redis:
            raise RuntimeError(f"No se pudo conectar a Redis en {redis_url}: {exc}") from exc
        return InMemorySessionStore()
