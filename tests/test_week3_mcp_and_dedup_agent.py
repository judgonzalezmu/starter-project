"""Pruebas 100% offline: fronteras hexagonales, LangGraph dedup y herramientas MCP."""

from __future__ import annotations

import math
import re
import subprocess
import sys
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

import pytest

from src.adapters.inbound import mcp_server
from src.adapters.outbound.langgraph_duplicate_detector import (
    LangGraphDuplicateDetector,
    _LlmDuplicateVerdict,
)
from src.adapters.outbound.sqlite_repository import SQLiteIncidentRepository
from src.application.services import IncidentService
from src.domain.models import IncidentStatus, SimilarIncidentMatch

PROJECT_ROOT = Path(__file__).resolve().parent.parent
_TOKEN_RE = re.compile(r"[a-z0-9áéíóúñü]+", re.IGNORECASE)
_OPEN_STATUSES = frozenset({"OPEN", "IN_PROGRESS", "ESCALATION_REQUIRED"})
_SNIPPET_MAX = 240

# INC-3101 / INC-3102: paráfrasis del mismo outage 502 con solapamiento léxico
# suficiente para que el doble coseno en memoria supere el umbral 0.50.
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

# Dos fallas distintas de Redis con alta similitud léxica (falso positivo).
_REDIS_A_TITLE = "Timeout de Redis en cache de sesiones"
_REDIS_A_RAW = (
    "El cluster Redis de sesiones responde lento y con timeout "
    "al leer claves de usuario en producción."
)
_REDIS_B_TITLE = "Out of memory de Redis en cache de sesiones"
_REDIS_B_RAW = (
    "El cluster Redis de sesiones se quedó sin memoria (OOM) "
    "al escribir claves de usuario en producción."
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
        document = f"{title}\n{raw_text}".strip()
        self._docs[incident_id] = _IndexedDoc(
            incident_id=incident_id,
            title=title,
            raw_text=raw_text,
            component=component,
            status=status,
            vector=_tf_vector(document),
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

        query_vector = _tf_vector(query_text)
        scored: list[SimilarIncidentMatch] = []
        for doc in self._docs.values():
            if exclude_incident_id is not None and doc.incident_id == exclude_incident_id:
                continue
            if only_open and doc.status not in _OPEN_STATUSES:
                continue
            score = _cosine(query_vector, doc.vector)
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
        scored.sort(key=lambda match: match.similarity_score, reverse=True)
        return scored[:limit]


class _RecordingStructuredInvoker:
    """Invoker estructurado determinista; registra cada llamada al LLM."""

    def __init__(
        self,
        decide: Callable[[str], _LlmDuplicateVerdict],
        call_log: list[str],
    ) -> None:
        self._decide = decide
        self._call_log = call_log

    def invoke(self, prompt: object) -> _LlmDuplicateVerdict:
        # Acepta str legacy o lista SystemMessage/HumanMessage (GREEN V2).
        if isinstance(prompt, str):
            logged = prompt
        elif isinstance(prompt, (list, tuple)):
            parts: list[str] = []
            for item in prompt:
                content = getattr(item, "content", item)
                parts.append(content if isinstance(content, str) else str(content))
            logged = "\n".join(parts)
        else:
            logged = str(prompt)
        self._call_log.append(logged)
        return self._decide(logged)


@dataclass
class _FakeLlmControl:
    """Estado mutable del LLM falso (evita que un callable en la clase se bindee)."""

    decide: Callable[[str], _LlmDuplicateVerdict] | None = None
    fail_with: Exception | None = None
    call_log: list[str] | None = None
    instances: list[object] | None = None

    def __post_init__(self) -> None:
        if self.call_log is None:
            self.call_log = []
        if self.instances is None:
            self.instances = []


_FAKE_LLM = _FakeLlmControl()


class _FakeChatGoogleGenerativeAI:
    """Sustituto de ``ChatGoogleGenerativeAI`` sin red ni Docker."""

    def __init__(self, *args, **kwargs) -> None:
        del args, kwargs
        assert _FAKE_LLM.instances is not None
        _FAKE_LLM.instances.append(self)

    def with_structured_output(self, schema: type) -> _RecordingStructuredInvoker:
        del schema
        if _FAKE_LLM.fail_with is not None:
            raise _FAKE_LLM.fail_with
        if _FAKE_LLM.decide is None:
            raise RuntimeError("Fake LLM sin comportamiento configurado.")
        assert _FAKE_LLM.call_log is not None
        return _RecordingStructuredInvoker(_FAKE_LLM.decide, _FAKE_LLM.call_log)


def _install_fake_llm(
    monkeypatch: pytest.MonkeyPatch,
    *,
    decide: Callable[[str], _LlmDuplicateVerdict] | None = None,
    fail_with: Exception | None = None,
) -> _FakeLlmControl:
    monkeypatch.setenv("GEMINI_API_KEY", "test-key-offline-not-real")
    _FAKE_LLM.decide = decide
    _FAKE_LLM.fail_with = fail_with
    _FAKE_LLM.call_log = []
    _FAKE_LLM.instances = []
    monkeypatch.setattr(
        "src.adapters.outbound.langgraph_duplicate_detector.ChatGoogleGenerativeAI",
        _FakeChatGoogleGenerativeAI,
    )
    return _FAKE_LLM


def _memory_stack() -> tuple[
    SQLiteIncidentRepository, InMemoryCosineSemanticStore, LangGraphDuplicateDetector
]:
    repo = SQLiteIncidentRepository(":memory:")
    store = InMemoryCosineSemanticStore()
    detector = LangGraphDuplicateDetector(store, repo)
    return repo, store, detector


def test_ruff_hexagonal_boundaries_have_zero_errors() -> None:
    completed = subprocess.run(
        [sys.executable, "-m", "ruff", "check", "src/"],
        cwd=PROJECT_ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    assert completed.returncode == 0, (
        "ruff check src/ debe reportar 0 errores de fronteras hexagonales.\n"
        f"stdout:\n{completed.stdout}\nstderr:\n{completed.stderr}"
    )


def test_paraphrased_duplicate_inc_3101_vs_3102(monkeypatch: pytest.MonkeyPatch) -> None:
    fake = _install_fake_llm(
        monkeypatch,
        decide=lambda _prompt: _LlmDuplicateVerdict(
            is_duplicate=True,
            duplicate_of=["INC-3101"],
            rationale="Misma causa raíz: outage HTTP 502 en la pasarela de pagos.",
        ),
    )
    _repo, store, detector = _memory_stack()
    store.index_incident(
        "INC-3101",
        _INC_3101_TITLE,
        _INC_3101_RAW,
        "payments-gateway",
        "OPEN",
    )

    result = detector.detect_open_duplicates(
        incident_id="INC-3102",
        title=_INC_3102_TITLE,
        raw_text=_INC_3102_RAW,
        duplicate_group_key="UNIQUE-INC-3102",
    )

    assert result.is_duplicate is True
    assert result.duplicate_of == ["INC-3101"]
    assert result.strategy == "semantic_llm"
    assert "INC-3101" in result.candidate_ids
    assert len(fake.call_log) == 1
    assert "INC-3101" in fake.call_log[0]


def test_redis_semantic_false_positive_rejected(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fake = _install_fake_llm(
        monkeypatch,
        decide=lambda _prompt: _LlmDuplicateVerdict(
            is_duplicate=False,
            duplicate_of=[],
            rationale=(
                "Fallas distintas de Redis: timeout de lectura en sesiones "
                "frente a OOM al escribir; no comparten causa raíz."
            ),
        ),
    )
    _repo, store, detector = _memory_stack()
    store.index_incident(
        "INC-REDIS-TIMEOUT",
        _REDIS_A_TITLE,
        _REDIS_A_RAW,
        "cache-redis",
        "OPEN",
    )

    # Precondición: el doble coseno sí recupera el candidato (alta similitud).
    candidates = store.search_similar(
        f"{_REDIS_B_TITLE}\n{_REDIS_B_RAW}",
        min_similarity=0.50,
    )
    assert any(match.incident_id == "INC-REDIS-TIMEOUT" for match in candidates)
    assert candidates[0].similarity_score >= 0.50

    result = detector.detect_open_duplicates(
        incident_id="INC-REDIS-OOM",
        title=_REDIS_B_TITLE,
        raw_text=_REDIS_B_RAW,
        duplicate_group_key="UNIQUE-REDIS-OOM",
    )

    assert result.is_duplicate is False
    assert result.duplicate_of == []
    assert result.strategy == "semantic_llm"
    assert "INC-REDIS-TIMEOUT" in result.candidate_ids
    assert len(fake.call_log) == 1
    assert "no comparten causa raíz" in result.rationale or "OOM" in result.rationale


def test_short_circuit_without_llm_when_no_candidates(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fake = _install_fake_llm(
        monkeypatch,
        decide=lambda _prompt: _LlmDuplicateVerdict(
            is_duplicate=True,
            duplicate_of=["SHOULD-NOT-RUN"],
            rationale="no debe invocarse",
        ),
    )
    _repo, store, detector = _memory_stack()

    result = detector.detect_open_duplicates(
        incident_id="INC-SOLO",
        title="Incidente aislado sin pares",
        raw_text="Texto único sin candidatos indexados en el store.",
        duplicate_group_key="UNIQUE-SOLO",
    )

    assert result.is_duplicate is False
    assert result.duplicate_of == []
    assert result.strategy == "semantic_short_circuit"
    assert result.candidate_ids == []
    assert fake.instances == []
    assert fake.call_log == []


def test_automatic_fallback_when_llm_fails(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fake = _install_fake_llm(
        monkeypatch,
        fail_with=RuntimeError("simulated offline LLM failure"),
    )
    repo, store, detector = _memory_stack()
    store.index_incident(
        "INC-3101",
        _INC_3101_TITLE,
        _INC_3101_RAW,
        "payments-gateway",
        "OPEN",
    )
    # Misma clave heurística → el fallback puede reportar el duplicado clásico.
    from datetime import datetime

    from src.domain.models import Incident

    repo.save_incident(
        Incident(
            incident_id="INC-3101",
            title=_INC_3101_TITLE,
            component="payments-gateway",
            severity="P0",
            status="OPEN",
            created_at=datetime(2026, 11, 9, 9, 0, 0),
            raw_text=_INC_3101_RAW,
            duplicate_group_key="payments-gateway:http-502-outage",
        )
    )

    result = detector.detect_open_duplicates(
        incident_id="INC-3102",
        title=_INC_3102_TITLE,
        raw_text=_INC_3102_RAW,
        duplicate_group_key="payments-gateway:http-502-outage",
    )

    assert result.strategy == "heuristic_fallback"
    assert result.is_duplicate is True
    assert result.duplicate_of == ["INC-3101"]
    assert len(fake.instances) == 1
    assert fake.call_log == []


def test_mcp_create_incident_and_search_similar_offline(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fake = _install_fake_llm(
        monkeypatch,
        decide=lambda _prompt: _LlmDuplicateVerdict(
            is_duplicate=True,
            duplicate_of=["INC-3101"],
            rationale="Duplicado parafraseado del outage 502.",
        ),
    )
    repo, store, detector = _memory_stack()
    service = IncidentService(
        repo,
        semantic_store=store,
        duplicate_detector=detector,
    )
    mcp_server.configure_service(service)
    try:
        created = mcp_server.create_incident(
            title=_INC_3101_TITLE,
            raw_text=_INC_3101_RAW,
            incident_id="INC-3101",
            created_at="2026-11-09T09:00:00",
        )
        assert created["incident_id"] == "INC-3101"
        assert created["status"] == "OPEN"
        assert "INC-3101" in store._docs

        matches = mcp_server.search_similar_incidents(
            query=f"{_INC_3102_TITLE}\n{_INC_3102_RAW}",
            limit=5,
            only_open=True,
        )
        assert isinstance(matches, list)
        assert len(matches) >= 1
        assert matches[0]["incident_id"] == "INC-3101"
        assert matches[0]["similarity_score"] >= 0.50
        assert "title" in matches[0]
        assert "snippet" in matches[0]

        assert fake.call_log == []
        second = mcp_server.create_incident(
            title=_INC_3102_TITLE,
            raw_text=_INC_3102_RAW,
            incident_id="INC-3102",
            created_at="2026-11-09T09:05:00",
        )
        assert second["incident_id"] == "INC-3102"
        assert second["is_duplicate"] is True
        assert "INC-3101" in second["duplicate_of"]
        assert fake.call_log is not None and len(fake.call_log) == 1
    finally:
        mcp_server.configure_service(
            IncidentService(SQLiteIncidentRepository(":memory:"))
        )
