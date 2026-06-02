from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field


class TutorChatRequest(BaseModel):
    student_id: str = Field(..., min_length=1, max_length=128)
    session_id: str = Field(..., min_length=1, max_length=128)
    message: str = Field(..., min_length=1, max_length=8000)
    student_name: str | None = Field(default=None, max_length=128)
    subject: str | None = Field(default=None, max_length=128)
    level: str | None = Field(default=None, max_length=128)


class TutorSessionEndRequest(BaseModel):
    student_id: str = Field(..., min_length=1, max_length=128)
    session_id: str = Field(..., min_length=1, max_length=128)


class TutorSessionEndResponse(BaseModel):
    student_id: str
    session_id: str
    finalized: bool
    result: dict[str, Any]


class TutorSSEEvent(BaseModel):
    type: Literal["status", "token", "done", "error"]
    content: str = ""
    metadata: dict[str, Any] = Field(default_factory=dict)


class HealthResponse(BaseModel):
    status: Literal["ok"]
    service: str
    state_backend: str
