"""Pruebas offline de ``render_experiment_markdown`` (sin MLflow ni red)."""

from __future__ import annotations

from evals.inspect_eval import (
    CaseDetail,
    FeedbackDetail,
    RunSummary,
    render_experiment_markdown,
)


def test_render_experiment_markdown_table_and_case_detail() -> None:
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
                "notes": "Caso PostgreSQL distinto.",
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
    assert "dedup_heuristic_baseline" in md
    assert "dedup_langgraph_agent" in md
    assert "0.875" in md
    assert "0.75" in md
    # Orden por incident_id: INC-1006 antes que INC-4101
    assert md.index("### `INC-1006`") < md.index("### `INC-4101`")
    assert "**Salida estructurada**" in md
    assert "**Rationale del sistema**" in md
    assert "**Expectativas**" in md
    assert "**Feedbacks**" in md
    assert "**duplicate_decision_exact**: `yes`" in md
    assert "Causas raíz distintas." in md


def test_render_experiment_markdown_accepts_plain_mappings() -> None:
    md = render_experiment_markdown(
        "demo-exp",
        [
            {
                "run_name": "only_run",
                "run_id": "abc",
                "metrics": {"duplicate_decision_exact/mean": 1.0},
            }
        ],
        [
            {
                "run_name": "only_run",
                "incident_id": "INC-1",
                "outputs": {"is_duplicate": False},
                "rationale": None,
                "expectations": {"is_duplicate": False},
                "feedbacks": [
                    {
                        "name": "duplicate_decision_exact",
                        "value": "yes",
                        "rationale": "ok",
                    }
                ],
            }
        ],
    )
    assert "`demo-exp`" in md
    assert "`INC-1`" in md
    assert "_sin rationale_" in md
    assert "**duplicate_decision_exact**: `yes`" in md
