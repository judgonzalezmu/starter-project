"""Runner MLflow 3: baseline de reglas vs LangGraph triage sobre db-eval.

Uso::

    uv run --env-file .env python -m evals.run_triage_eval
    uv run --env-file .env python -m evals.run_triage_eval --skip-judge

Requisitos: ``EVAL_DATABASE_URL`` (*_eval), ``GEMINI_API_KEY``, tracking
``MLFLOW_TRACKING_URI`` (default ``http://localhost:5000``). No altera la BD
operativa ``db`` / ``DATABASE_URL`` ni modifica archivos bajo ``src/``.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from typing import Any

import mlflow
from mlflow.genai import evaluate as genai_evaluate

from evals.scorers.triage_scorers import (
    build_triage_rationale_judge,
    domain_contract_and_strategy,
    severity_exact_match,
    team_exact_match,
)
from evals.seed_corpus import prepare_eval_environment, resolve_eval_database_url
from src.adapters.outbound.langgraph_triage_agent import (
    LangGraphTriageAgent,
    RuleBasedTriageClassifier,
)
from src.adapters.outbound.pgvector_semantic_store import PgVectorIncidentSemanticStore

_PROJECT_ROOT = Path(__file__).resolve().parent.parent
_GOLDEN_PATH = _PROJECT_ROOT / "evals" / "datasets" / "triage_golden.json"
_EXPERIMENT_NAME = "incidentops-triage-evals"
_DEFAULT_TRACKING_URI = "http://localhost:5000"
_RUN_BASELINE = "triage_rules_baseline"
_RUN_AGENT = "triage_langgraph_agent"

def load_triage_dataset(
    path: Path | str | None = None,
) -> list[dict[str, Any]]:
    """Carga el golden set como filas ``{inputs, expectations}`` para MLflow."""
    golden = Path(path) if path is not None else _GOLDEN_PATH
    rows: list[dict[str, Any]] = json.loads(golden.read_text(encoding="utf-8"))
    dataset: list[dict[str, Any]] = []
    for row in rows:
        dataset.append(
            {
                "inputs": dict(row["inputs"]),
                "expectations": dict(row["expectations"]),
            }
        )
    return dataset


def _make_predict_fn(classifier: Any) -> Callable[..., dict[str, Any]]:
    """Envuelve el clasificador; firma = llaves de ``inputs`` (MLflow ``**inputs``)."""

    def predict_fn(incident_id: str, raw_text: str) -> dict[str, Any]:
        result = classifier.classify(incident_id, raw_text)
        return {
            "severity": result.severity,
            "recommended_team": result.recommended_team,
            "component": result.component,
            "duplicate_group_key": result.duplicate_group_key,
            "strategy": result.strategy,
            "rationale": result.rationale,
            "similar_incident_ids": list(result.similar_incident_ids),
        }

    return predict_fn


def _build_scorers(*, skip_judge: bool) -> list[Any]:
    scorers: list[Any] = [
        severity_exact_match,
        team_exact_match,
        domain_contract_and_strategy,
    ]
    if not skip_judge:
        scorers.append(build_triage_rationale_judge())
    return scorers


def _print_metrics_block(run_name: str, metrics: Mapping[str, Any] | None) -> None:
    print(f"\n=== {run_name} ===")
    if not metrics:
        print("(sin métricas)")
        return
    for key in sorted(metrics):
        print(f"  {key}: {metrics[key]}")


def _print_comparative_summary(
    baseline_metrics: Mapping[str, Any] | None,
    agent_metrics: Mapping[str, Any] | None,
) -> None:
    left = dict(baseline_metrics or {})
    right = dict(agent_metrics or {})
    keys = sorted(set(left) | set(right))
    print("\n=== Resumen comparativo ===")
    print(f"{'metric':<48} {'baseline':>14} {'langgraph':>14}")
    print("-" * 78)
    for key in keys:
        h = left.get(key, "—")
        a = right.get(key, "—")
        print(f"{key:<48} {str(h):>14} {str(a):>14}")


def run_triage_eval(*, skip_judge: bool = False) -> int:
    """Siembra db-eval, ejecuta las dos corridas MLflow e imprime el resumen.

    Si el juez está requerido y falla (construcción o evaluación), aborta con
    código ≠ 0 y no publica un resumen comparativo como corrida completa.
    """
    if not (os.environ.get("GEMINI_API_KEY") or "").strip():
        print(
            "GEMINI_API_KEY es obligatoria (embeddings + LangGraph triage).",
            file=sys.stderr,
        )
        return 1

    tracking_uri = (
        os.environ.get("MLFLOW_TRACKING_URI") or _DEFAULT_TRACKING_URI
    ).strip()
    mlflow.set_tracking_uri(tracking_uri)
    mlflow.set_experiment(_EXPERIMENT_NAME)

    try:
        eval_dsn = resolve_eval_database_url()
        seeded_ids = prepare_eval_environment()
    except ValueError as exc:
        print(str(exc), file=sys.stderr)
        return 1

    dataset = load_triage_dataset()
    try:
        scorers = _build_scorers(skip_judge=skip_judge)
    except Exception as exc:
        print(
            f"Corrida abortada: juez/scorers no disponibles ({exc}). "
            "Relanzar con --skip-judge para métricas solo deterministas.",
            file=sys.stderr,
        )
        return 1

    semantic_store = PgVectorIncidentSemanticStore(dsn=eval_dsn)

    common_params = {
        "skip_judge": str(skip_judge),
        "tracking_uri": tracking_uri,
        "eval_database": eval_dsn.split("/")[-1],
        "seeded_incident_ids": ",".join(seeded_ids),
        "gemini_model": os.environ.get("GEMINI_MODEL", ""),
        "judge_model": os.environ.get("GEMINI_JUDGE_MODEL", "gemini-2.5-flash"),
        "dataset_size": str(len(dataset)),
    }

    # Producto expone strategy="heuristic" (no strategy_name); corrida nombrada baseline.
    try:
        baseline = RuleBasedTriageClassifier()
        with mlflow.start_run(run_name=_RUN_BASELINE) as run_h:
            mlflow.log_params(
                {**common_params, "classifier": "RuleBasedTriageClassifier"}
            )
            result_h = genai_evaluate(
                data=dataset,
                predict_fn=_make_predict_fn(baseline),
                scorers=scorers,
            )
            print(f"Run baseline id={run_h.info.run_id}")
            _print_metrics_block(_RUN_BASELINE, result_h.metrics)

        agent = LangGraphTriageAgent(semantic_store)
        with mlflow.start_run(run_name=_RUN_AGENT) as run_a:
            mlflow.log_params(
                {**common_params, "classifier": "LangGraphTriageAgent"}
            )
            result_a = genai_evaluate(
                data=dataset,
                predict_fn=_make_predict_fn(agent),
                scorers=scorers,
            )
            print(f"Run langgraph id={run_a.info.run_id}")
            _print_metrics_block(_RUN_AGENT, result_a.metrics)
    except Exception as exc:
        print(
            f"Corrida abortada: fallo durante la evaluación ({exc}). "
            "No se publica un informe completo parcial. "
            "Si el juez no está disponible, relanzar con --skip-judge.",
            file=sys.stderr,
        )
        return 1

    _print_comparative_summary(result_h.metrics, result_a.metrics)
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Evalúa triaje heurístico vs LangGraph en db-eval."
    )
    parser.add_argument(
        "--skip-judge",
        action="store_true",
        help="Omite el juez LLM; solo scorers deterministas.",
    )
    args = parser.parse_args(list(argv) if argv is not None else None)
    return run_triage_eval(skip_judge=args.skip_judge)


if __name__ == "__main__":
    raise SystemExit(main())
