from __future__ import annotations

import asyncio
import json
import os
import threading
from typing import Any, AsyncIterator

from api.schemas import TutorChatRequest, TutorSSEEvent
from api.state import SessionStore, empty_session_state
from core.memoria import GestorMemoria, GestorMemoriaQdrant
from core.observabilidad import flush, traza_sesion
from patterns.p01_tutor import TutorConMemoria


def sse(event: TutorSSEEvent) -> str:
    payload = event.model_dump()
    event_name = payload.pop("type")
    return f"event: {event_name}\ndata: {json.dumps(payload, ensure_ascii=False)}\n\n"


def _chunk_text(text: str, size: int = 18) -> list[str]:
    return [text[i : i + size] for i in range(0, len(text), size)]


def _build_memory_manager() -> GestorMemoria:
    use_qdrant = os.getenv("USE_QDRANT_MEMORY", "false").lower() in ("1", "true", "yes")
    if not use_qdrant:
        return GestorMemoria()

    return GestorMemoriaQdrant(
        qdrant_url=os.getenv("QDRANT_URL", "http://localhost:6333"),
        api_key=os.getenv("QDRANT_API_KEY") or None,
    )


def _hydrate_tutor(state: dict[str, Any]) -> TutorConMemoria:
    tutor = TutorConMemoria(
        student_id=state["student_id"],
        materia=state.get("subject") or "la materia que el estudiante elija",
        nivel=state.get("level") or "secundario o universitario inicial",
        verbose=False,
        gestor=_build_memory_manager(),
    )
    tutor.historial = state.get("historial", [])
    tutor._historial_sesion_texto = state.get("historial_sesion_texto", [])

    if state.get("student_name") and tutor.perfil.nombre == "Estudiante":
        tutor.perfil.nombre = state["student_name"]
        tutor.gestor.guardar_perfil(tutor.perfil)

    return tutor


def _state_from_tutor(state: dict[str, Any], tutor: TutorConMemoria, result: dict[str, Any]) -> dict[str, Any]:
    state["historial"] = tutor.historial
    state["historial_sesion_texto"] = tutor._historial_sesion_texto
    state["turns"] = int(state.get("turns", 0)) + 1
    state["last_result"] = {
        "iteraciones_react": result.get("iteraciones_react"),
        "tokens_entrada": result.get("tokens_entrada"),
        "tokens_salida": result.get("tokens_salida"),
    }
    return state


def _run_tutor_sync(state: dict[str, Any], message: str) -> tuple[dict[str, Any], dict[str, Any]]:
    tutor = _hydrate_tutor(state)
    with traza_sesion(
        "api_tutor_memoria_stream",
        student_id=state["student_id"],
        patron="p01",
        assignment_id=state["session_id"],
        endpoint="/api/v1/tutor/chat/stream",
    ):
        result = tutor.run(pregunta=message)
    return _state_from_tutor(state, tutor, result), result


def _run_tutor_stream_sync(
    state: dict[str, Any],
    message: str,
    loop: asyncio.AbstractEventLoop,
    queue: asyncio.Queue,
) -> None:
    tutor = _hydrate_tutor(state)
    try:
        with traza_sesion(
            "api_tutor_memoria_stream",
            student_id=state["student_id"],
            patron="p01",
            assignment_id=state["session_id"],
            endpoint="/api/v1/tutor/chat/stream",
            streaming="native",
        ):
            for event in tutor.run_stream(pregunta=message):
                if event.get("type") == "token":
                    loop.call_soon_threadsafe(queue.put_nowait, event)
                    continue

                if event.get("type") == "done":
                    result = event.get("result", {})
                    updated_state = _state_from_tutor(state, tutor, result)
                    loop.call_soon_threadsafe(queue.put_nowait, {
                        "type": "done",
                        "result": result,
                        "state": updated_state,
                    })
                    return
    except Exception as exc:
        loop.call_soon_threadsafe(queue.put_nowait, {"type": "error", "content": str(exc)})
    finally:
        loop.call_soon_threadsafe(queue.put_nowait, {"type": "stop"})


async def stream_tutor_response(request: TutorChatRequest, store: SessionStore) -> AsyncIterator[str]:
    state = await store.get(request.session_id)
    if state is None:
        state = empty_session_state(
            request.student_id,
            request.session_id,
            request.student_name,
            request.subject,
            request.level,
        )
    elif state.get("student_id") != request.student_id:
        yield sse(TutorSSEEvent(
            type="error",
            content="La session_id pertenece a otro student_id.",
            metadata={"session_id": request.session_id},
        ))
        return
    else:
        if request.student_name:
            state["student_name"] = request.student_name
        if request.subject:
            state["subject"] = request.subject
        if request.level:
            state["level"] = request.level

    yield sse(TutorSSEEvent(
        type="status",
        content="Procesando pregunta con el tutor.",
        metadata={"session_id": request.session_id},
    ))

    queue: asyncio.Queue = asyncio.Queue()
    loop = asyncio.get_running_loop()
    worker = threading.Thread(
        target=_run_tutor_stream_sync,
        args=(state, request.message, loop, queue),
        daemon=True,
    )
    worker.start()

    try:
        while True:
            event = await queue.get()
            event_type = event.get("type")

            if event_type == "token":
                yield sse(TutorSSEEvent(type="token", content=event.get("content", "")))
                continue

            if event_type == "done":
                result = event.get("result", {})
                updated_state = event.get("state", state)
                await store.save(request.session_id, updated_state)
                yield sse(TutorSSEEvent(
                    type="done",
                    metadata={
                        "session_id": request.session_id,
                        "turns": updated_state.get("turns", 0),
                        "iteraciones_react": result.get("iteraciones_react"),
                        "tokens_entrada": result.get("tokens_entrada"),
                        "tokens_salida": result.get("tokens_salida"),
                        "streaming": "native",
                    },
                ))
                continue

            if event_type == "error":
                yield sse(TutorSSEEvent(
                    type="error",
                    content=event.get("content", ""),
                    metadata={"session_id": request.session_id},
                ))
                continue

            if event_type == "stop":
                break
    finally:
        worker.join(timeout=0.1)
        flush()


async def finalize_tutor_session(student_id: str, session_id: str, store: SessionStore) -> dict[str, Any]:
    state = await store.get(session_id)
    if state is None:
        return {"mensaje": "No hay estado de conversación para finalizar."}
    if state.get("student_id") != student_id:
        raise ValueError("La session_id pertenece a otro student_id.")

    tutor = _hydrate_tutor(state)
    with traza_sesion(
        "api_tutor_memoria_finalize",
        student_id=student_id,
        patron="p01",
        assignment_id=session_id,
        endpoint="/api/v1/tutor/session/end",
    ):
        result = await asyncio.to_thread(tutor.finalizar_sesion)

    await store.delete(session_id)
    flush()
    return result
