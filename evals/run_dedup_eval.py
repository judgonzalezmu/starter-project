"""Runner MLflow 3: baseline heurística vs LangGraph dedup sobre db-eval.

Uso::

    uv run --env-file .env python -m evals.run_dedup_eval
    uv run --env-file .env python -m evals.run_dedup_eval --skip-judge

Requisitos: ``EVAL_DATABASE_URL`` (*_eval), ``GEMINI_API_KEY``, tracking
``MLFLOW_TRACKING_URI`` (default ``http://localhost:5000``). No altera la BD
operativa ``db`` / ``DATABASE_URL``.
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

from evals.scorers.dedup_scorers import (
    build_dedup_rationale_judge,
    duplicate_decision_exact,
    short_circuit_strategy,
)
from evals.seed_corpus import prepare_eval_environment, resolve_eval_database_url
from src.adapters.outbound.factory import create_incident_repository
from src.adapters.outbound.langgraph_duplicate_detector import (
    HeuristicDuplicateDetector,
    LangGraphDuplicateDetector,
)
from src.adapters.outbound.pgvector_semantic_store import PgVectorIncidentSemanticStore

_PROJECT_ROOT = Path(__file__).resolve().parent.parent
_GOLDEN_PATH = _PROJECT_ROOT / "evals" / "datasets" / "dedup_golden.json"
_EXPERIMENT_NAME = "incidentops-dedup-evals"
_DEFAULT_TRACKING_URI = "http://localhost:5000"
_STRATEGY_ALIAS = {"semantic_llm": "langgraph_semantic_agent"}

DetectFn = Callable[..., Any]


def load_dedup_dataset(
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


def _make_predict_fn(detector: DetectFn) -> Callable[..., dict[str, Any]]:
    """Envuelve el detector; firma = las 4 llaves de ``inputs`` (MLflow ``**inputs``)."""

    def predict_fn(
        incident_id: str,
        title: str,
        raw_text: str,
        duplicate_group_key: str,
    ) -> dict[str, Any]:
        result = detector.detect_open_duplicates(
            incident_id=incident_id,
            title=title,
            raw_text=raw_text,
            duplicate_group_key=duplicate_group_key,
        )
        strategy = _STRATEGY_ALIAS.get(result.strategy, result.strategy)
        return {
            "is_duplicate": bool(result.is_duplicate),
            "duplicate_of": list(result.duplicate_of),
            "strategy": strategy,
            "rationale": result.rationale,
            "candidate_ids": list(result.candidate_ids),
        }

    return predict_fn


def _build_scorers(*, skip_judge: bool) -> list[Any]:
    scorers: list[Any] = [duplicate_decision_exact, short_circuit_strategy]
    if not skip_judge:
        scorers.append(build_dedup_rationale_judge())
    return scorers


def _print_metrics_block(run_name: str, metrics: Mapping[str, Any] | None) -> None:
    print(f"\n=== {run_name} ===")
    if not metrics:
        print("(sin métricas)")
        return
    for key in sorted(metrics):
        print(f"  {key}: {metrics[key]}")


def _print_comparative_summary(
    heuristic_metrics: Mapping[str, Any] | None,
    agent_metrics: Mapping[str, Any] | None,
) -> None:
    left = dict(heuristic_metrics or {})
    right = dict(agent_metrics or {})
    keys = sorted(set(left) | set(right))
    print("\n=== Resumen comparativo ===")
    print(f"{'metric':<48} {'heuristic':>14} {'langgraph':>14}")
    print("-" * 78)
    for key in keys:
        h = left.get(key, "—")
        a = right.get(key, "—")
        print(f"{key:<48} {str(h):>14} {str(a):>14}")


def run_dedup_eval(*, skip_judge: bool = False) -> int:
    """Siembra db-eval, ejecuta las dos corridas MLflow e imprime el resumen."""
    if not (os.environ.get("GEMINI_API_KEY") or "").strip():
        print(
            "GEMINI_API_KEY es obligatoria (embeddings + LangGraph dedup).",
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

    dataset = load_dedup_dataset()
    scorers = _build_scorers(skip_judge=skip_judge)
    repo = create_incident_repository(eval_dsn)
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

    heuristic = HeuristicDuplicateDetector(repo)
    with mlflow.start_run(run_name="dedup_heuristic_baseline") as run_h:
        mlflow.log_params({**common_params, "detector": "HeuristicDuplicateDetector"})
        result_h = genai_evaluate(
            data=dataset,
            predict_fn=_make_predict_fn(heuristic),
            scorers=scorers,
        )
        print(f"Run heuristic id={run_h.info.run_id}")
        _print_metrics_block("dedup_heuristic_baseline", result_h.metrics)

    agent = LangGraphDuplicateDetector(semantic_store, repo)
    with mlflow.start_run(run_name="dedup_langgraph_agent") as run_a:
        mlflow.log_params({**common_params, "detector": "LangGraphDuplicateDetector"})
        result_a = genai_evaluate(
            data=dataset,
            predict_fn=_make_predict_fn(agent),
            scorers=scorers,
        )
        print(f"Run langgraph id={run_a.info.run_id}")
        _print_metrics_block("dedup_langgraph_agent", result_a.metrics)

    _print_comparative_summary(result_h.metrics, result_a.metrics)
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Evalúa deduplicación heurística vs LangGraph en db-eval."
    )
    parser.add_argument(
        "--skip-judge",
        action="store_true",
        help="Omite el juez LLM; solo scorers deterministas.",
    )
    args = parser.parse_args(list(argv) if argv is not None else None)
    return run_dedup_eval(skip_judge=args.skip_judge)


if __name__ == "__main__":
    raise SystemExit(main())
