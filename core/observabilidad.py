"""
core/observabilidad.py — Observabilidad con Langfuse 4.x
=========================================================
Tres niveles de instrumentación, de menor a mayor invasividad:

  Nivel 1 — Automático   : get_client_observado() envuelve messages.create()
                           → Cada llamada LLM queda registrada como Generation
                           → Zero cambios en los patrones existentes

  Nivel 2 — Pipeline     : traza_sesion() / @observar
                           → Agrupa todas las LLM calls de una sesión bajo una traza
                           → 1 línea de cambio por entrypoint

  Nivel 3 — Scores       : registrar_scores_patronX()
                           → Métricas de calidad pedagógica explícitas
                           → Visibles en el dashboard de Langfuse

Variables de entorno:
  LANGFUSE_PUBLIC_KEY   = pk-lf-...   (obtenida en cloud.langfuse.com)
  LANGFUSE_SECRET_KEY   = sk-lf-...
  LANGFUSE_HOST         = https://cloud.langfuse.com  (o self-hosted)

Quickstart:
  1. pip install langfuse                         (ya en requirements.txt)
  2. Copiar variables a .env
  3. En cualquier entrypoint:

     from core.observabilidad import init_langfuse, traza_sesion, registrar_scores_patron2
     init_langfuse()

     with traza_sesion("evaluacion_ensayo", student_id="maria_001", patron="p02"):
         resultado = pipeline.run(ensayo=texto)
         registrar_scores_patron2(resultado)
"""
from __future__ import annotations

import os
from contextlib import contextmanager
from functools import wraps
from typing import Any, Callable

try:
    from langfuse import Langfuse, propagate_attributes
    _LANGFUSE_DISPONIBLE = True
except ImportError:
    _LANGFUSE_DISPONIBLE = False


# ---------------------------------------------------------------------------
# Singleton Langfuse
# ---------------------------------------------------------------------------

_lf: "Langfuse | None" = None


def init_langfuse(
    public_key: str | None = None,
    secret_key: str | None = None,
    host: str | None = None,
    silent: bool = False,
) -> bool:
    """
    Inicializa el cliente Langfuse. Lee credenciales de variables de entorno
    si no se pasan directamente.

    Returns True si la inicialización fue exitosa.
    """
    global _lf
    if _lf is not None:
        return True

    if not _LANGFUSE_DISPONIBLE:
        if not silent:
            print("[Observabilidad] Langfuse no instalado. Ejecuta: pip install langfuse")
        return False

    try:
        from dotenv import load_dotenv
        load_dotenv()
    except ImportError:
        pass

    pk = public_key or os.getenv("LANGFUSE_PUBLIC_KEY", "")
    sk = secret_key or os.getenv("LANGFUSE_SECRET_KEY", "")
    hs = host or os.getenv("LANGFUSE_HOST", "https://cloud.langfuse.com")

    credenciales_placeholder = pk.endswith("...") or sk.endswith("...")
    if not pk or not sk or credenciales_placeholder:
        if not silent:
            print("[Observabilidad] LANGFUSE_PUBLIC_KEY y LANGFUSE_SECRET_KEY requeridas.")
            print("  Obtén tus claves en: https://cloud.langfuse.com")
        return False

    _lf = Langfuse(public_key=pk, secret_key=sk, host=hs)
    if not silent:
        print(f"[Observabilidad] Langfuse inicializado. Dashboard: {hs}")
    return True


def get_langfuse() -> "Langfuse | None":
    """Retorna el cliente Langfuse o None si no está inicializado."""
    return _lf


def esta_activo() -> bool:
    return _lf is not None


# ---------------------------------------------------------------------------
# Nivel 1 — Automático: cliente Anthropic que registra Generation spans
# ---------------------------------------------------------------------------

class _MensajesObservados:
    """
    Envuelve anthropic.messages para registrar cada create() como Generation en Langfuse.

    Registra automáticamente:
      - Modelo, temperatura, max_tokens
      - Tokens de entrada y salida
      - Latencia implícita (inicio-fin del with)
      - Primer bloque de texto de la respuesta
    """

    def __init__(self, messages_api: Any, lf: "Langfuse") -> None:
        self._api = messages_api
        self._lf = lf

    def _observation_kwargs(self, kwargs: dict) -> dict:
        model: str = kwargs.get("model", "unknown")
        messages_in: list = kwargs.get("messages", [])
        system_preview = str(kwargs.get("system", ""))[:120]
        temp = kwargs.get("temperature", 1.0)
        return {
            "name": f"anthropic/{model}",
            "as_type": "generation",
            "model": model,
            "input": {
                "system_preview": system_preview,
                "messages": messages_in,
            },
            "model_parameters": {
                "temperature": temp,
                "max_tokens": kwargs.get("max_tokens"),
            },
        }

    def _texto_salida(self, response: Any) -> str:
        texto_salida = ""
        for bloque in response.content:
            if hasattr(bloque, "text"):
                texto_salida = bloque.text
                break
        return texto_salida

    def _usage_details(self, response: Any) -> dict[str, int] | None:
        usage_details = {}
        usage = getattr(response, "usage", None)
        if usage is not None:
            input_tokens = getattr(usage, "input_tokens", None)
            output_tokens = getattr(usage, "output_tokens", None)
            if input_tokens is not None:
                usage_details["input"] = input_tokens
            if output_tokens is not None:
                usage_details["output"] = output_tokens
        return usage_details or None

    def create(self, **kwargs) -> Any:
        with self._lf.start_as_current_observation(**self._observation_kwargs(kwargs)) as generation:
            response = self._api.create(**kwargs)

            # Registrar output y uso de tokens
            generation.update(
                output=self._texto_salida(response),
                usage_details=self._usage_details(response),
            )
            return response

    def stream(self, **kwargs) -> Any:
        return _StreamObservado(
            stream_manager=self._api.stream(**kwargs),
            lf=self._lf,
            observation_kwargs=self._observation_kwargs(kwargs),
            texto_salida=self._texto_salida,
            usage_details=self._usage_details,
        )


class _StreamObservado:
    """Context manager compatible con anthropic.messages.stream observado en Langfuse."""

    def __init__(
        self,
        stream_manager: Any,
        lf: "Langfuse",
        observation_kwargs: dict,
        texto_salida: Callable[[Any], str],
        usage_details: Callable[[Any], dict[str, int] | None],
    ) -> None:
        self._stream_manager = stream_manager
        self._lf = lf
        self._observation_kwargs = observation_kwargs
        self._texto_salida = texto_salida
        self._usage_details = usage_details
        self._generation_cm = None
        self._generation = None
        self._stream = None

    def __enter__(self) -> Any:
        self._generation_cm = self._lf.start_as_current_observation(**self._observation_kwargs)
        self._generation = self._generation_cm.__enter__()
        self._stream = self._stream_manager.__enter__()
        return self._stream

    def __exit__(self, exc_type, exc, exc_tb) -> None:
        try:
            if exc_type is None and self._stream is not None and self._generation is not None:
                response = self._stream.get_final_message()
                self._generation.update(
                    output=self._texto_salida(response),
                    usage_details=self._usage_details(response),
                )
        finally:
            if self._stream_manager is not None:
                self._stream_manager.__exit__(exc_type, exc, exc_tb)
            if self._generation_cm is not None:
                self._generation_cm.__exit__(exc_type, exc, exc_tb)


class _ClienteObservado:
    """
    Drop-in del cliente Anthropic con trazado automático de generation spans.

    Uso:
        from core.observabilidad import get_client_observado
        client = get_client_observado()
        # Idéntico a anthropic.Anthropic() pero todo queda en Langfuse
    """

    def __init__(self, cliente: Any, lf: "Langfuse") -> None:
        self._cliente = cliente
        self.messages = _MensajesObservados(cliente.messages, lf)

    def __getattr__(self, name: str) -> Any:
        return getattr(self._cliente, name)


def get_client_observado() -> Any:
    """
    Retorna el cliente Anthropic con trazado Langfuse si está activo,
    o el cliente normal si Langfuse no está configurado.

    Reemplaza get_client() en los entrypoints de producción.
    Todos los patrones siguen funcionando sin modificaciones.
    """
    from core.client import get_client
    cliente_base = get_client()

    return envolver_cliente_si_activo(cliente_base)


def envolver_cliente_si_activo(cliente_base: Any) -> Any:
    """
    Envuelve un cliente Anthropic existente si Langfuse esta activo.

    Este helper vive aqui para que core.client pueda ser el punto unico de
    acceso sin duplicar la logica de instrumentacion.
    """
    if _lf is None or isinstance(cliente_base, _ClienteObservado):
        return cliente_base

    return _ClienteObservado(cliente_base, _lf)


# ---------------------------------------------------------------------------
# Nivel 2 — Trazas de Pipeline: context manager + decorador
# ---------------------------------------------------------------------------

@contextmanager
def traza_sesion(
    nombre: str,
    student_id: str = "anonimo",
    patron: str = "",
    assignment_id: str = "",
    **metadata: Any,
):
    """
    Context manager que envuelve una sesión completa en una traza Langfuse.

    Todas las llamadas LLM dentro del bloque quedan agrupadas bajo esta traza.
    Si Langfuse no está activo, el bloque se ejecuta normalmente (sin overhead).

    Uso:
        with traza_sesion("evaluar_ensayo", student_id="maria_001", patron="p02"):
            resultado = pipeline.run(ensayo=texto)
            registrar_scores_patron2(resultado)
    """
    if _lf is None:
        yield  # No-op — el código corre igual sin Langfuse
        return

    extra = {k: v for k, v in metadata.items() if v}
    trace_metadata = {
        "student_id": student_id,
        "patron": patron,
        "assignment_id": assignment_id,
        **extra,
    }
    with _lf.start_as_current_observation(
        name=nombre,
        as_type="span",
        input={"student_id": student_id, "patron": patron, **extra},
        metadata=trace_metadata,
    ):
        with propagate_attributes(
            trace_name=nombre,
            user_id=student_id,
            session_id=assignment_id or None,
            metadata={k: str(v) for k, v in trace_metadata.items() if v},
            tags=[patron] if patron else None,
        ):
            yield


def observar(nombre: str | None = None, patron: str = "") -> Callable:
    """
    Decorador que crea una traza Langfuse para cada llamada a la función.

    Uso:
        @observar(nombre="evaluar_ensayo", patron="p02")
        def evaluar(ensayo, student_id):
            ...
    """
    def decorator(fn: Callable) -> Callable:
        @wraps(fn)
        def wrapper(*args, **kwargs):
            if _lf is None:
                return fn(*args, **kwargs)
            nombre_traza = nombre or fn.__name__
            with traza_sesion(nombre_traza, patron=patron):
                return fn(*args, **kwargs)
        return wrapper
    return decorator


# ---------------------------------------------------------------------------
# Nivel 3 — Scores Educativos: métricas específicas por patrón
# ---------------------------------------------------------------------------

class MetricasEducativas:
    """
    Nombres canónicos de métricas educativas.
    Usar estos nombres garantiza comparabilidad en el dashboard entre sesiones.

    Convención: edu.<patron>.<metrica>
    """
    # Patrón 2 — Evaluación de ensayo
    P2_FORMATO    = "edu.p2.score_formato"
    P2_CONTENIDO  = "edu.p2.score_contenido"
    P2_GRAMATICA  = "edu.p2.score_gramatica"
    P2_FINAL      = "edu.p2.score_final"
    P2_RIESGO_PLAGIO = "edu.p2.riesgo_plagio"

    # Patrón 4 — Práctica iterativa
    P4_DOMINIO_ALCANZADO  = "edu.p4.dominio_alcanzado"   # 0 o 1
    P4_INTENTOS           = "edu.p4.intentos_totales"
    P4_RACHA_FINAL        = "edu.p4.racha_final"
    P4_TASA_ACIERTOS      = "edu.p4.tasa_aciertos"       # 0.0-1.0

    # Patrón 6 — Refinamiento progresivo
    P6_SCORE_FINAL        = "edu.p6.score_final"
    P6_VERSIONES          = "edu.p6.versiones_totales"
    P6_COMPLETADO         = "edu.p6.completado"           # 0 o 1
    P6_DELTA_SCORE        = "edu.p6.delta_score"          # mejora entre v1 y vN

    # Patrón 1/7/10 — Sesiones de tutoría / ReAct
    SESION_TURNS          = "edu.sesion.turnos"
    SESION_HERRAMIENTAS   = "edu.sesion.herramientas_usadas"
    SESION_ITERACIONES    = "edu.sesion.iteraciones_react"

    # Generales
    TOKENS_ENTRADA  = "infra.tokens_entrada_total"
    TOKENS_SALIDA   = "infra.tokens_salida_total"
    LATENCIA_MS     = "infra.latencia_ms"


def registrar_scores_patron2(resultado: dict, riesgo_plagio: str = "") -> None:
    """
    Registra los scores del Patrón 2 (Evaluación Secuencial) en la traza activa.
    Llamar dentro de un bloque traza_sesion().
    """
    if _lf is None:
        return

    m = MetricasEducativas
    scores = {
        m.P2_FORMATO:   resultado.get("score_formato", 0),
        m.P2_CONTENIDO: resultado.get("score_contenido", 0),
        m.P2_GRAMATICA: resultado.get("score_gramatica", 0),
        m.P2_FINAL:     resultado.get("score_final", 0),
    }
    for nombre, valor in scores.items():
        if valor:
            _lf.score_current_trace(name=nombre, value=float(valor))

    if riesgo_plagio:
        # Convertir a escala numérica para facilitar alertas en Langfuse
        riesgo_num = {"bajo": 0.0, "medio": 0.5, "alto": 1.0}.get(riesgo_plagio, -1)
        if riesgo_num >= 0:
            _lf.score_current_trace(
                name=m.P2_RIESGO_PLAGIO,
                value=riesgo_num,
                comment=f"riesgo={riesgo_plagio}",
            )


def registrar_scores_patron4(resultado: dict) -> None:
    """Registra las métricas del Patrón 4 (Práctica Iterativa) en la traza activa."""
    if _lf is None:
        return

    m = MetricasEducativas
    historial = resultado.get("historial", [])
    total = resultado.get("total_intentos", len(historial))
    correctos = sum(1 for h in historial if h.get("is_correct"))

    _lf.score_current_trace(
        name=m.P4_DOMINIO_ALCANZADO,
        value=1.0 if resultado.get("dominio_alcanzado") else 0.0,
    )
    if total:
        _lf.score_current_trace(name=m.P4_INTENTOS, value=float(total))
        _lf.score_current_trace(
            name=m.P4_TASA_ACIERTOS,
            value=round(correctos / total, 2),
        )
    if resultado.get("racha_final") is not None:
        _lf.score_current_trace(name=m.P4_RACHA_FINAL, value=float(resultado["racha_final"]))


def registrar_scores_patron6(resultado: dict) -> None:
    """Registra las métricas del Patrón 6 (Refinamiento Progresivo) en la traza activa."""
    if _lf is None:
        return

    m = MetricasEducativas
    historial = resultado.get("historial", [])

    score_final = resultado.get("score_final", 0)
    _lf.score_current_trace(name=m.P6_SCORE_FINAL, value=float(score_final))
    _lf.score_current_trace(
        name=m.P6_COMPLETADO,
        value=1.0 if resultado.get("completado") else 0.0,
    )
    _lf.score_current_trace(name=m.P6_VERSIONES, value=float(len(historial)))

    if len(historial) >= 2:
        delta = historial[-1]["score"] - historial[0]["score"]
        _lf.score_current_trace(
            name=m.P6_DELTA_SCORE,
            value=round(delta, 1),
            comment=f"v1={historial[0]['score']} → v{len(historial)}={historial[-1]['score']}",
        )


def flush() -> None:
    """Envía todos los eventos pendientes a Langfuse. Llamar al final del proceso."""
    if _lf:
        _lf.flush()


# ---------------------------------------------------------------------------
# Demo y verificación de configuración
# ---------------------------------------------------------------------------

def verificar_conexion() -> bool:
    """Verifica que las credenciales y la conexión a Langfuse son válidas."""
    if _lf is None:
        print("[Observabilidad] Langfuse no inicializado.")
        return False
    try:
        result = _lf.auth_check()
        print(f"[Observabilidad] Conexion verificada.")
        return True
    except Exception as exc:
        print(f"[Observabilidad] Error de conexion: {exc}")
        return False


def demo_observabilidad():
    """
    Demuestra los 3 niveles de instrumentación sin llamar a la API real.
    Ideal para verificar la configuración antes de usar en producción.
    """
    print("=== Observabilidad con Langfuse ===")
    print()

    # Verificar si ya está inicializado
    if not esta_activo():
        pk = input("LANGFUSE_PUBLIC_KEY (Enter para omitir): ").strip()
        sk = input("LANGFUSE_SECRET_KEY (Enter para omitir): ").strip()
        host = input("Host (Enter para cloud.langfuse.com): ").strip() or "https://cloud.langfuse.com"

        if pk and sk:
            if not init_langfuse(pk, sk, host):
                print("No se pudo inicializar Langfuse.")
                return
        else:
            print("\nPara usar Langfuse necesitas credenciales de https://cloud.langfuse.com")
            print("O lanza tu propia instancia: docker compose up -f docker-compose.langfuse.yml")
            _mostrar_resumen_sin_langfuse()
            return

    ok = verificar_conexion()
    if not ok:
        print("Verifica las credenciales en .env")
        return

    print("\n--- Simulando sesion de evaluacion (Patron 2) ---")
    resultado_simulado = {
        "score_formato": 5, "score_contenido": 4, "score_gramatica": 3,
        "score_final": 4.1, "feedback_final": "Reporte de prueba."
    }

    with traza_sesion(
        "demo_evaluacion_ensayo",
        student_id="estudiante_demo",
        patron="p02",
        assignment_id="ensayo_ia_educacion",
    ):
        registrar_scores_patron2(resultado_simulado, riesgo_plagio="bajo")
        print("Scores registrados en Langfuse:")
        for k, v in resultado_simulado.items():
            if "score" in k:
                print(f"  {k}: {v}")

    flush()
    print("\nBusca la traza 'demo_evaluacion_ensayo' en tu dashboard de Langfuse.")
    url = os.getenv("LANGFUSE_HOST", "https://cloud.langfuse.com")
    print(f"Dashboard: {url}")


def _mostrar_resumen_sin_langfuse():
    print("\n=== ¿Qué monitorea Langfuse en esta plataforma? ===")
    print()
    print("NIVEL 1 — Automático (get_client_observado())")
    print("  Por cada messages.create(): modelo, tokens entrada/salida, latencia")
    print()
    print("NIVEL 2 — Trazas por sesión (traza_sesion())")
    print("  Todas las LLM calls de una sesión agrupadas bajo una traza padre")
    print()
    print("NIVEL 3 — Scores Educativos (registrar_scores_patronX())")
    print("  Patrón 2: score_formato, score_contenido, score_gramatica, score_final, riesgo_plagio")
    print("  Patrón 4: dominio_alcanzado, intentos_totales, tasa_aciertos")
    print("  Patrón 6: score_final, versiones_totales, delta_score, completado")
    print()
    print("DASHBOARD: filtros por student_id, pattern, assignment_id")
    print("  Alertas: riesgo_plagio > 0.5, score_final < 5, dominio nunca alcanzado")
    print()
    print("SELF-HOSTED: docker run -p 3000:3000 ghcr.io/langfuse/langfuse:latest")
