# Edu Multi-Orquestador

Backend y web app para experimentar con patrones de agentes de IA aplicados a educacion: tutor socratico con memoria, evaluacion multiagente, practica iterativa, refinamiento progresivo, debate multiperspectiva e investigacion guiada.

El proyecto esta escrito en Python y expone una API FastAPI con streaming SSE para una experiencia de chat en tiempo real. Incluye observabilidad con Langfuse, memoria corta con Redis y memoria larga opcional con Qdrant.

## Caracteristicas Tecnicas

- **FastAPI** como backend HTTP.
- **Server-Sent Events (SSE)** para streaming de respuestas del tutor.
- **Anthropic SDK** con `messages.stream(...)` para tokens nativos en vivo.
- **Patron ReAct** con herramientas SymPy para consultas matematicas cuando corresponde.
- **Memoria de sesion** en Redis, con fallback local en memoria para desarrollo.
- **Memoria pedagogica a largo plazo** en JSON local o Qdrant.
- **Observabilidad Langfuse v4** para trazas, generaciones y scores educativos.
- **Frontend estatico integrado** servido por FastAPI en `/app/`.
- **Render Markdown + MathJax** para respuestas con formulas LaTeX.
- **Docker Compose** para levantar API, Redis y Qdrant.

## Estructura

```text
api/                  FastAPI, schemas, estado y servicios SSE
core/                 Cliente LLM, pipeline, memoria y observabilidad
patterns/             Patrones de agentes educativos
web/                  Web app estatica integrada
main.py               Menu CLI interactivo de demos
docker-compose.yml    API + Redis + Qdrant
Dockerfile.api        Imagen de backend
API_FASTAPI.md        Guia de uso de la API
```

## Patrones Incluidos

- **P01 Tutor Individual / Tutor con Memoria**
  Chat socratico multi-turno, herramientas matematicas y memoria pedagogica.

- **P02 Evaluacion Secuencial**
  Agentes especializados para formato, contenido, gramatica, plagio y sintesis final.

- **P04 Practica Iterativa**
  Bucle de dominio con racha de respuestas correctas y evaluacion con SymPy.

- **P06 Refinamiento Progresivo**
  Iteraciones de mejora de documentos/proyectos hasta alcanzar un umbral de calidad.

- **P07 Coordinador**
  Clasificacion de materia y enrutamiento a tutores especializados.

- **P09 Debate Multiperspectiva**
  Simulacion de debate entre agentes con roles diferenciados.

- **P10 ReAct Investigacion Guiada**
  Investigacion paso a paso con herramientas y razonamiento iterativo.

## Requisitos

- Python 3.12+
- Cuenta/API key de Anthropic
- Opcional: Redis
- Opcional: Qdrant
- Opcional: Langfuse

Instalar dependencias:

```powershell
python -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
```

## Configuracion

Copiar `.env.example` a `.env`:

```powershell
Copy-Item .env.example .env
```

Variables principales:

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

## Ejecutar en Local

Backend + web app:

```powershell
.venv\Scripts\python.exe -m uvicorn api.main:app --host 127.0.0.1 --port 8000
```

Abrir:

```text
http://127.0.0.1:8000/app/
```

Health check:

```text
http://127.0.0.1:8000/health
```

En Windows/OneDrive, si `--reload` falla por `watchfiles`, usar el comando sin reload. Alternativa:

```powershell
$env:WATCHFILES_FORCE_POLLING="true"
.venv\Scripts\python.exe -m uvicorn api.main:app --reload --reload-dir api --reload-dir web --reload-dir core --reload-dir patterns --host 127.0.0.1 --port 8000
```

## Docker Compose

```powershell
docker compose up --build
```

Servicios:

- API: `http://localhost:8000`
- Redis: `localhost:6379`
- Qdrant: `http://localhost:6333`

## Endpoints Principales

### `GET /health`

Devuelve estado del backend y backend de sesion activo.

### `POST /api/v1/tutor/chat/stream`

Chat streaming del tutor con memoria.

Body:

```json
{
  "student_id": "demo_001",
  "session_id": "session_001",
  "student_name": "Maria",
  "subject": "historia",
  "level": "secundario",
  "message": "Quiero entender la Revolucion Francesa"
}
```

Eventos SSE:

- `status`
- `token`
- `done`
- `error`

### `POST /api/v1/tutor/session/end`

Finaliza una sesion, extrae insights pedagogicos y actualiza memoria.

```json
{
  "student_id": "demo_001",
  "session_id": "session_001"
}
```

## Observabilidad

La integracion Langfuse registra:

- trazas por sesion;
- generaciones Anthropic;
- tokens de entrada/salida;
- scores educativos de patrones evaluativos;
- metadata como `student_id`, `session_id`, `patron` y endpoint.

Si no hay credenciales Langfuse configuradas, la app funciona igual sin observabilidad remota.

## Seguridad y Datos Locales

El repositorio ignora:

- `.env`
- `.venv/`
- `memoria/`
- `qdrant_storage/`
- `redis_data/`
- caches y logs

No subir claves ni memorias reales de estudiantes al repositorio.

## Estado del Proyecto

Este repositorio es una base funcional para pasar de scripts de agentes educativos a una arquitectura de backend escalable. El primer flujo web implementado es el Tutor con Memoria; el resto de patrones ya existe como logica reutilizable y puede exponerse como endpoints/pantallas adicionales.
