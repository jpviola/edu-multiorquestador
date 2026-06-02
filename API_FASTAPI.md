# FastAPI Backend

Backend de produccion para el multi-orquestador educativo.

## Arquitectura

```text
Frontend React/Next.js
  -> FastAPI / SSE
  -> Redis: estado corto de sesion
  -> TutorConMemoria: Patron 1
  -> Qdrant opcional: memoria larga
  -> Langfuse opcional: trazas y generaciones
```

## Desarrollo Local

```powershell
python -m pip install -r requirements.txt
python -m uvicorn api.main:app --reload --host 127.0.0.1 --port 8000
```

Web app:

```text
http://127.0.0.1:8000/app/
```

Health check:

```powershell
curl http://127.0.0.1:8000/health
```

Si Redis no esta disponible y `REQUIRE_REDIS=false`, la API usa memoria local volatil.

## Docker Compose

```powershell
docker compose up --build
```

Servicios:

- API: `http://localhost:8000`
- Redis: `localhost:6379`
- Qdrant: `http://localhost:6333`

## Streaming SSE

Endpoint:

```text
POST /api/v1/tutor/chat/stream
```

Body:

```json
{
  "student_id": "demo_001",
  "session_id": "sesion_demo_001",
  "student_name": "Maria",
  "subject": "historia",
  "level": "secundario",
  "message": "No entiendo la regla de la cadena."
}
```

Eventos:

- `status`: la peticion entro al backend.
- `token`: fragmentos de respuesta del tutor.
- `done`: fin de turno con metadata de tokens/iteraciones.
- `error`: error de ejecucion.

Nota de implementacion: el endpoint responde `status` de inmediato, ejecuta el
Patron 1 en un thread para no bloquear el event loop y emite tokens reales desde
`client.messages.stream(...)`. Si el modelo solicita herramientas, el bucle ReAct
continua hasta producir el turno final.

Ejemplo frontend:

```js
const response = await fetch("http://127.0.0.1:8000/api/v1/tutor/chat/stream", {
  method: "POST",
  headers: { "Content-Type": "application/json" },
  body: JSON.stringify({
    student_id: "demo_001",
    session_id: "sesion_demo_001",
    student_name: "Maria",
    subject: "matematica",
    level: "secundario",
    message: "No entiendo la regla de la cadena."
  })
});

const reader = response.body.getReader();
const decoder = new TextDecoder();

while (true) {
  const { value, done } = await reader.read();
  if (done) break;
  console.log(decoder.decode(value));
}
```

## Finalizar Sesion

Cuando el estudiante termina, llamar:

```text
POST /api/v1/tutor/session/end
```

Body:

```json
{
  "student_id": "demo_001",
  "session_id": "sesion_demo_001"
}
```

Esto ejecuta `TutorConMemoria.finalizar_sesion()`, extrae insights pedagogicos y guarda memoria larga.

## Variables Clave

- `ANTHROPIC_API_KEY`: obligatoria para usar el tutor.
- `REDIS_URL`: `redis://localhost:6379/0`.
- `REQUIRE_REDIS`: `true` en produccion.
- `USE_QDRANT_MEMORY`: `true` para memoria larga en Qdrant.
- `QDRANT_URL`: `http://localhost:6333`.
- `LANGFUSE_PUBLIC_KEY`, `LANGFUSE_SECRET_KEY`, `LANGFUSE_HOST`: observabilidad opcional.
- `CORS_ORIGINS`: origenes permitidos del frontend.
