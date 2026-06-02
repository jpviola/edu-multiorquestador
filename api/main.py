from __future__ import annotations

import os
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import RedirectResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles

from api.schemas import (
    HealthResponse,
    TutorChatRequest,
    TutorSessionEndRequest,
    TutorSessionEndResponse,
)
from api.state import SessionStore, create_session_store
from api.tutor_service import finalize_tutor_session, stream_tutor_response
from core.observabilidad import init_langfuse


def _cors_origins() -> list[str]:
    raw = os.getenv("CORS_ORIGINS", "http://localhost:3000,http://127.0.0.1:3000")
    return [origin.strip() for origin in raw.split(",") if origin.strip()]


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_langfuse(silent=True)
    app.state.session_store = await create_session_store()
    yield
    store: SessionStore = app.state.session_store
    await store.close()


app = FastAPI(
    title="Multi-Orquestador Educativo API",
    version="1.0.0",
    description="Backend FastAPI con SSE, Redis, memoria educativa y trazas Langfuse.",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=_cors_origins(),
    allow_credentials=True,
    allow_methods=["GET", "POST", "OPTIONS"],
    allow_headers=["*"],
)

WEB_DIR = Path(__file__).resolve().parent.parent / "web"
if WEB_DIR.exists():
    app.mount("/app", StaticFiles(directory=WEB_DIR, html=True), name="web")


@app.get("/", include_in_schema=False)
async def root() -> RedirectResponse:
    return RedirectResponse(url="/app/")


@app.get("/health", response_model=HealthResponse)
async def health() -> HealthResponse:
    store: SessionStore = app.state.session_store
    return HealthResponse(
        status="ok",
        service="multi-orquestador-api",
        state_backend=store.name,
    )


@app.post("/api/v1/tutor/chat/stream")
async def tutor_chat_stream(request: TutorChatRequest) -> StreamingResponse:
    store: SessionStore = app.state.session_store
    return StreamingResponse(
        stream_tutor_response(request, store),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
        },
    )


@app.post("/api/v1/tutor/session/end", response_model=TutorSessionEndResponse)
async def tutor_session_end(request: TutorSessionEndRequest) -> TutorSessionEndResponse:
    store: SessionStore = app.state.session_store
    try:
        result = await finalize_tutor_session(request.student_id, request.session_id, store)
    except ValueError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc

    return TutorSessionEndResponse(
        student_id=request.student_id,
        session_id=request.session_id,
        finalized=True,
        result=result,
    )
