"""Prueba unitaria inicial del adaptador inbound MCP (repo en memoria)."""

from __future__ import annotations

import pytest

from src.adapters.inbound import mcp_server
from src.adapters.outbound.factory import create_incident_service
from src.application.services import IncidentNotFoundError, ValidationError


@pytest.fixture
def memory_service():
    """Aísla el módulo MCP con un IncidentService sobre sqlite:///:memory:."""
    service = create_incident_service("sqlite:///:memory:")
    mcp_server.configure_service(service)
    yield service
    mcp_server.configure_service(create_incident_service("sqlite:///:memory:"))


def test_check_health_ok(memory_service) -> None:
    payload = mcp_server.check_health()
    assert payload == {"status": "ok", "database": "connected"}


def test_triage_incident_returns_cli_shape(memory_service) -> None:
    payload = mcp_server.triage_incident(
        "INC-MCP-1",
        "Pagos fallan con HTTP 502 en el gateway de payments para todos los clientes.",
    )
    assert payload["incident_id"] == "INC-MCP-1"
    assert payload["severity"] in {"P0", "P1", "P2", "P3"}
    assert "recommended_team" in payload
    assert "duplicate_group_key" in payload


def test_create_summary_and_sla_roundtrip(memory_service) -> None:
    created = mcp_server.create_incident(
        title="Outage pagos 502",
        raw_text=(
            "Pagos fallan con HTTP 502 en el gateway de payments "
            "para todos los clientes."
        ),
        incident_id="INC-MCP-CREATE",
        created_at="2026-11-09T09:00:00",
    )
    assert created["incident_id"] == "INC-MCP-CREATE"
    assert created["status"] == "OPEN"
    assert "severity" in created
    assert isinstance(created["duplicate_of"], list)

    summary = mcp_server.get_active_incidents_summary(
        reference_time="2026-11-09T10:00:00"
    )
    assert summary["total_active"] >= 1
    ids = {item["incident_id"] for item in summary["incidents"]}
    assert "INC-MCP-CREATE" in ids

    sla = mcp_server.evaluate_incident_sla(
        "INC-MCP-CREATE",
        reference_time="2026-11-09T10:00:00",
    )
    assert sla["incident_id"] == "INC-MCP-CREATE"
    assert "elapsed_minutes" in sla
    assert "is_breached" in sla


def test_evaluate_sla_not_found(memory_service) -> None:
    with pytest.raises(IncidentNotFoundError):
        mcp_server.evaluate_incident_sla("INC-DOES-NOT-EXIST")


def test_triage_rejects_empty_inputs(memory_service) -> None:
    with pytest.raises(ValidationError):
        mcp_server.triage_incident("  ", "texto")
