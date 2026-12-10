"""Escenarios BDD de Spec 006 — evaluación sistemática de triaje (100% offline)."""

from __future__ import annotations

import ast
import json
from pathlib import Path

import pytest

from evals.run_triage_eval import (
    _EXPERIMENT_NAME,
    _RUN_AGENT,
    _RUN_BASELINE,
    load_triage_dataset,
)
from evals.scorers.triage_scorers import (
    build_triage_rationale_judge,
    domain_contract_and_strategy,
    severity_exact_match,
    team_exact_match,
)

PROJECT_ROOT = Path(__file__).resolve().parent.parent
_GOLDEN_PATH = PROJECT_ROOT / "evals" / "datasets" / "triage_golden.json"
_RUNNER_PATH = PROJECT_ROOT / "evals" / "run_triage_eval.py"
_SPEC_PATH = PROJECT_ROOT / "specs" / "006-triage-agent-evals" / "spec.md"
_CASE_IDS = tuple(f"TRIAGE-{i:02d}" for i in range(1, 11))
_VALID_SEVERITIES = frozenset({"P0", "P1", "P2", "P3"})
_VALID_TEAMS = frozenset(
    {"Backend-Core", "Platform-SRE", "Data-DBA", "Security-IAM"}
)


def test_bdd_golden_dataset_covers_severities_and_teams() -> None:
    """Escenario 1 — Golden dataset de 10 casos con cobertura P0–P3 y cuatro equipos."""
    assert _SPEC_PATH.is_file()
    cases = json.loads(_GOLDEN_PATH.read_text(encoding="utf-8"))
    assert isinstance(cases, list)
    assert len(cases) == 10

    ids = [case["case_id"] for case in cases]
    assert ids == list(_CASE_IDS)

    severities = {case["expectations"]["severity"] for case in cases}
    teams = {case["expectations"]["recommended_team"] for case in cases}
    assert severities == _VALID_SEVERITIES
    assert teams == _VALID_TEAMS

    for case in cases:
        inputs = case["inputs"]
        expectations = case["expectations"]
        assert {"incident_id", "raw_text"} <= set(inputs)
        assert {
            "severity",
            "recommended_team",
            "expected_agent_strategy",
        } <= set(expectations)
        assert expectations["severity"] in _VALID_SEVERITIES
        assert expectations["recommended_team"] in _VALID_TEAMS
        assert expectations["expected_agent_strategy"] == "langgraph_agent"

    dataset = load_triage_dataset(_GOLDEN_PATH)
    assert len(dataset) == 10


def test_bdd_severity_and_team_exact_match_yes_and_no() -> None:
    """Escenario 2 — Scorers de coincidencia exacta de severidad y equipo."""
    yes_sev = severity_exact_match(
        outputs={"severity": "P0"},
        expectations={"severity": "P0"},
    )
    no_sev = severity_exact_match(
        outputs={"severity": "P1"},
        expectations={"severity": "P0"},
    )
    yes_team = team_exact_match(
        outputs={"recommended_team": "Backend-Core"},
        expectations={"recommended_team": "Backend-Core"},
    )
    no_team = team_exact_match(
        outputs={"recommended_team": "Platform-SRE"},
        expectations={"recommended_team": "Backend-Core"},
    )

    assert yes_sev.name == "severity_exact_match"
    assert yes_sev.value == "yes"
    assert no_sev.name == "severity_exact_match"
    assert no_sev.value == "no"
    assert yes_team.name == "team_exact_match"
    assert yes_team.value == "yes"
    assert no_team.name == "team_exact_match"
    assert no_team.value == "no"


def test_bdd_domain_contract_detects_literal_and_fallback() -> None:
    """Escenario 3 — Contrato de dominio y detección de degradación de estrategia."""
    ok = domain_contract_and_strategy(
        outputs={
            "severity": "P0",
            "recommended_team": "Backend-Core",
            "strategy": "langgraph_agent",
        },
        expectations={"expected_agent_strategy": "langgraph_agent"},
    )
    bad_literal = domain_contract_and_strategy(
        outputs={
            "severity": "P9",
            "recommended_team": "Backend-Core",
            "strategy": "langgraph_agent",
        },
        expectations={"expected_agent_strategy": "langgraph_agent"},
    )
    fallback = domain_contract_and_strategy(
        outputs={
            "severity": "P0",
            "recommended_team": "Backend-Core",
            "strategy": "heuristic_fallback",
        },
        expectations={"expected_agent_strategy": "langgraph_agent"},
    )
    baseline = domain_contract_and_strategy(
        outputs={
            "severity": "P0",
            "recommended_team": "Backend-Core",
            "strategy": "heuristic",
        },
        expectations={"expected_agent_strategy": "langgraph_agent"},
    )

    assert ok.name == "domain_contract_and_strategy"
    assert ok.value == "yes"
    assert bad_literal.value == "no"
    assert "fuera de literales" in (bad_literal.rationale or "")
    assert fallback.value == "no"
    assert "heuristic_fallback" in (fallback.rationale or "")
    assert baseline.value == "no"
    assert "baseline heurística" in (baseline.rationale or "").lower() or (
        "heuristic" in (baseline.rationale or "")
    )


def test_bdd_triage_rationale_judge_gemini_uri_offline(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Escenario 4 — Juez de calidad de justificación offline con gemini:/<modelo>."""
    monkeypatch.delenv("GEMINI_JUDGE_MODEL", raising=False)
    default_judge = build_triage_rationale_judge()
    assert default_judge.name == "triage_rationale_quality"
    assert default_judge.model == "gemini:/gemini-2.5-flash"

    monkeypatch.setenv("GEMINI_JUDGE_MODEL", "gemini-2.0-flash")
    env_judge = build_triage_rationale_judge()
    assert env_judge.model == "gemini:/gemini-2.0-flash"

    explicit = build_triage_rationale_judge(judge_model="gemini-2.5-pro")
    assert explicit.model == "gemini:/gemini-2.5-pro"


def test_bdd_skip_judge_cli_flag(monkeypatch: pytest.MonkeyPatch) -> None:
    """Escenario US3.3 — CLI ``--skip-judge`` se propaga al runner."""
    import evals.run_triage_eval as runner

    seen: dict[str, bool] = {}

    def _fake_run(*, skip_judge: bool = False) -> int:
        seen["skip_judge"] = skip_judge
        return 0

    monkeypatch.setattr(runner, "run_triage_eval", _fake_run)
    assert runner.main(["--skip-judge"]) == 0
    assert seen["skip_judge"] is True
    assert runner.main([]) == 0
    assert seen["skip_judge"] is False


def test_bdd_abort_when_required_judge_fails(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Escenario US3.4 — juez requerido falla → corrida aborta (exit 1), offline."""
    import evals.run_triage_eval as runner

    def _boom_judge(*_a: object, **_k: object) -> None:
        raise RuntimeError("judge unavailable")

    monkeypatch.setenv("GEMINI_API_KEY", "test-key-not-used")
    monkeypatch.setattr(
        runner,
        "resolve_eval_database_url",
        lambda: "postgresql://u:p@h/incidentops_eval",
    )
    monkeypatch.setattr(runner, "prepare_eval_environment", lambda: ["INC-1001"])
    monkeypatch.setattr(runner.mlflow, "set_tracking_uri", lambda *_a, **_k: None)
    monkeypatch.setattr(runner.mlflow, "set_experiment", lambda *_a, **_k: None)
    monkeypatch.setattr(runner, "build_triage_rationale_judge", _boom_judge)

    assert runner.run_triage_eval(skip_judge=False) == 1


def test_bdd_comparative_mlflow_runs_on_db_eval_without_src_changes() -> None:
    """Escenario 5 — Dos corridas MLflow comparativas sobre db-eval sin alterar src/."""
    source = _RUNNER_PATH.read_text(encoding="utf-8")
    tree = ast.parse(source)

    assert _RUN_BASELINE == "triage_rules_baseline"
    assert _RUN_AGENT == "triage_langgraph_agent"
    assert _EXPERIMENT_NAME == "incidentops-triage-evals"
    assert _RUN_BASELINE in source
    assert _RUN_AGENT in source
    assert "prepare_eval_environment" in source
    assert "--skip-judge" in source
    assert "resolve_eval_database_url" in source
    assert "Corrida abortada" in source

    writes_src = False
    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            func = node.func
            name = ""
            if isinstance(func, ast.Attribute):
                name = func.attr
            elif isinstance(func, ast.Name):
                name = func.id
            if name in {"write_text", "write_bytes", "replace", "unlink"}:
                writes_src = True
    assert writes_src is False

    # El runner importa producto como sujeto bajo prueba; no escribe bajo src/.
    assert "src/" not in source or "src.adapters.outbound" in source
    assert "Path(" not in source or "evals" in source
