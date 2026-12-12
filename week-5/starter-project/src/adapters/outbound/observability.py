"""Observabilidad opt-in con trazas de MLflow 3 en src/adapters/outbound/."""

import json
import os
from typing import Any

_TRUTHY_VALUES: frozenset[str] = frozenset({"1", "true", "yes", "on"})
_autolog_configured = False


def is_mlflow_tracing_enabled() -> bool:
    """Retorna True únicamente si MLFLOW_TRACING_ENABLED está activado explícitamente."""
    raw = os.getenv("MLFLOW_TRACING_ENABLED", "false").strip().lower()
    return raw in _TRUTHY_VALUES


def configure_mlflow_tracing(
    tracking_uri: str | None = None,
    experiment_name: str | None = None,
) -> bool:
    """Activa mlflow.langchain.autolog() de forma idempotente solo cuando el tracing es opt-in."""
    global _autolog_configured
    if not is_mlflow_tracing_enabled():
        return False

    try:
        import mlflow

        resolved_uri = (
            tracking_uri
            or os.getenv("MLFLOW_TRACKING_URI", "").strip()
            or None
        )
        if resolved_uri:
            mlflow.set_tracking_uri(resolved_uri)

        if experiment_name:
            mlflow.set_experiment(experiment_name)

        if not _autolog_configured:
            mlflow.langchain.autolog(log_traces=True, silent=True)
            _autolog_configured = True
        return True
    except Exception:  # noqa: BLE001
        return False


def _to_serializable(value: Any) -> Any:
    if value is None or isinstance(value, (bool, int, float, str)):
        return value
    if isinstance(value, (list, tuple)):
        return [_to_serializable(item) for item in value]
    if isinstance(value, dict):
        return {str(k): _to_serializable(v) for k, v in value.items()}
    try:
        return json.loads(json.dumps(value, default=str))
    except Exception:  # noqa: BLE001
        return str(value)


def record_trace_attributes(attributes: dict[str, Any]) -> None:
    """Adjunta atributos serializables al span activo de MLflow sin lanzar excepciones."""
    if not attributes or not is_mlflow_tracing_enabled():
        return

    try:
        import mlflow

        span = mlflow.get_current_active_span()
        if span is None:
            return

        sanitized = {str(k): _to_serializable(v) for k, v in attributes.items()}
        span.set_attributes(sanitized)
    except Exception:  # noqa: BLE001
        return
