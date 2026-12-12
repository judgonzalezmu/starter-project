"""Trazabilidad MLflow opt-in para adaptadores outbound (LangChain/LangGraph)."""

from __future__ import annotations

import os
from typing import Any, Mapping

_DEFAULT_TRACKING_URI = "http://localhost:5000"
_TRUTHY = frozenset({"1", "true", "yes"})
_SERIALIZABLE = (str, int, float, bool, type(None))

_AUTOLOG_CONFIGURED = False


def is_mlflow_tracing_enabled() -> bool:
    """True solo si ``MLFLOW_TRACING_ENABLED`` es un valor truthy explícito."""
    raw = (os.environ.get("MLFLOW_TRACING_ENABLED") or "").strip().lower()
    return raw in _TRUTHY


def configure_mlflow_tracing(
    tracking_uri: str | None = None,
    experiment_name: str | None = None,
) -> None:
    """Activa autolog de LangChain/MLflow una sola vez; no-op si tracing está apagado."""
    global _AUTOLOG_CONFIGURED
    if not is_mlflow_tracing_enabled():
        return

    import mlflow

    resolved_uri = (
        tracking_uri
        or (os.environ.get("MLFLOW_TRACKING_URI") or "").strip()
        or _DEFAULT_TRACKING_URI
    )
    mlflow.set_tracking_uri(resolved_uri)
    if experiment_name is not None:
        mlflow.set_experiment(experiment_name)

    if _AUTOLOG_CONFIGURED:
        return
    mlflow.langchain.autolog(log_traces=True, silent=True)
    _AUTOLOG_CONFIGURED = True


def record_trace_attributes(attributes: Mapping[str, Any]) -> None:
    """Adjunta atributos serializables al span activo; nunca lanza."""
    if not is_mlflow_tracing_enabled():
        return
    try:
        import mlflow

        span = mlflow.get_current_active_span()
        if span is None:
            return
        payload: dict[str, Any] = {}
        for key, value in attributes.items():
            if isinstance(value, _SERIALIZABLE):
                payload[str(key)] = value
            else:
                payload[str(key)] = str(value)
        if payload:
            span.set_attributes(payload)
    except Exception:
        return
