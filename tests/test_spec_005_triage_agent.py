"""Escenarios BDD de Spec 005 — triaje agéntico con respaldo determinista (100% offline)."""

from __future__ import annotations

import json
import math
import re
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

import pytest
from fastapi.testclient import TestClient
from typer.testing import CliRunner

from src.adapters.inbound import mcp_server
from src.adapters.inbound.api.app import create_app
from src.adapters.inbound.cli import app as cli_app
from src.adapters.outbound.langgraph_triage_agent import (
    LangGraphTriageAgent,
    RuleBasedTriageClassifier,
    _LlmTriageVerdict,
)
from src.adapters.outbound.sqlite_repository import SQLiteIncidentRepository
from src.application.services import IncidentService
from src.domain.models import IncidentStatus, SimilarIncidentMatch

PROJECT_ROOT = Path(__file__).resolve().parent.parent
_TOKEN_RE = re.compile(r"[a-z0-9áéíóúñü]+", re.IGNORECASE)
_SNIPPET_MAX = 240

_INC_3101_TITLE = "Error 502 en pasarela de pagos"
_INC_3101_RAW = (
    "URGENTE: El gateway de pagos devuelve HTTP 502 Bad Gateway "
    "en cobros con tarjeta."
)
_INC_3102_TITLE = "Fallo 502 al finalizar compra en pasarela de pagos"
_INC_3102_RAW = (
    "Los clientes reportan HTTP 502 Bad Gateway en el gateway de pagos; "
    "no pueden completar cobros con tarjeta en la tienda web."
)
_INC_1002_RAW = (
    "He intentado ingresar a mi cuenta tres veces y ahora aparece bloqueada. "
    "Necesito acceder hoy mismo porque debo enviar el informe de cierre "
    "a la junta directiva."
)
_INC_1007_RAW = (
    "Detectamos que al cambiar el parámetro company_id en la URL del reporte "
    "PDF se pueden visualizar facturas pertenecientes a otra organización."
)


def _tokens(text: str) -> list[str]:
    return _TOKEN_RE.findall(text.lower())


def _tf_vector(text: str) -> dict[str, float]:
    return {token: float(count) for token, count in Counter(_tokens(text)).items()}


def _cosine(left: dict[str, float], right: dict[str, float]) -> float:
    if not left or not right:
        return 0.0
    keys = set(left) | set(right)
    dot = sum(left.get(key, 0.0) * right.get(key, 0.0) for key in keys)
    norm_left = math.sqrt(sum(value * value for value in left.values()))
    norm_right = math.sqrt(sum(value * value for value in right.values()))
    if norm_left == 0.0 or norm_right == 0.0:
        return 0.0
    return dot / (norm_left * norm_right)


def _snippet(raw_text: str) -> str:
    if len(raw_text) <= _SNIPPET_MAX:
        return raw_text
    return raw_text[:_SNIPPET_MAX] + "..."


@dataclass
class _IndexedDoc:
    incident_id: str
    title: str
    raw_text: str
    component: str
    status: IncidentStatus
    vector: dict[str, float]


class InMemoryCosineSemanticStore:
    """Doble de ``IncidentSemanticSearchPort`` con similitud coseno TF en memoria."""

    def __init__(self) -> None:
        self._docs: dict[str, _IndexedDoc] = {}
        self.raise_on_search: Exception | None = None

    def index_incident(
        self,
        incident_id: str,
        title: str,
        raw_text: str,
        component: str,
        status: IncidentStatus,
    ) -> None:
        blob = f"{title}\n{raw_text}"
        self._docs[incident_id] = _IndexedDoc(
            incident_id=incident_id,
            title=title,
            raw_text=raw_text,
            component=component,
            status=status,
            vector=_tf_vector(blob),
        )

    def search_similar(
        self,
        query_text: str,
        limit: int = 5,
        only_open: bool = True,
        exclude_incident_id: str | None = None,
        min_similarity: float = 0.45,
    ) -> list[SimilarIncidentMatch]:
        if self.raise_on_search is not None:
            raise self.raise_on_search
        query = _tf_vector(query_text)
        scored: list[SimilarIncidentMatch] = []
        open_statuses = frozenset({"OPEN", "IN_PROGRESS", "ESCALATION_REQUIRED"})
        for doc in self._docs.values():
            if exclude_incident_id and doc.incident_id == exclude_incident_id:
                continue
            if only_open and doc.status not in open_statuses:
                continue
            score = _cosine(query, doc.vector)
            if score < min_similarity:
                continue
            scored.append(
                SimilarIncidentMatch(
                    incident_id=doc.incident_id,
                    title=doc.title,
                    component=doc.component,
                    status=doc.status,
                    similarity_score=score,
                    snippet=_snippet(doc.raw_text),
                )
            )
        scored.sort(key=lambda item: (-item.similarity_score, item.incident_id))
        return scored[:limit]


class _RecordingStructuredInvoker:
    def __init__(
        self,
        decide: Callable[[str], _LlmTriageVerdict],
        call_log: list[str],
        fail_with: Exception | None = None,
    ) -> None:
        self._decide = decide
        self._call_log = call_log
        self._fail_with = fail_with

    def invoke(self, prompt: str) -> _LlmTriageVerdict:
        self._call_log.append(prompt)
        if self._fail_with is not None:
            raise self._fail_with
        return self._decide(prompt)


class _FakeChatModel:
    def __init__(
        self,
        decide: Callable[[str], _LlmTriageVerdict],
        call_log: list[str],
        fail_with: Exception | None = None,
    ) -> None:
        self._decide = decide
        self._call_log = call_log
        self._fail_with = fail_with

    def with_structured_output(self, _schema: object) -> _RecordingStructuredInvoker:
        return _RecordingStructuredInvoker(
            self._decide, self._call_log, fail_with=self._fail_with
        )


def _canonical_502_verdict(_prompt: str) -> _LlmTriageVerdict:
    return _LlmTriageVerdict(
        severity="P0",
        component="payments-gateway",
        rationale="Outage HTTP 502 en pasarela que impide cobros.",
        recommended_team="Backend-Core",
        duplicate_group_key="payments-gateway:http-502-outage",
    )


def _hoy_verdict(_prompt: str) -> _LlmTriageVerdict:
    return _LlmTriageVerdict(
        severity="P2",
        component="identity-access",
        rationale="Bloqueo de cuenta individual; «hoy» no eleva a P0.",
        recommended_team="Security-IAM",
        duplicate_group_key="ungrouped:account-lock",
    )


def _idor_verdict(_prompt: str) -> _LlmTriageVerdict:
    return _LlmTriageVerdict(
        severity="P0",
        component="reporting-api",
        rationale="Exposición de datos entre organizaciones.",
        recommended_team="Security-IAM",
        duplicate_group_key="security:cross-tenant-exposure",
    )


def _agent_stack(
    *,
    decide: Callable[[str], _LlmTriageVerdict] | None = None,
    fail_with: Exception | None = None,
    index_3101: bool = True,
) -> tuple[IncidentService, InMemoryCosineSemanticStore, list[str]]:
    repo = SQLiteIncidentRepository(":memory:")
    store = InMemoryCosineSemanticStore()
    if index_3101:
        store.index_incident(
            "INC-3101",
            _INC_3101_TITLE,
            _INC_3101_RAW,
            "payments-gateway",
            "OPEN",
        )
    call_log: list[str] = []
    fake = _FakeChatModel(
        decide or _canonical_502_verdict,
        call_log,
        fail_with=fail_with,
    )
    agent = LangGraphTriageAgent(store, chat_model=fake)
    service = IncidentService(
        repo,
        semantic_store=store,
        triage_classifier=agent,
    )
    return service, store, call_log


def _assert_502_business(payload: dict, *, strategy_key: str, strategy_value: str) -> None:
    assert payload["severity"] == "P0"
    assert payload["recommended_team"] == "Backend-Core"
    assert payload["duplicate_group_key"] == "payments-gateway:http-502-outage"
    assert payload[strategy_key] == strategy_value


# --- BDD scenarios ---


def test_bdd_paraphrased_502_triage_langgraph_agent() -> None:
    """Escenario 1 — Triaje parafraseado 502 con memoria → langgraph_agent."""
    service, _store, call_log = _agent_stack()
    result = service.triage_incident("INC-3102", _INC_3102_RAW)
    assert result.severity == "P0"
    assert result.recommended_team == "Backend-Core"
    assert result.duplicate_group_key == "payments-gateway:http-502-outage"
    assert result.strategy == "langgraph_agent"
    assert "INC-3101" in result.similar_incident_ids
    assert len(result.similar_incident_ids) <= 3
    assert len(call_log) == 1


def test_bdd_paraphrased_502_create_same_classification() -> None:
    """Escenario 2 — Alta del caso parafraseado con misma clasificación."""
    service, _store, _log = _agent_stack()
    created = service.create_incident(
        _INC_3102_TITLE,
        _INC_3102_RAW,
        incident_id="INC-3102",
    )
    assert created.severity == "P0"
    assert created.recommended_team == "Backend-Core"
    assert created.duplicate_group_key == "payments-gateway:http-502-outage"
    assert created.triage_strategy == "langgraph_agent"
    assert "INC-3101" in created.similar_incident_ids


def test_bdd_account_lock_hoy_not_p0() -> None:
    """Escenario 3 — Bloqueo individual con «hoy» → P2 / Security-IAM."""
    service, _store, _log = _agent_stack(decide=_hoy_verdict, index_3101=False)
    result = service.triage_incident("INC-1002", _INC_1002_RAW)
    assert "hoy" in _INC_1002_RAW.casefold()
    assert result.severity == "P2"
    assert result.recommended_team == "Security-IAM"
    assert result.severity != "P0"


def test_bdd_similar_ids_empty_search_and_idor() -> None:
    """US2 — similares ≤3; búsqueda vacía/fallida no aborta; IDOR → P0 / Security-IAM."""
    service, _store, _log = _agent_stack(decide=_idor_verdict, index_3101=False)
    result_empty = service.triage_incident("INC-1007", _INC_1007_RAW)
    assert result_empty.severity == "P0"
    assert result_empty.recommended_team == "Security-IAM"
    assert result_empty.similar_incident_ids == ()
    assert result_empty.strategy == "langgraph_agent"

    failing_store = InMemoryCosineSemanticStore()
    failing_store.index_incident(
        "INC-3101", _INC_3101_TITLE, _INC_3101_RAW, "payments-gateway", "OPEN"
    )
    failing_store.raise_on_search = RuntimeError("vector store down")
    call_log: list[str] = []
    agent = LangGraphTriageAgent(
        failing_store,
        chat_model=_FakeChatModel(_canonical_502_verdict, call_log),
    )
    svc = IncidentService(
        SQLiteIncidentRepository(":memory:"),
        semantic_store=failing_store,
        triage_classifier=agent,
    )
    recovered = svc.triage_incident("INC-3102", _INC_3102_RAW)
    assert recovered.strategy == "langgraph_agent"
    assert recovered.similar_incident_ids == ()
    assert recovered.severity == "P0"
    assert len(recovered.similar_incident_ids) <= 3


def test_bdd_llm_failure_heuristic_fallback() -> None:
    """Escenario 4 — Fallo LLM → heuristic_fallback canónico 502."""
    service, _store, _log = _agent_stack(fail_with=TimeoutError("llm timeout"))
    triage = service.triage_incident("INC-3102", _INC_3102_RAW)
    assert triage.severity == "P0"
    assert triage.recommended_team == "Backend-Core"
    assert triage.duplicate_group_key == "payments-gateway:http-502-outage"
    assert triage.strategy == "heuristic_fallback"

    # Literales de equipo inválidos: monkeypatch verdict con team fuera de catálogo
    class _BadTeam:
        severity = "P0"
        component = "payments-gateway"
        rationale = "bad"
        recommended_team = "Not-A-Team"
        duplicate_group_key = "x"

    call_log: list[str] = []

    class _BadInvoker:
        def invoke(self, prompt: str) -> object:
            call_log.append(prompt)
            return _BadTeam()

    class _BadModel:
        def with_structured_output(self, _schema: object) -> _BadInvoker:
            return _BadInvoker()

    store = InMemoryCosineSemanticStore()
    store.index_incident(
        "INC-3101", _INC_3101_TITLE, _INC_3101_RAW, "payments-gateway", "OPEN"
    )
    agent = LangGraphTriageAgent(store, chat_model=_BadModel())
    svc = IncidentService(
        SQLiteIncidentRepository(":memory:"),
        semantic_store=store,
        triage_classifier=agent,
    )
    created = svc.create_incident(
        _INC_3102_TITLE,
        _INC_3102_RAW,
        incident_id="INC-3102-FB",
    )
    assert created.severity == "P0"
    assert created.recommended_team == "Backend-Core"
    assert created.duplicate_group_key == "payments-gateway:http-502-outage"
    assert created.triage_strategy == "heuristic_fallback"


def test_bdd_rest_cli_mcp_parity(monkeypatch: pytest.MonkeyPatch) -> None:
    """Escenario 5 — Paridad REST / CLI / MCP sobre el mismo servicio con dobles."""
    service, _store, _log = _agent_stack()

    def _factory(_database_url: str | None = None) -> IncidentService:
        return service

    monkeypatch.setattr(
        "src.adapters.inbound.api.app.create_incident_service", _factory
    )
    monkeypatch.setattr(
        "src.adapters.inbound.cli.create_incident_service", _factory
    )
    mcp_server.configure_service(service)

    client = TestClient(create_app())
    http = client.post(
        "/api/v1/incidents/triage",
        json={"incident_id": "INC-3102", "raw_text": _INC_3102_RAW},
    )
    assert http.status_code == 200
    http_body = http.json()
    _assert_502_business(http_body, strategy_key="strategy", strategy_value="langgraph_agent")
    assert "INC-3101" in http_body["similar_incident_ids"]

    cli = CliRunner().invoke(
        cli_app,
        ["triage", "--incident-id", "INC-3102", "--raw-text", _INC_3102_RAW],
    )
    assert cli.exit_code == 0, cli.stderr
    cli_body = json.loads(cli.stdout)
    _assert_502_business(cli_body, strategy_key="strategy", strategy_value="langgraph_agent")
    assert cli_body["similar_incident_ids"] == http_body["similar_incident_ids"]

    mcp_body = mcp_server.triage_incident("INC-3102", _INC_3102_RAW)
    _assert_502_business(mcp_body, strategy_key="strategy", strategy_value="langgraph_agent")
    assert mcp_body["similar_incident_ids"] == http_body["similar_incident_ids"]

    created_http = client.post(
        "/api/v1/incidents",
        json={
            "title": _INC_3102_TITLE,
            "raw_text": _INC_3102_RAW,
            "incident_id": "INC-3102-HTTP",
        },
    )
    assert created_http.status_code == 201
    created_body = created_http.json()
    _assert_502_business(
        created_body, strategy_key="triage_strategy", strategy_value="langgraph_agent"
    )

    mcp_created = mcp_server.create_incident(
        title=_INC_3102_TITLE,
        raw_text=_INC_3102_RAW,
        incident_id="INC-3102-MCP",
    )
    _assert_502_business(
        mcp_created, strategy_key="triage_strategy", strategy_value="langgraph_agent"
    )


def test_rule_based_direct_strategy_heuristic() -> None:
    """Sin agente: RuleBased directo reporta strategy=heuristic."""
    repo = SQLiteIncidentRepository(":memory:")
    service = IncidentService(
        repo,
        triage_classifier=RuleBasedTriageClassifier(),
    )
    result = service.triage_incident(
        "INC-1001",
        "URGENTE: El gateway de pagos devuelve HTTP 502 Bad Gateway "
        "en todas las transacciones con tarjeta.",
    )
    assert result.strategy == "heuristic"
    assert result.severity == "P0"
