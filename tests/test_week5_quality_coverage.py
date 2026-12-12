"""Casos borde TDD (ADR-002 / Spec 001) sobre dominio y IncidentService.

Cubre horario hábil vs 24/7, rutas de triaje, validaciones de aplicación,
creación con duplicados y search_similar_incidents — sin mockear la SUT.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

import pytest

from src.application.services import (
    IncidentAlreadyExistsError,
    IncidentNotFoundError,
    IncidentService,
    RepositoryNotConfiguredError,
    ValidationError,
    parse_optional_naive_datetime,
    parse_reference_time,
)
from src.domain.models import (
    Incident,
    IncidentStatus,
    SimilarIncidentMatch,
    SLAEvaluation,
)
from src.domain.sla_calculator import (
    evaluate_sla_status,
    get_sla_rule_for_severity,
)
from src.domain.triage_rules import classify_incident_report

PAYMENTS_502 = (
    "URGENTE: El gateway de pagos devuelve HTTP 502 Bad Gateway en todas las "
    "transacciones con tarjeta de crédito. Ningún comercio puede cobrar."
)
DUP_KEY = "payments-gateway:http-502-outage"


# ---------------------------------------------------------------------------
# Doubles de puertos outbound (no reemplazan dominio ni IncidentService)
# ---------------------------------------------------------------------------


@dataclass
class FakeRepository:
    """IncidentRepositoryPort en memoria para casos de aplicación."""

    incidents: dict[str, Incident] = field(default_factory=dict)
    healthy: bool = True

    def save_incident(self, incident: Incident) -> None:
        self.incidents[incident.incident_id] = incident

    def get_incident(self, incident_id: str) -> Incident | None:
        return self.incidents.get(incident_id)

    def find_open_duplicates(self, duplicate_group_key: str) -> list[Incident]:
        open_statuses = frozenset({"OPEN", "IN_PROGRESS", "ESCALATION_REQUIRED"})
        return [
            item
            for item in self.incidents.values()
            if item.duplicate_group_key == duplicate_group_key
            and item.status in open_statuses
        ]

    def list_active_incidents(
        self, component_filter: str | None = None
    ) -> list[Incident]:
        active = frozenset({"OPEN", "IN_PROGRESS"})
        items = [i for i in self.incidents.values() if i.status in active]
        if component_filter is None:
            return items
        return [i for i in items if i.component == component_filter]

    def check_health(self) -> bool:
        return self.healthy


@dataclass
class FakeSemanticStore:
    """IncidentSemanticSearchPort mínimo; fallos de index opcionales."""

    indexed: list[str] = field(default_factory=list)
    matches: list[SimilarIncidentMatch] = field(default_factory=list)
    raise_on_index: Exception | None = None

    def index_incident(
        self,
        incident_id: str,
        title: str,
        raw_text: str,
        component: str,
        status: IncidentStatus,
    ) -> None:
        if self.raise_on_index is not None:
            raise self.raise_on_index
        self.indexed.append(incident_id)

    def search_similar(
        self,
        query_text: str,
        limit: int = 5,
        only_open: bool = True,
        exclude_incident_id: str | None = None,
        min_similarity: float = 0.45,
    ) -> list[SimilarIncidentMatch]:
        del query_text, only_open, exclude_incident_id, min_similarity
        return self.matches[:limit]


def _incident(
    incident_id: str,
    severity: str,
    created_at: datetime,
    *,
    status: str = "OPEN",
    resolved_at: datetime | None = None,
    component: str = "reporting-api",
) -> Incident:
    return Incident(
        incident_id=incident_id,
        title=f"Caso {incident_id}",
        component=component,
        severity=severity,  # type: ignore[arg-type]
        status=status,  # type: ignore[arg-type]
        created_at=created_at,
        resolved_at=resolved_at,
    )


# ===========================================================================
# SLA — ADR-002: horario hábil (P2/P3) vs 24/7 (P0/P1)
# ===========================================================================


def test_sla_p2_weekend_gap_counts_only_business_minutes() -> None:
    """Vie 17:00 → Lun 09:00 en P2 = 120 min hábiles (no calendario)."""
    evaluation = evaluate_sla_status(
        _incident("SLA-P2", "P2", datetime(2026, 11, 6, 17, 0, 0)),
        datetime(2026, 11, 9, 9, 0, 0),
    )
    assert evaluation.elapsed_minutes == 120
    assert evaluation.is_breached is False
    assert evaluation.allowed_minutes == 480


def test_sla_p0_same_window_counts_calendar_24x7() -> None:
    """Misma ventana en P0 acumula 3840 min calendario (invertir 24/7 fallaría)."""
    evaluation = evaluate_sla_status(
        _incident("SLA-P0", "P0", datetime(2026, 11, 6, 17, 0, 0)),
        datetime(2026, 11, 9, 9, 0, 0),
    )
    assert evaluation.elapsed_minutes == 3840
    assert evaluation.is_breached is True
    assert evaluation.requires_escalation is False


def test_sla_p2_outside_hours_friday_evening_to_monday_morning() -> None:
    evaluation = evaluate_sla_status(
        _incident("SLA-EDGE-01", "P2", datetime(2026, 11, 6, 18, 30, 0)),
        datetime(2026, 11, 9, 8, 30, 0),
    )
    assert evaluation.elapsed_minutes == 30


def test_sla_p2_saturday_to_monday_only_business_start() -> None:
    evaluation = evaluate_sla_status(
        _incident("SLA-EDGE-02", "P2", datetime(2026, 11, 7, 10, 0, 0)),
        datetime(2026, 11, 9, 9, 0, 0),
    )
    assert evaluation.elapsed_minutes == 60


def test_sla_p3_weekend_only_is_zero_business_minutes() -> None:
    evaluation = evaluate_sla_status(
        _incident("SLA-EDGE-03", "P3", datetime(2026, 11, 7, 10, 0, 0)),
        datetime(2026, 11, 8, 18, 0, 0),
    )
    assert evaluation.elapsed_minutes == 0


def test_sla_p2_full_business_day_is_600_minutes() -> None:
    evaluation = evaluate_sla_status(
        _incident("SLA-EDGE-06", "P2", datetime(2026, 11, 9, 8, 0, 0)),
        datetime(2026, 11, 9, 18, 0, 0),
    )
    assert evaluation.elapsed_minutes == 600


def test_sla_equal_timestamps_yield_zero_elapsed() -> None:
    moment = datetime(2026, 11, 9, 10, 0, 0)
    evaluation = evaluate_sla_status(_incident("SLA-EQ", "P2", moment), moment)
    assert evaluation.elapsed_minutes == 0
    assert evaluation.is_breached is False


def test_sla_resolved_at_has_priority_over_reference_time() -> None:
    incident = _incident(
        "SLA-RES",
        "P1",
        datetime(2026, 11, 9, 8, 0, 0),
        status="RESOLVED",
        resolved_at=datetime(2026, 11, 9, 9, 0, 0),
    )
    evaluation = evaluate_sla_status(incident, datetime(2026, 11, 9, 18, 0, 0))
    assert evaluation.elapsed_minutes == 60
    assert evaluation.requires_escalation is False


def test_sla_escalation_at_75_percent_when_open_and_not_breached() -> None:
    """P0 budget 60 → umbral 45; 50 min OPEN exige escalamiento."""
    evaluation = evaluate_sla_status(
        _incident("SLA-ESC", "P0", datetime(2026, 11, 9, 10, 0, 0)),
        datetime(2026, 11, 9, 10, 50, 0),
    )
    assert evaluation.elapsed_minutes == 50
    assert evaluation.is_breached is False
    assert evaluation.requires_escalation is True


def test_sla_no_escalation_when_resolved_even_past_threshold() -> None:
    evaluation = evaluate_sla_status(
        _incident(
            "SLA-ESC-RES",
            "P0",
            datetime(2026, 11, 9, 10, 0, 0),
            status="RESOLVED",
            resolved_at=datetime(2026, 11, 9, 10, 50, 0),
        ),
        datetime(2026, 11, 9, 12, 0, 0),
    )
    assert evaluation.requires_escalation is False


def test_sla_strips_timezone_to_naive_wall_clock() -> None:
    created = datetime(2026, 11, 9, 10, 0, 0, tzinfo=timezone.utc)
    reference = datetime(2026, 11, 9, 11, 0, 0, tzinfo=ZoneInfo("America/Bogota"))
    evaluation = evaluate_sla_status(
        _incident("SLA-TZ", "P0", created),
        reference,
    )
    assert evaluation.elapsed_minutes == 60


def test_sla_rejects_reference_before_creation() -> None:
    with pytest.raises(ValueError, match="anterior"):
        evaluate_sla_status(
            _incident("SLA-ERR", "P2", datetime(2026, 11, 9, 10, 0, 0)),
            datetime(2026, 11, 9, 9, 0, 0),
        )


def test_sla_rejects_invalid_severity() -> None:
    with pytest.raises(ValueError, match="Severidad no válida"):
        get_sla_rule_for_severity("P9")  # type: ignore[arg-type]


def test_sla_p1_operates_24x7_rule() -> None:
    rule = get_sla_rule_for_severity("P1")
    assert rule.operates_24x7 is True
    assert rule.max_resolution_minutes == 240


# ===========================================================================
# Triaje — Spec 001: todas las rutas de classify_incident_report
# ===========================================================================


def test_triage_idor_cross_tenant_is_p0_security() -> None:
    result = classify_incident_report(
        "T-IDOR",
        "Detectamos IDOR: al cambiar company_id se pueden visualizar facturas "
        "pertenecientes a otra organización.",
    )
    assert result.severity == "P0"
    assert result.recommended_team == "Security-IAM"
    assert result.component == "reporting-api"


def test_triage_payments_502_is_p0_backend_with_canonical_dup_key() -> None:
    result = classify_incident_report("T-502", PAYMENTS_502)
    assert result.severity == "P0"
    assert result.recommended_team == "Backend-Core"
    assert result.duplicate_group_key == DUP_KEY


def test_triage_database_global_outage_is_p0_dba() -> None:
    result = classify_incident_report(
        "T-DB-P0",
        "PostgreSQL caído: indisponibilidad general, ningún comercio puede operar. "
        "Base de datos sin servicio.",
    )
    assert result.severity == "P0"
    assert result.recommended_team == "Data-DBA"
    assert result.component == "database-cluster"


def test_triage_database_connection_pressure_is_p1() -> None:
    result = classify_incident_report(
        "T-DB-P1",
        "El nodo primario de PostgreSQL muestra un uso de conexiones del 94% "
        "y timeouts intermitentes en el pool de conexiones.",
    )
    assert result.severity == "P1"
    assert result.recommended_team == "Data-DBA"


def test_triage_database_performance_without_pressure_is_p2() -> None:
    result = classify_incident_report(
        "T-DB-P2",
        "La base de datos postgres responde lento con latencia elevada en consultas.",
    )
    assert result.severity == "P2"
    assert result.recommended_team == "Data-DBA"


def test_triage_database_limited_scope_is_p3() -> None:
    result = classify_incident_report(
        "T-DB-P3",
        "Consulta puntual a la base de datos postgres de un solo cliente.",
    )
    assert result.severity == "P3"
    assert result.recommended_team == "Data-DBA"


def test_triage_tls_global_outage_is_p0_platform() -> None:
    result = classify_incident_report(
        "T-TLS-P0",
        "Fallo TLS/SSL: certificado inválido causa caida total e indisponibilidad "
        "general para todos los usuarios.",
    )
    assert result.severity == "P0"
    assert result.recommended_team == "Platform-SRE"
    assert result.component == "infra-certificates"


def test_triage_tls_staging_preventive_is_p3() -> None:
    result = classify_incident_report(
        "T-TLS-P3",
        "El certificado TLS del entorno de staging vencerá en 14 días. "
        "Requiere rotación preventiva.",
    )
    assert result.severity == "P3"
    assert result.recommended_team == "Platform-SRE"


def test_triage_tls_limited_without_preventive_is_p3() -> None:
    result = classify_incident_report(
        "T-TLS-LIM",
        "Revisión de certificado SSL en un nodo secundario sin impacto.",
    )
    assert result.severity == "P3"
    assert result.recommended_team == "Platform-SRE"


def test_triage_auth_global_outage_is_p0() -> None:
    result = classify_incident_report(
        "T-AUTH-P0",
        "Login caído: autenticación indisponible, todos los usuarios no pueden ingresar.",
    )
    assert result.severity == "P0"
    assert result.recommended_team == "Security-IAM"


def test_triage_auth_individual_block_is_p2_hoy_does_not_elevate() -> None:
    result = classify_incident_report(
        "T-AUTH-P2",
        "He intentado ingresar a mi cuenta tres veces y ahora aparece bloqueada. "
        "Necesito acceder hoy mismo.",
    )
    assert result.severity == "P2"
    assert result.recommended_team == "Security-IAM"


def test_triage_cosmetic_ui_is_p3() -> None:
    result = classify_incident_report(
        "T-UI",
        "Cambiar el color del botón de exportar CSV a verde oscuro.",
    )
    assert result.severity == "P3"
    assert result.component == "frontend-ui"
    assert result.recommended_team == "Backend-Core"


def test_triage_reporting_global_outage_is_p0() -> None:
    result = classify_incident_report(
        "T-REP-P0",
        "El dashboard de reportes está caído: indisponibilidad general, "
        "todos los clientes sin servicio de informes.",
    )
    assert result.severity == "P0"
    assert result.component == "reporting-api"


def test_triage_reporting_large_dataset_performance_is_p2_with_dup_key() -> None:
    result = classify_incident_report(
        "T-REP-LARGE",
        "El dashboard de reportes históricos tarda cerca de 4.5 segundos cuando "
        "un cliente tiene más de 10,000 órdenes registradas.",
    )
    assert result.severity == "P2"
    assert result.duplicate_group_key == "LARGE-DATASET-REPORT-PERFORMANCE"
    assert result.recommended_team == "Backend-Core"


def test_triage_reporting_performance_without_large_dataset_is_p2() -> None:
    result = classify_incident_report(
        "T-REP-PERF",
        "La exportación a Excel del informe mensual se queda pensando y es lenta.",
    )
    assert result.severity == "P2"
    assert result.component == "reporting-api"
    assert result.duplicate_group_key == "UNIQUE-T-REP-PERF"


def test_triage_reporting_limited_scope_is_p3() -> None:
    result = classify_incident_report(
        "T-REP-P3",
        "El listado del dashboard de un solo usuario no muestra una columna.",
    )
    assert result.severity == "P3"
    assert result.component == "reporting-api"


def test_triage_payments_global_outage_without_502_is_p0_platform() -> None:
    result = classify_incident_report(
        "T-PAY-P0",
        "La pasarela de pagos está caída: indisponibilidad general, "
        "ningún comercio puede completar el checkout.",
    )
    assert result.severity == "P0"
    assert result.recommended_team == "Platform-SRE"
    assert result.component == "payments-gateway"


def test_triage_payments_outage_partial_is_p1() -> None:
    result = classify_incident_report(
        "T-PAY-P1",
        "El checkout de pagos no funciona para algunos comercios.",
    )
    assert result.severity == "P1"
    assert result.recommended_team == "Platform-SRE"
    assert result.duplicate_group_key != DUP_KEY


def test_triage_payments_performance_is_p2() -> None:
    result = classify_incident_report(
        "T-PAY-P2",
        "El cobro con tarjeta en la pasarela de pagos está lento y con latencia.",
    )
    assert result.severity == "P2"
    assert result.recommended_team == "Platform-SRE"


def test_triage_payments_limited_is_p3() -> None:
    result = classify_incident_report(
        "T-PAY-P3",
        "Consulta sobre un pago puntual de un comercio en la pasarela.",
    )
    assert result.severity == "P3"
    assert result.recommended_team == "Platform-SRE"


def test_triage_fallback_unknown_is_p3_frontend() -> None:
    result = classify_incident_report(
        "T-FALLBACK",
        "Nota interna sin palabras de dominio operativo.",
    )
    assert result.severity == "P3"
    assert result.component == "frontend-ui"
    assert result.duplicate_group_key == "UNIQUE-T-FALLBACK"


def test_triage_connection_pressure_via_too_many_connections_without_db_keyword() -> None:
    result = classify_incident_report(
        "T-POOL",
        "Alert: too many connections — pool agotado en facturación.",
    )
    assert result.severity == "P1"
    assert result.recommended_team == "Data-DBA"


# ===========================================================================
# Application — ValidationError / IncidentNotFoundError /
# RepositoryNotConfiguredError / duplicados / search_similar
# ===========================================================================


def test_parse_optional_naive_datetime_rejects_blank_and_tz_aware() -> None:
    with pytest.raises(ValidationError, match="ISO-8601"):
        parse_optional_naive_datetime("   ", field_name="created_at")
    with pytest.raises(ValidationError, match="ISO-8601"):
        parse_optional_naive_datetime("not-a-date", field_name="created_at")
    with pytest.raises(ValidationError, match="ISO-8601"):
        parse_optional_naive_datetime(
            "2026-11-09T10:00:00+00:00", field_name="reference_time"
        )
    assert parse_optional_naive_datetime(None) is None
    assert parse_reference_time("2026-11-09T10:00:00") == datetime(2026, 11, 9, 10, 0, 0)


def test_triage_incident_rejects_empty_inputs() -> None:
    service = IncidentService(FakeRepository())
    with pytest.raises(ValidationError, match="obligatorios"):
        service.triage_incident("  ", PAYMENTS_502)
    with pytest.raises(ValidationError, match="obligatorios"):
        service.triage_incident("INC-1", "   ")


def test_create_incident_rejects_empty_title_or_text() -> None:
    service = IncidentService(FakeRepository())
    with pytest.raises(ValidationError, match="title y raw_text"):
        service.create_incident("  ", PAYMENTS_502)
    with pytest.raises(ValidationError, match="title y raw_text"):
        service.create_incident("Título", "  ")


def test_create_incident_rejects_invalid_status() -> None:
    service = IncidentService(FakeRepository())
    with pytest.raises(ValidationError, match="status debe ser"):
        service.create_incident("Pagos", PAYMENTS_502, status="CLOSED")


def test_create_incident_rejects_resolved_at_before_created_at() -> None:
    service = IncidentService(FakeRepository())
    with pytest.raises(ValidationError, match="resolved_at"):
        service.create_incident(
            "Pagos",
            PAYMENTS_502,
            status="RESOLVED",
            created_at=datetime(2026, 11, 9, 12, 0, 0),
            resolved_at=datetime(2026, 11, 9, 11, 0, 0),
        )


def test_create_incident_detects_open_duplicates_and_excludes_resolved() -> None:
    repo = FakeRepository()
    created = datetime(2026, 11, 6, 10, 0, 0)
    repo.save_incident(
        Incident(
            incident_id="INC-OPEN1",
            title="Pagos caídos",
            component="payments-gateway",
            severity="P0",
            status="OPEN",
            created_at=created,
            raw_text=PAYMENTS_502,
            recommended_team="Backend-Core",
            duplicate_group_key=DUP_KEY,
        )
    )
    repo.save_incident(
        Incident(
            incident_id="INC-DONE",
            title="Pagos resueltos",
            component="payments-gateway",
            severity="P0",
            status="RESOLVED",
            created_at=created,
            resolved_at=datetime(2026, 11, 6, 11, 0, 0),
            raw_text=PAYMENTS_502,
            recommended_team="Backend-Core",
            duplicate_group_key=DUP_KEY,
        )
    )
    service = IncidentService(repo)

    result = service.create_incident(
        "Otro outage 502",
        PAYMENTS_502,
        incident_id="INC-NEW",
        created_at=datetime(2026, 11, 6, 12, 0, 0),
    )

    assert result.is_duplicate is True
    assert result.duplicate_of == ("INC-OPEN1",)
    assert "INC-DONE" not in result.duplicate_of
    assert result.severity == "P0"
    assert result.duplicate_group_key == DUP_KEY
    assert repo.get_incident("INC-NEW") is not None


def test_create_incident_without_prior_duplicates_is_not_flagged() -> None:
    service = IncidentService(FakeRepository())
    result = service.create_incident(
        "Caída de pagos",
        PAYMENTS_502,
        incident_id="INC-FIRST",
    )
    assert result.is_duplicate is False
    assert result.duplicate_of == ()
    assert result.incident_id == "INC-FIRST"


def test_create_incident_rejects_duplicate_incident_id() -> None:
    repo = FakeRepository()
    service = IncidentService(repo)
    service.create_incident("Uno", PAYMENTS_502, incident_id="INC-DUP")
    with pytest.raises(IncidentAlreadyExistsError, match="INC-DUP"):
        service.create_incident("Dos", PAYMENTS_502, incident_id="INC-DUP")


def test_create_incident_indexes_semantic_store_and_survives_index_failure(
    capsys: pytest.CaptureFixture[str],
) -> None:
    repo = FakeRepository()
    store = FakeSemanticStore(raise_on_index=RuntimeError("index down"))
    service = IncidentService(repo, semantic_store=store)

    result = service.create_incident("Pagos", PAYMENTS_502, incident_id="INC-IDX")

    assert result.incident_id == "INC-IDX"
    assert repo.get_incident("INC-IDX") is not None
    err = capsys.readouterr().err
    assert "INC-IDX" in err
    assert "index down" in err


def test_evaluate_incident_sla_raises_not_found() -> None:
    service = IncidentService(FakeRepository())
    with pytest.raises(IncidentNotFoundError, match="INC-MISSING"):
        service.evaluate_incident_sla("INC-MISSING")


def test_evaluate_incident_sla_rejects_reference_before_created() -> None:
    repo = FakeRepository()
    repo.save_incident(
        _incident("INC-SLA", "P2", datetime(2026, 11, 9, 10, 0, 0))
    )
    service = IncidentService(repo)
    with pytest.raises(ValidationError, match="reference_time"):
        service.evaluate_incident_sla(
            "INC-SLA",
            reference_time=datetime(2026, 11, 9, 9, 0, 0),
        )


def test_evaluate_incident_sla_happy_path_uses_domain_calculator() -> None:
    repo = FakeRepository()
    repo.save_incident(
        _incident("INC-SLA-OK", "P2", datetime(2026, 11, 6, 17, 0, 0))
    )
    service = IncidentService(repo)
    evaluation = service.evaluate_incident_sla(
        "INC-SLA-OK",
        reference_time=datetime(2026, 11, 9, 9, 0, 0),
    )
    assert isinstance(evaluation, SLAEvaluation)
    assert evaluation.elapsed_minutes == 120
    assert evaluation.severity == "P2"


def test_search_similar_rejects_empty_query_and_non_positive_limit() -> None:
    service = IncidentService(FakeRepository(), semantic_store=FakeSemanticStore())
    with pytest.raises(ValidationError, match="query"):
        service.search_similar_incidents("   ")
    with pytest.raises(ValidationError, match="limit"):
        service.search_similar_incidents("pagos 502", limit=0)


def test_search_similar_raises_repository_not_configured_without_store() -> None:
    service = IncidentService(FakeRepository())
    with pytest.raises(RepositoryNotConfiguredError, match="almacén vectorial"):
        service.search_similar_incidents("pagos 502")
    with pytest.raises(ValidationError):
        service.search_similar_incidents("pagos 502")


def test_search_similar_returns_matches_from_store() -> None:
    match = SimilarIncidentMatch(
        incident_id="INC-SIM",
        title="Pagos 502",
        component="payments-gateway",
        status="OPEN",
        similarity_score=0.91,
        snippet="HTTP 502",
    )
    store = FakeSemanticStore(matches=[match])
    service = IncidentService(FakeRepository(), semantic_store=store)

    results = service.search_similar_incidents("gateway 502", limit=3)

    assert len(results) == 1
    assert results[0].incident_id == "INC-SIM"
    assert results[0].similarity_score == 0.91


def test_get_active_incidents_summary_blank_filter_lists_all() -> None:
    repo = FakeRepository()
    repo.save_incident(
        _incident(
            "INC-A",
            "P1",
            datetime(2026, 11, 9, 8, 0, 0),
            component="payments-gateway",
        )
    )
    repo.save_incident(
        _incident(
            "INC-B",
            "P2",
            datetime(2026, 11, 9, 8, 0, 0),
            component="reporting-api",
        )
    )
    service = IncidentService(repo)

    summary = service.get_active_incidents_summary(
        component_filter="   ",
        reference_time=datetime(2026, 11, 9, 9, 0, 0),
    )

    assert summary.total_active == 2
    assert {view.incident_id for view in summary.incidents} == {"INC-A", "INC-B"}


def test_check_operational_health_reflects_repository() -> None:
    ok = IncidentService(FakeRepository(healthy=True)).check_operational_health()
    bad = IncidentService(FakeRepository(healthy=False)).check_operational_health()
    assert ok.status == "ok"
    assert ok.database == "connected"
    assert bad.status == "error"
    assert bad.database == "unavailable"
