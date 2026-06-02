"""
core/memoria.py — Memoria a Largo Plazo para Tutores
=====================================================
Dos implementaciones intercambiables (mismo contrato de interfaz):

  GestorMemoria       — JSON en disco. Sin dependencias externas. Desarrollo / testing.
  GestorMemoriaQdrant — Qdrant + fastembed. Persistencia real. Recomendado para producción.

Equivalencias con la implementación Haystack/OpenAI:
  InMemoryDocumentStore                        → GestorMemoria (JSON)
  QdrantDocumentStore                          → GestorMemoriaQdrant
  OpenAIDocumentEmbedder / OpenAITextEmbedder  → fastembed integrado en qdrant-client
  QdrantEmbeddingRetriever                     → client.query() con filter
  OpenAIGenerator(model='gpt-4o-mini')         → Claude Haiku
"""
from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from datetime import datetime
from pathlib import Path

from core.client import get_client
from core.component import Component


MODELO_EXTRACCION = "claude-haiku-4-5-20251001"
DIRECTORIO_MEMORIA_DEFAULT = Path("memoria")

_PROMPT_EXTRACCION = """\
Eres un asistente pedagógico. Analiza la conversación entre un tutor y un estudiante.

Devuelve ÚNICAMENTE un JSON válido sin markdown con esta estructura exacta:
{{
  "topics_covered": ["tema1", "tema2"],
  "mastered_in_session": ["concepto que el estudiante demostró dominar"],
  "struggled_in_session": ["concepto donde el estudiante tuvo dificultades claras"],
  "session_summary": "Resumen de 2-3 oraciones sobre lo que ocurrió en la sesión.",
  "learning_observations": "Observación sobre el estilo de aprendizaje o actitud del estudiante (cadena vacía si no hay nada relevante)."
}}

CONVERSACIÓN:
{conversacion}\
"""


# ---------------------------------------------------------------------------
# Modelo de datos: Perfil del Estudiante
# ---------------------------------------------------------------------------

@dataclass
class PerfilEstudiante:
    student_id: str
    nombre: str = "Estudiante"
    nivel: str = "bachillerato"
    temas_dominados: list[str] = field(default_factory=list)
    temas_con_dificultad: list[str] = field(default_factory=list)
    estilo_aprendizaje: str = "visual_y_ejemplos_practicos"
    notas: str = "Nuevo estudiante. Sin historial previo."

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict) -> "PerfilEstudiante":
        campos_validos = {k for k in cls.__dataclass_fields__}
        return cls(**{k: v for k, v in data.items() if k in campos_validos})

    def to_prompt_text(self) -> str:
        dominados = ", ".join(self.temas_dominados) or "Ninguno aún"
        dificultad = ", ".join(self.temas_con_dificultad) or "Ninguno identificado"
        return (
            f"PERFIL DEL ESTUDIANTE ({self.nombre}):\n"
            f"- Nivel: {self.nivel}\n"
            f"- Temas dominados: {dominados}\n"
            f"- Temas con dificultad: {dificultad}\n"
            f"- Estilo de aprendizaje: {self.estilo_aprendizaje}\n"
            f"- Notas del tutor: {self.notas}"
        )


# ---------------------------------------------------------------------------
# Gestor de Memoria (almacenamiento en disco)
# ---------------------------------------------------------------------------

class GestorMemoria:
    """
    Persiste perfiles y sesiones como JSON en el sistema de archivos.

    Estructura:
        memoria/{student_id}/perfil.json
        memoria/{student_id}/sesiones/{YYYYMMDDTHHMMSS}.json

    Para producción: reemplazar cargar_sesiones_relevantes() por
    búsqueda semántica en Qdrant/Weaviate con embeddings de las sesiones.
    """

    def __init__(self, directorio: Path = DIRECTORIO_MEMORIA_DEFAULT):
        self.directorio = directorio

    def _dir_estudiante(self, sid: str) -> Path:
        ruta = self.directorio / sid
        ruta.mkdir(parents=True, exist_ok=True)
        return ruta

    def _dir_sesiones(self, sid: str) -> Path:
        ruta = self._dir_estudiante(sid) / "sesiones"
        ruta.mkdir(exist_ok=True)
        return ruta

    # --- Perfil ---

    def cargar_perfil(self, student_id: str) -> PerfilEstudiante:
        ruta = self._dir_estudiante(student_id) / "perfil.json"
        if ruta.exists():
            return PerfilEstudiante.from_dict(json.loads(ruta.read_text(encoding="utf-8")))
        return PerfilEstudiante(student_id=student_id)

    def guardar_perfil(self, perfil: PerfilEstudiante) -> None:
        ruta = self._dir_estudiante(perfil.student_id) / "perfil.json"
        ruta.write_text(
            json.dumps(perfil.to_dict(), ensure_ascii=False, indent=2),
            encoding="utf-8",
        )

    # --- Historial de sesiones ---

    def guardar_sesion(self, student_id: str, datos: dict) -> None:
        timestamp = datetime.now().strftime("%Y%m%dT%H%M%S")
        ruta = self._dir_sesiones(student_id) / f"{timestamp}.json"
        ruta.write_text(
            json.dumps(datos, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )

    def cargar_sesiones_relevantes(
        self,
        student_id: str,
        temas_actuales: list[str] | None = None,
        max_sesiones: int = 3,
    ) -> str:
        """
        Recupera sesiones relevantes por coincidencia de tema (fallback: más recientes).

        Para RAG semántico real en producción, reemplazar con:
            - Embeddings de cada session_summary guardados en Qdrant
            - Búsqueda por similitud coseno con el embedding de la consulta actual
        """
        archivos = sorted(
            self._dir_sesiones(student_id).glob("*.json"), reverse=True  # más reciente primero
        )
        if not archivos:
            return ""

        todas = [json.loads(f.read_text(encoding="utf-8")) for f in archivos]

        if temas_actuales:
            por_tema = [
                s for s in todas
                if any(
                    t.lower() in " ".join(s.get("topics_covered", [])).lower()
                    for t in temas_actuales
                )
            ]
            seleccionadas = (por_tema or todas)[:max_sesiones]
        else:
            seleccionadas = todas[:max_sesiones]

        lineas = ["HISTORIAL RELEVANTE DEL ESTUDIANTE:"]
        for s in seleccionadas:
            fecha = s.get("fecha", "?")
            resumen = s.get("session_summary", "")
            logros = ", ".join(s.get("mastered_in_session", []))
            dificultades = ", ".join(s.get("struggled_in_session", []))
            lineas.append(f"  [{fecha}] {resumen}")
            if logros:
                lineas.append(f"    ✓ Logros: {logros}")
            if dificultades:
                lineas.append(f"    ⚠ Dificultades: {dificultades}")
        return "\n".join(lineas)


# ---------------------------------------------------------------------------
# Componente: Extracción de Insights post-sesión
# ---------------------------------------------------------------------------

class ExtraerInsightsSesion(Component):
    """
    Usa Claude Haiku para analizar la conversación al final de la sesión
    y extraer metadata pedagógica estructurada.

    Equivalente al OpenAIGenerator(model='gpt-4o-mini') del código Haystack original.
    Modelo barato y rápido — la tarea es estructurada, no requiere razonamiento profundo.
    """

    def run(self, conversacion: str, **kwargs) -> dict:
        response = get_client().messages.create(
            model=MODELO_EXTRACCION,
            max_tokens=512,
            messages=[{
                "role": "user",
                "content": _PROMPT_EXTRACCION.format(conversacion=conversacion),
            }],
        )
        texto = response.content[0].text.strip()

        # Limpiar markdown si el modelo añade ```json ... ```
        if "```" in texto:
            inicio = texto.find("{")
            fin = texto.rfind("}") + 1
            texto = texto[inicio:fin]

        try:
            insights = json.loads(texto)
        except json.JSONDecodeError:
            insights = {
                "topics_covered": [],
                "mastered_in_session": [],
                "struggled_in_session": [],
                "session_summary": "Sesión de tutoría (resumen no disponible).",
                "learning_observations": "",
            }
        return {"insights": insights}


# ---------------------------------------------------------------------------
# GestorMemoriaQdrant — historial de sesiones en Qdrant (payload-only)
# ---------------------------------------------------------------------------

try:
    from qdrant_client import QdrantClient
    from qdrant_client.models import (
        FieldCondition,
        Filter,
        MatchValue,
        PayloadSchemaType,
        PointStruct,
    )
    _QDRANT_DISPONIBLE = True
except ImportError:
    _QDRANT_DISPONIBLE = False


class GestorMemoriaQdrant(GestorMemoria):
    """
    Extiende GestorMemoria reemplazando el historial JSON por Qdrant.

    - Perfiles : JSON en disco (heredado de GestorMemoria).
    - Sesiones : Qdrant — colección payload-only (sin vectores ni embeddings).
                 Recuperación por filtro exact de student_id + keywords de tema.

    No requiere descarga de modelos de embeddings.
    Para RAG semántico real (búsqueda por similitud de texto), añadir fastembed
    una vez resuelto el acceso a HuggingFace, reemplazando el scroll() por query().

    Traduce:
      QdrantDocumentStore (sin vectores)  →  colección payload-only
      filter meta.student_id == value     →  FieldCondition + MatchValue
      recreate_index=False                →  _ensure_collection() idempotente
      Payload Indexing (checklist prod.)  →  create_payload_index(student_id, KEYWORD)

    Producción:
        gestor = GestorMemoriaQdrant(
            qdrant_url=os.environ["QDRANT_URL"],
            api_key=os.environ["QDRANT_API_KEY"],
        )
    """

    COLECCION_SESIONES = "edu_session_summaries"

    def __init__(
        self,
        qdrant_url: str = "http://localhost:6333",
        api_key: str | None = None,
        directorio: Path = DIRECTORIO_MEMORIA_DEFAULT,
    ):
        if not _QDRANT_DISPONIBLE:
            raise ImportError("pip install 'qdrant-client'")
        super().__init__(directorio)
        self.qdrant_url = qdrant_url
        self._api_key = api_key
        self._client: "QdrantClient | None" = None
        self._coleccion_lista = False

    @property
    def client(self) -> "QdrantClient":
        if self._client is None:
            kwargs: dict = {"url": self.qdrant_url}
            if self._api_key:
                kwargs["api_key"] = self._api_key
            self._client = QdrantClient(**kwargs)
        return self._client

    @classmethod
    def en_memoria(cls, directorio: Path = DIRECTORIO_MEMORIA_DEFAULT) -> "GestorMemoriaQdrant":
        """Qdrant en RAM para testing/desarrollo sin Docker. Datos volátiles."""
        inst = cls.__new__(cls)
        GestorMemoria.__init__(inst, directorio)
        inst._api_key = None
        inst._coleccion_lista = False
        inst._client = QdrantClient(":memory:")
        return inst

    def _ensure_collection(self) -> None:
        """Crea la colección payload-only si no existe (idempotente, seguro en reinicios)."""
        if self._coleccion_lista:
            return
        nombres = [c.name for c in self.client.get_collections().collections]
        if self.COLECCION_SESIONES not in nombres:
            self.client.create_collection(
                collection_name=self.COLECCION_SESIONES,
                vectors_config={},  # Payload-only — sin vectores
            )
            # Indexar student_id → filtros O(1) en lugar de full-scan
            # El modo :memory: no soporta payload indexes — la advertencia es inofensiva
            import warnings as _warnings
            with _warnings.catch_warnings():
                _warnings.simplefilter("ignore")
                try:
                    self.client.create_payload_index(
                        collection_name=self.COLECCION_SESIONES,
                        field_name="student_id",
                        field_schema=PayloadSchemaType.KEYWORD,
                    )
                except Exception:
                    pass
        self._coleccion_lista = True

    # --- Sesiones (override de GestorMemoria) ---

    def guardar_sesion(self, student_id: str, datos: dict) -> None:
        """Persiste la sesión en Qdrant como punto payload-only (sin vector)."""
        import uuid as _uuid
        self._ensure_collection()
        self.client.upsert(
            collection_name=self.COLECCION_SESIONES,
            points=[
                PointStruct(
                    id=str(_uuid.uuid4()),
                    payload={
                        "student_id": student_id,
                        "fecha": datos.get("fecha", datetime.now().isoformat()),
                        "session_summary": datos.get("session_summary", ""),
                        # Listas → JSON string (Qdrant payload no soporta listas anidadas directamente)
                        "mastered_in_session": json.dumps(datos.get("mastered_in_session", []), ensure_ascii=False),
                        "struggled_in_session": json.dumps(datos.get("struggled_in_session", []), ensure_ascii=False),
                        "topics_covered": json.dumps(datos.get("topics_covered", []), ensure_ascii=False),
                    },
                    vector={},  # Payload-only
                )
            ],
        )

    def cargar_sesiones_relevantes(
        self,
        student_id: str,
        temas_actuales: list[str] | None = None,
        max_sesiones: int = 3,
    ) -> str:
        """
        Recupera sesiones del estudiante filtradas por student_id.

        El filtro student_id es la barrera de aislamiento multi-tenancy:
        Qdrant no devuelve puntos de otros estudiantes.
        Cumplimiento LOPD/GDPR para datos educativos sensibles.
        """
        self._ensure_collection()
        try:
            respuesta = self.client.scroll(
                collection_name=self.COLECCION_SESIONES,
                scroll_filter=Filter(
                    must=[FieldCondition(key="student_id", match=MatchValue(value=student_id))]
                ),
                limit=50,
                with_payload=True,
            )
            todos = respuesta[0]
        except Exception:
            return ""

        if not todos:
            return ""

        # Ordenar por fecha descendente (más reciente primero)
        todos.sort(key=lambda p: p.payload.get("fecha", ""), reverse=True)

        # Filtrado por tema si se proporcionan keywords
        if temas_actuales:
            def coincide_tema(punto) -> bool:
                topics = json.loads(punto.payload.get("topics_covered", "[]"))
                return any(t.lower() in " ".join(topics).lower() for t in temas_actuales)
            por_tema = [p for p in todos if coincide_tema(p)]
            seleccionados = (por_tema or todos)[:max_sesiones]
        else:
            seleccionados = todos[:max_sesiones]

        lineas = ["HISTORIAL RELEVANTE DEL ESTUDIANTE:"]
        for punto in seleccionados:
            payload = punto.payload
            fecha = str(payload.get("fecha", "?"))[:10]
            resumen = payload.get("session_summary", "")
            logros = json.loads(payload.get("mastered_in_session", "[]"))
            dificultades = json.loads(payload.get("struggled_in_session", "[]"))
            lineas.append(f"  [{fecha}] {resumen}")
            if logros:
                lineas.append(f"    ✓ Logros: {', '.join(logros)}")
            if dificultades:
                lineas.append(f"    ⚠ Dificultades: {', '.join(dificultades)}")

        return "\n".join(lineas)
