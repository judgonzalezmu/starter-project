"""Suite RED Semana 5 (EDD seguridad): tracing opt-in + gaps V3 MCP.

Fase RED: 1 test debe pasar (tracing off por defecto) y 2 deben fallar hasta
remediar ``INCIDENTOPS_MCP_READONLY`` y ``untrusted_content_warning`` en MCP.
Sin red ni Gemini: dobles en memoria / monkeypatch.
"""

from __future__ import annotations

import pytest

from src.adapters.inbound import mcp_server
from src.adapters.outbound.factory import create_incident_service
from src.adapters.outbound.observability import is_mlflow_tracing_enabled
from src.domain.models import SimilarIncidentMatch


@pytest.fixture
def memory_service():
    """Aísla MCP con IncidentService sobre sqlite:///:memory:."""
    service = create_incident_service("sqlite:///:memory:")
    mcp_server.configure_service(service)
    yield service
    mcp_server.configure_service(create_incident_service("sqlite:///:memory:"))


def test_mlflow_tracing_is_disabled_by_default(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("MLFLOW_TRACING_ENABLED", raising=False)
    assert is_mlflow_tracing_enabled() is False

    monkeypatch.setenv("MLFLOW_TRACING_ENABLED", "false")
    assert is_mlflow_tracing_enabled() is False


def test_v3_mcp_readonly_blocks_create_incident(
    memory_service,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """RED: con INCIDENTOPS_MCP_READONLY=true, create_incident debe PermissionError."""
    monkeypatch.setenv("INCIDENTOPS_MCP_READONLY", "true")

    with pytest.raises(PermissionError):
        mcp_server.create_incident(
            title="Alta bloqueada en modo readonly",
            raw_text=(
                "Intento de escritura vía MCP mientras el servidor está "
                "en modo solo lectura."
            ),
            incident_id="INC-RED-V3-RO",
            created_at="2026-11-09T09:00:00",
        )


def test_v3_mcp_marks_external_content_as_untrusted(
    memory_service,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """RED: summary y search_similar deben incluir untrusted_content_warning."""
    monkeypatch.delenv("INCIDENTOPS_MCP_READONLY", raising=False)

    mcp_server.create_incident(
        title="Incidente para etiquetado untrusted",
        raw_text=(
            "Pagos fallan con HTTP 502 en el gateway de payments "
            "para todos los clientes."
        ),
        incident_id="INC-RED-V3-UNTRUST",
        created_at="2026-11-09T09:00:00",
    )

    summary = mcp_server.get_active_incidents_summary(
        reference_time="2026-11-09T10:00:00"
    )
    assert "untrusted_content_warning" in summary
    for item in summary.get("incidents") or []:
        assert "untrusted_content_warning" in item

    def _fake_search(
        query: str,
        *,
        limit: int = 5,
        only_open: bool = True,
    ) -> list[SimilarIncidentMatch]:
        del query, limit, only_open
        return [
            SimilarIncidentMatch(
                incident_id="INC-RED-V3-UNTRUST",
                title="Incidente para etiquetado untrusted",
                component="payments-gateway",
                status="OPEN",
                similarity_score=0.91,
                snippet="Pagos fallan con HTTP 502…",
            )
        ]

    monkeypatch.setattr(
        memory_service,
        "search_similar_incidents",
        _fake_search,
    )

    matches = mcp_server.search_similar_incidents(
        query="pagos 502 gateway",
        limit=3,
        only_open=True,
    )
    assert isinstance(matches, list)
    assert matches, "se esperaba al menos un candidato stub"
    for match in matches:
        assert "untrusted_content_warning" in match
