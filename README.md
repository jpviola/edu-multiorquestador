# Edu Multi-Orchestrator

A backend and web application for experimenting with AI agent patterns in education: Socratic tutoring with memory, multi-agent assessment, iterative practice, progressive refinement, multi-perspective debate, and guided research.

The project is written in Python and exposes a FastAPI backend with Server-Sent Events (SSE) streaming for real-time chat experiences. It includes optional observability with Langfuse, short-term session state with Redis, and long-term pedagogical memory with local JSON or Qdrant.

## Technical Features

- **FastAPI** HTTP backend.
- **Server-Sent Events (SSE)** for streaming tutor responses.
- **Anthropic SDK** using `messages.stream(...)` for native live token streaming.
- **ReAct-style loop** with SymPy tools for mathematical queries when needed.
- **Session state** stored in Redis, with an in-memory fallback for local development.
- **Long-term pedagogical memory** backed by local JSON or Qdrant.
- **Langfuse v4 observability** for traces, generations, token usage, and educational scores.
- **Integrated static frontend** served by FastAPI at `/app/`.
- **Markdown + MathJax rendering** for LaTeX formulas and structured educational answers.
- **Docker Compose** setup for API, Redis, and Qdrant.

## Project Structure

```text
api/                  FastAPI app, schemas, state management, and SSE services
core/                 LLM client, pipeline primitives, memory, and observability
patterns/             Educational agent patterns
web/                  Integrated static web app
main.py               Interactive CLI demo menu
docker-compose.yml    API + Redis + Qdrant services
Dockerfile.api        Backend container image
API_FASTAPI.md        FastAPI usage guide
```

## Included Agent Patterns

- **P01 Individual Tutor / Tutor with Memory**  
  Multi-turn Socratic chat, mathematical tools, and pedagogical memory.

- **P02 Sequential Assessment**  
  Specialized agents for format, content, grammar, plagiarism heuristics, and final synthesis.

- **P04 Iterative Practice**  
  Mastery loop based on consecutive correct answers and SymPy-assisted evaluation.

- **P06 Progressive Refinement**  
  Iterative improvement of documents or projects until a quality threshold is reached.

- **P07 Coordinator**  
  Subject classification and routing to specialized tutors.

- **P09 Multi-Perspective Debate**  
  Debate simulation between agents with differentiated roles.

- **P10 Guided ReAct Research**  
  Step-by-step research flow with tools and iterative reasoning.

## Requirements

- Python 3.12+
- Anthropic API key
- Optional: Redis
- Optional: Qdrant
- Optional: Langfuse

Install dependencies:

```powershell
python -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
```

## Configuration

Copy `.env.example` to `.env`:

```powershell
Copy-Item .env.example .env
```

Main environment variables:

```env
ANTHROPIC_API_KEY=sk-ant-...

LANGFUSE_PUBLIC_KEY=pk-lf-...
LANGFUSE_SECRET_KEY=sk-lf-...
LANGFUSE_HOST=https://cloud.langfuse.com

REDIS_URL=redis://localhost:6379/0
REQUIRE_REDIS=false
SESSION_TTL_SECONDS=86400

USE_QDRANT_MEMORY=false
QDRANT_URL=http://localhost:6333
QDRANT_API_KEY=
```

## Running Locally

Start the backend and integrated web app:

```powershell
.venv\Scripts\python.exe -m uvicorn api.main:app --host 127.0.0.1 --port 8000
```

Open the web app:

```text
http://127.0.0.1:8000/app/
```

Health check:

```text
http://127.0.0.1:8000/health
```

On Windows/OneDrive, if `--reload` fails because of `watchfiles`, run the server without reload. Alternative reload command:

```powershell
$env:WATCHFILES_FORCE_POLLING="true"
.venv\Scripts\python.exe -m uvicorn api.main:app --reload --reload-dir api --reload-dir web --reload-dir core --reload-dir patterns --host 127.0.0.1 --port 8000
```

## Docker Compose

```powershell
docker compose up --build
```

Services:

- API: `http://localhost:8000`
- Redis: `localhost:6379`
- Qdrant: `http://localhost:6333`

## Main API Endpoints

### `GET /health`

Returns backend status and the active session-state backend.

### `POST /api/v1/tutor/chat/stream`

Streams a response from the tutor with memory.

Request body:

```json
{
  "student_id": "demo_001",
  "session_id": "session_001",
  "student_name": "Maria",
  "subject": "history",
  "level": "secondary school",
  "message": "I want to understand the French Revolution"
}
```

SSE events:

- `status`
- `token`
- `done`
- `error`

### `POST /api/v1/tutor/session/end`

Finalizes a tutoring session, extracts pedagogical insights, and updates long-term memory.

```json
{
  "student_id": "demo_001",
  "session_id": "session_001"
}
```

## Observability

The Langfuse integration records:

- session-level traces;
- Anthropic generations;
- input/output token usage;
- educational scores for assessment-oriented patterns;
- metadata such as `student_id`, `session_id`, `patron`, and endpoint.

If Langfuse credentials are not configured, the application still runs normally without remote observability.

## Security and Local Data

The repository ignores:

- `.env`
- `.venv/`
- `memoria/`
- `qdrant_storage/`
- `redis_data/`
- caches and logs

Do not commit API keys or real student memory data.

## Current Status

This repository is a functional foundation for moving from educational agent scripts to a scalable backend architecture. The first implemented web flow is the Tutor with Memory. The remaining patterns already exist as reusable domain logic and can be exposed later as additional endpoints and frontend screens.
