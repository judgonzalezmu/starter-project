"""Pruebas 100% offline de evals Semana 4 (sin Gemini, Docker ni MLflow server)."""

from __future__ import annotations

import json
from collections import Counter
from pathlib import Path

import pytest

from evals.inspect_eval import (
    CaseDetail,
    FeedbackDetail,
    RunSummary,
    render_experiment_markdown,
)
from evals.scorers.dedup_scorers import (
    build_dedup_rationale_judge,
    duplicate_decision_exact,
    short_circuit_strategy,
)
from evals.seed_corpus import (
    CORPUS_INCIDENT_IDS,
    load_seed_corpus,
    resolve_eval_database_url,
    seed_eval_corpus,
)
from src.domain.models import Incident, IncidentStatus

PROJECT_ROOT = Path(__file__).resolve().parent.parent
_GOLDEN_PATH = PROJECT_ROOT / "evals" / "datasets" / "dedup_golden.json"
_EXCLUDED_QUERY_IDS = frozenset({"INC-1006", "INC-1008"})
_REQUIRED_CATEGORIES = (
    "duplicado_lexico",
    "duplicado_parafraseado",
    "trampa_falso_positivo",
    "incidente_unico",
)
_EVAL_DSN = "postgresql://incidentops:incidentops@localhost:5433/incidentops_eval"


class FakeRepository:
    """Doble mínimo de ``IncidentRepositoryPort`` (solo ``save_incident``)."""

    def __init__(self) -> None:
        self.saved: dict[str, Incident] = {}

    def save_incident(self, incident: Incident) -> None:
        self.saved[incident.incident_id] = incident


class FakeSemanticStore:
    """Doble mínimo de ``IncidentSemanticSearchPort`` (solo ``index_incident``)."""

    def __init__(self) -> None:
        self.indexed: list[str] = []

    def index_incident(
        self,
        incident_id: str,
        title: str,
        raw_text: str,
        component: str,
        status: IncidentStatus,
    ) -> None:
        self.indexed.append(incident_id)


def test_load_seed_corpus_excludes_query_duplicates() -> None:
    incidents = load_seed_corpus()
    ids = tuple(inc.incident_id for inc in incidents)

    assert len(incidents) == 8
    assert ids == CORPUS_INCIDENT_IDS
    assert _EXCLUDED_QUERY_IDS.isdisjoint(ids)


def test_seed_eval_corpus_with_in_memory_fakes() -> None:
    repo = FakeRepository()
    store = FakeSemanticStore()

    seeded = seed_eval_corpus(repo, semantic_store=store)

    assert seeded == list(CORPUS_INCIDENT_IDS)
    assert len(repo.saved) == 8
    assert len(store.indexed) == 8
    assert set(seeded) == set(repo.saved)
    assert set(seeded) == set(store.indexed)
    assert _EXCLUDED_QUERY_IDS.isdisjoint(seeded)


def test_resolve_eval_database_url_accepts_db_eval(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("EVAL_DATABASE_URL", _EVAL_DSN)
    monkeypatch.delenv("DATABASE_URL", raising=False)

    assert resolve_eval_database_url() == _EVAL_DSN


@pytest.mark.parametrize(
    "eval_url",
    [
        None,
        "",
        "   ",
        "postgresql://incidentops:incidentops@localhost:5432/incidentops",
    ],
)
def test_resolve_eval_database_url_rejects_empty_or_operational(
    monkeypatch: pytest.MonkeyPatch,
    eval_url: str | None,
) -> None:
    if eval_url is None:
        monkeypatch.delenv("EVAL_DATABASE_URL", raising=False)
    else:
        monkeypatch.setenv("EVAL_DATABASE_URL", eval_url)
    monkeypatch.delenv("DATABASE_URL", raising=False)

    with pytest.raises(ValueError):
        resolve_eval_database_url()


def test_dedup_golden_has_eight_balanced_cases() -> None:
    cases = json.loads(_GOLDEN_PATH.read_text(encoding="utf-8"))
    assert isinstance(cases, list)
    assert len(cases) == 8

    counts = Counter(case["category"] for case in cases)
    assert set(counts) == set(_REQUIRED_CATEGORIES)
    assert all(counts[cat] == 2 for cat in _REQUIRED_CATEGORIES)

    for case in cases:
        assert "case_id" in case
        assert "category" in case
        inputs = case["inputs"]
        expectations = case["expectations"]
        assert {"incident_id", "title", "raw_text"} <= set(inputs)
        assert {
            "is_duplicate",
            "duplicate_of",
            "expected_agent_strategy",
        } <= set(expectations)


def test_duplicate_decision_exact_yes_and_no() -> None:
    yes_fb = duplicate_decision_exact(
        outputs={"is_duplicate": True, "duplicate_of": ["INC-1001"]},
        expectations={"is_duplicate": True, "duplicate_of": ["INC-1001"]},
    )
    no_fb = duplicate_decision_exact(
        outputs={"is_duplicate": True, "duplicate_of": ["INC-1001"]},
        expectations={"is_duplicate": False, "duplicate_of": []},
    )

    assert yes_fb.name == "duplicate_decision_exact"
    assert yes_fb.value == "yes"
    assert no_fb.name == "duplicate_decision_exact"
    assert no_fb.value == "no"


def test_short_circuit_strategy_yes_and_no() -> None:
    yes_fb = short_circuit_strategy(
        outputs={"strategy": "langgraph_semantic_agent"},
        expectations={"expected_agent_strategy": "langgraph_semantic_agent"},
    )
    no_fb = short_circuit_strategy(
        outputs={"strategy": "heuristic_fallback"},
        expectations={"expected_agent_strategy": "langgraph_semantic_agent"},
    )

    assert yes_fb.name == "short_circuit_strategy"
    assert yes_fb.value == "yes"
    assert no_fb.name == "short_circuit_strategy"
    assert no_fb.value == "no"


def test_build_dedup_rationale_judge_uri_offline() -> None:
    judge = build_dedup_rationale_judge(judge_model="gemini-2.5-flash")
    assert judge.model == "gemini:/gemini-2.5-flash"


def test_render_experiment_markdown_table_and_feedback_detail() -> None:
    runs = [
        RunSummary(
            run_name="dedup_heuristic_baseline",
            run_id="run-h",
            metrics={
                "duplicate_decision_exact/mean": 0.875,
                "short_circuit_strategy/mean": 0.0,
            },
        ),
        RunSummary(
            run_name="dedup_langgraph_agent",
            run_id="run-a",
            metrics={
                "duplicate_decision_exact/mean": 0.875,
                "short_circuit_strategy/mean": 0.75,
            },
        ),
    ]
    cases = [
        CaseDetail(
            run_name="dedup_langgraph_agent",
            incident_id="INC-4101",
            outputs={
                "is_duplicate": False,
                "duplicate_of": [],
                "strategy": "langgraph_semantic_agent",
                "rationale": "Causas raíz distintas.",
            },
            rationale="Causas raíz distintas.",
            expectations={
                "is_duplicate": False,
                "duplicate_of": [],
                "expected_agent_strategy": "langgraph_semantic_agent",
            },
            feedbacks=(
                FeedbackDetail(
                    name="duplicate_decision_exact",
                    value="yes",
                    rationale="is_duplicate coincide (False).",
                ),
                FeedbackDetail(
                    name="short_circuit_strategy",
                    value="yes",
                    rationale="strategy observada='langgraph_semantic_agent'.",
                ),
            ),
        ),
        CaseDetail(
            run_name="dedup_heuristic_baseline",
            incident_id="INC-1006",
            outputs={
                "is_duplicate": True,
                "duplicate_of": ["INC-1001"],
                "strategy": "heuristic",
                "rationale": "Coincidencia por duplicate_group_key.",
            },
            rationale="Coincidencia por duplicate_group_key.",
            expectations={
                "is_duplicate": True,
                "duplicate_of": ["INC-1001"],
                "expected_agent_strategy": "langgraph_semantic_agent",
            },
            feedbacks=(
                FeedbackDetail(
                    name="duplicate_decision_exact",
                    value="yes",
                    rationale="is_duplicate coincide (True).",
                ),
            ),
        ),
    ]

    md = render_experiment_markdown("incidentops-dedup-evals", runs, cases)

    assert "# Evaluación: `incidentops-dedup-evals`" in md
    assert "duplicate_decision_exact/mean" in md
    assert "short_circuit_strategy/mean" in md
    assert "dedup_heuristic_baseline" in md
    assert "dedup_langgraph_agent" in md
    assert "0.875" in md
    assert "0.75" in md
    assert md.index("### `INC-1006`") < md.index("### `INC-4101`")
    assert "**Salida estructurada**" in md
    assert "**Feedbacks**" in md
    assert "**duplicate_decision_exact**: `yes`" in md
    assert "Causas raíz distintas." in md
