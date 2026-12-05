"""Inspección de corridas MLflow del experimento de deduplicación.

Uso::

    uv run --env-file .env python -m evals.inspect_eval
    uv run --env-file .env python -m evals.inspect_eval --run-name dedup_langgraph_agent
    uv run --env-file .env python -m evals.inspect_eval --output reports/dedup_eval.md

Lee métricas agregadas (``*/mean``) y traces con Feedback/Expectation vía
``mlflow.search_traces(..., return_type="list")``. La función pura
``render_experiment_markdown`` genera el informe Markdown sin I/O.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import mlflow
from mlflow.entities.assessment import Expectation, Feedback

_DEFAULT_EXPERIMENT = "incidentops-dedup-evals"
_DEFAULT_TRACKING_URI = "http://localhost:5000"
_GOLDEN_PATH = Path(__file__).resolve().parent / "datasets" / "dedup_golden.json"
_STRATEGY_FROM_RATIONALE = re.compile(r"strategy observada='([^']+)'")
_TITLE_FROM_PROMPT = re.compile(r"- title:\s*(.+)")


@dataclass(frozen=True)
class FeedbackDetail:
    """Vista serializable de un Feedback de scorer/juez."""

    name: str
    value: Any
    rationale: str | None


@dataclass(frozen=True)
class CaseDetail:
    """Detalle de un caso de evaluación (una trace con assessments)."""

    run_name: str
    incident_id: str
    outputs: dict[str, Any]
    rationale: str | None
    expectations: dict[str, Any]
    feedbacks: tuple[FeedbackDetail, ...] = field(default_factory=tuple)


@dataclass(frozen=True)
class RunSummary:
    """Corrida seleccionada (la más reciente de su ``run_name``)."""

    run_name: str
    run_id: str
    metrics: dict[str, Any]


def render_experiment_markdown(
    experiment_name: str,
    runs: Sequence[RunSummary | Mapping[str, Any]],
    cases: Sequence[CaseDetail | Mapping[str, Any]],
) -> str:
    """Renderiza el informe Markdown a partir de datos ya materializados.

    Función pura: no consulta MLflow ni el filesystem. Acepta dataclasses o
    mappings compatibles para facilitar fixtures de pytest offline.
    """
    run_views = [_coerce_run(item) for item in runs]
    case_views = [_coerce_case(item) for item in cases]

    lines: list[str] = [
        f"# Evaluación: `{experiment_name}`",
        "",
        "## Métricas agregadas (`*/mean`)",
        "",
    ]
    lines.extend(_render_metrics_table(run_views))
    lines.extend(["", "## Detalle caso por caso", ""])

    if not case_views:
        lines.append("_Sin traces con Feedback en las corridas seleccionadas._")
        lines.append("")
        return "\n".join(lines)

    ordered = sorted(
        case_views,
        key=lambda c: (c.incident_id, c.run_name),
    )
    for case in ordered:
        lines.append(f"### `{case.incident_id}` — `{case.run_name}`")
        lines.append("")
        lines.append("**Salida estructurada**")
        lines.append("")
        lines.append("```json")
        lines.append(json.dumps(case.outputs, ensure_ascii=False, indent=2, default=str))
        lines.append("```")
        lines.append("")
        lines.append("**Rationale del sistema**")
        lines.append("")
        lines.append(case.rationale or "_sin rationale_")
        lines.append("")
        lines.append("**Expectativas**")
        lines.append("")
        lines.append("```json")
        lines.append(
            json.dumps(case.expectations, ensure_ascii=False, indent=2, default=str)
        )
        lines.append("```")
        lines.append("")
        lines.append("**Feedbacks**")
        lines.append("")
        if not case.feedbacks:
            lines.append("_sin Feedback_")
            lines.append("")
            continue
        for fb in case.feedbacks:
            lines.append(f"- **{fb.name}**: `{fb.value}`")
            if fb.rationale:
                lines.append(f"  - rationale: {fb.rationale}")
        lines.append("")

    return "\n".join(lines)


def _coerce_run(item: RunSummary | Mapping[str, Any]) -> RunSummary:
    if isinstance(item, RunSummary):
        return item
    return RunSummary(
        run_name=str(item["run_name"]),
        run_id=str(item["run_id"]),
        metrics=dict(item.get("metrics") or {}),
    )


def _coerce_case(item: CaseDetail | Mapping[str, Any]) -> CaseDetail:
    if isinstance(item, CaseDetail):
        return item
    feedbacks_raw = item.get("feedbacks") or ()
    feedbacks: list[FeedbackDetail] = []
    for fb in feedbacks_raw:
        if isinstance(fb, FeedbackDetail):
            feedbacks.append(fb)
        else:
            feedbacks.append(
                FeedbackDetail(
                    name=str(fb["name"]),
                    value=fb.get("value"),
                    rationale=fb.get("rationale"),
                )
            )
    return CaseDetail(
        run_name=str(item["run_name"]),
        incident_id=str(item["incident_id"]),
        outputs=dict(item.get("outputs") or {}),
        rationale=item.get("rationale"),
        expectations=dict(item.get("expectations") or {}),
        feedbacks=tuple(feedbacks),
    )


def _render_metrics_table(runs: Sequence[RunSummary]) -> list[str]:
    if not runs:
        return ["_No hay corridas para comparar._", ""]

    metric_keys = sorted({key for run in runs for key in run.metrics})
    if not metric_keys:
        return ["_Ninguna métrica `*/mean` registrada._", ""]

    headers = ["metric", *[run.run_name for run in runs]]
    widths = [max(len(headers[0]), *(len(k) for k in metric_keys))]
    for idx, run in enumerate(runs):
        col_vals = [headers[idx + 1]] + [
            _fmt_metric(run.metrics.get(key)) for key in metric_keys
        ]
        widths.append(max(len(v) for v in col_vals))

    def _row(cells: Sequence[str]) -> str:
        return (
            "| "
            + " | ".join(cell.ljust(widths[i]) for i, cell in enumerate(cells))
            + " |"
        )

    sep = "|-" + "-|-".join("-" * w for w in widths) + "-|"
    lines = [_row(headers), sep]
    for key in metric_keys:
        cells = [key] + [_fmt_metric(run.metrics.get(key)) for run in runs]
        lines.append(_row(cells))
    return lines


def _fmt_metric(value: Any) -> str:
    if value is None:
        return "—"
    if isinstance(value, float):
        return f"{value:g}"
    return str(value)


def _mean_metrics_from_row(row: Mapping[str, Any]) -> dict[str, Any]:
    metrics: dict[str, Any] = {}
    for key, value in row.items():
        if not isinstance(key, str) or not key.startswith("metrics."):
            continue
        name = key.removeprefix("metrics.")
        if not name.endswith("/mean"):
            continue
        if value is None:
            continue
        try:
            if value != value:  # NaN
                continue
        except Exception:
            pass
        metrics[name] = value
    return metrics


def _load_golden_lookups(
    path: Path | None = None,
) -> tuple[dict[str, str], dict[str, str]]:
    """Índices notes→incident_id y title→incident_id del golden set."""
    golden = path if path is not None else _GOLDEN_PATH
    notes_map: dict[str, str] = {}
    title_map: dict[str, str] = {}
    if not golden.is_file():
        return notes_map, title_map
    rows = json.loads(golden.read_text(encoding="utf-8"))
    for row in rows:
        inputs = row.get("inputs") or {}
        expectations = row.get("expectations") or {}
        incident_id = str(inputs.get("incident_id") or "").strip()
        if not incident_id:
            continue
        notes = expectations.get("notes")
        if isinstance(notes, str) and notes.strip():
            notes_map[notes.strip()] = incident_id
        title = inputs.get("title")
        if isinstance(title, str) and title.strip():
            title_map[title.strip()] = incident_id
    return notes_map, title_map


def _parse_jsonish(raw: Any) -> Any:
    if raw is None:
        return None
    if isinstance(raw, (dict, list)):
        return raw
    if isinstance(raw, str):
        text = raw.strip()
        if not text:
            return None
        try:
            return json.loads(text)
        except json.JSONDecodeError:
            return None
    return None


def _extract_llm_json_payload(parsed_response: Any) -> dict[str, Any] | None:
    """Extrae el JSON de decisión dedup embebido en una respuesta Gemini."""
    if not isinstance(parsed_response, dict):
        return None
    if "is_duplicate" in parsed_response or "rationale" in parsed_response:
        return dict(parsed_response)
    try:
        text = parsed_response["candidates"][0]["content"]["parts"][0]["text"]
    except (KeyError, IndexError, TypeError):
        return None
    if not isinstance(text, str):
        return None
    candidate = text.strip()
    fence = re.match(r"```(?:json)?\s*([\s\S]*?)\s*```", candidate)
    if fence:
        candidate = fence.group(1).strip()
    try:
        payload = json.loads(candidate)
    except json.JSONDecodeError:
        return None
    return payload if isinstance(payload, dict) else None


def _feedback_value(assessment: Feedback) -> Any:
    if assessment.feedback is None:
        if assessment.error is not None:
            return f"ERROR: {assessment.error.error_message}"
        return None
    if assessment.feedback.value is not None:
        return assessment.feedback.value
    err = assessment.feedback.error or assessment.error
    if err is not None:
        return f"ERROR: {err.error_message}"
    return None


def _feedback_rationale(assessment: Feedback) -> str | None:
    if assessment.rationale:
        return assessment.rationale
    err = None
    if assessment.feedback is not None and assessment.feedback.error is not None:
        err = assessment.feedback.error
    elif assessment.error is not None:
        err = assessment.error
    if err is not None:
        return err.error_message
    return None


def _strategy_from_feedbacks(feedbacks: Sequence[FeedbackDetail]) -> str | None:
    for fb in feedbacks:
        if fb.name != "short_circuit_strategy" or not fb.rationale:
            continue
        match = _STRATEGY_FROM_RATIONALE.search(fb.rationale)
        if match:
            return match.group(1)
    return None


def _title_from_request(request_obj: Any) -> str | None:
    if isinstance(request_obj, dict):
        title = request_obj.get("title")
        if isinstance(title, str) and title.strip():
            return title.strip()
        # Prompt Gemini: buscar "- title: ..."
        blob = json.dumps(request_obj, ensure_ascii=False)
        match = _TITLE_FROM_PROMPT.search(blob)
        if match:
            return match.group(1).strip()
    if isinstance(request_obj, str):
        match = _TITLE_FROM_PROMPT.search(request_obj)
        if match:
            return match.group(1).strip()
    return None


def _resolve_incident_id(
    *,
    request_obj: Any,
    expectations: Mapping[str, Any],
    notes_map: Mapping[str, str],
    title_map: Mapping[str, str],
    trace_id: str,
) -> str:
    if isinstance(request_obj, dict):
        raw_id = request_obj.get("incident_id")
        if isinstance(raw_id, str) and raw_id.strip():
            return raw_id.strip()

    notes = expectations.get("notes")
    if isinstance(notes, str) and notes.strip() in notes_map:
        return notes_map[notes.strip()]

    title = _title_from_request(request_obj)
    if title and title in title_map:
        return title_map[title]

    return f"unknown-{trace_id[:8]}"


def _case_from_trace(
    trace: Any,
    *,
    run_name: str,
    notes_map: Mapping[str, str],
    title_map: Mapping[str, str],
) -> CaseDetail | None:
    assessments = list(getattr(getattr(trace, "info", None), "assessments", None) or [])
    feedback_assessments = [
        a
        for a in assessments
        if isinstance(a, Feedback)
        or (
            getattr(a, "feedback", None) is not None
            and getattr(a, "expectation", None) is None
        )
    ]
    if not feedback_assessments:
        return None

    expectation_assessments = [
        a
        for a in assessments
        if isinstance(a, Expectation)
        or getattr(a, "expectation", None) is not None
    ]
    expectations: dict[str, Any] = {}
    for exp in expectation_assessments:
        value = None
        if getattr(exp, "expectation", None) is not None:
            value = exp.expectation.value
        expectations[str(exp.name)] = value

    feedbacks = tuple(
        FeedbackDetail(
            name=str(fb.name),
            value=_feedback_value(fb),
            rationale=_feedback_rationale(fb),
        )
        for fb in feedback_assessments
    )

    request_obj = _parse_jsonish(getattr(getattr(trace, "data", None), "request", None))
    response_obj = _parse_jsonish(getattr(getattr(trace, "data", None), "response", None))

    outputs: dict[str, Any] = {}
    if isinstance(response_obj, dict) and (
        "is_duplicate" in response_obj or "strategy" in response_obj
    ):
        outputs = dict(response_obj)
    else:
        llm_payload = _extract_llm_json_payload(response_obj)
        if llm_payload is not None:
            outputs = dict(llm_payload)

    if "strategy" not in outputs or outputs.get("strategy") in (None, ""):
        inferred = _strategy_from_feedbacks(feedbacks)
        if inferred is not None:
            outputs["strategy"] = inferred

    rationale = outputs.get("rationale")
    if rationale is not None:
        rationale = str(rationale)

    incident_id = _resolve_incident_id(
        request_obj=request_obj,
        expectations=expectations,
        notes_map=notes_map,
        title_map=title_map,
        trace_id=str(getattr(trace, "trace_id", "") or "trace"),
    )

    return CaseDetail(
        run_name=run_name,
        incident_id=incident_id,
        outputs=outputs,
        rationale=rationale,
        expectations=expectations,
        feedbacks=feedbacks,
    )


def select_latest_runs(
    runs_df: Any,
    *,
    run_name: str | None = None,
) -> list[RunSummary]:
    """Elige la corrida más reciente de cada ``run_name`` distinto."""
    if runs_df is None or getattr(runs_df, "empty", True):
        return []

    selected: dict[str, RunSummary] = {}
    # search_runs con order_by start_time DESC → la primera aparición gana.
    for _, row in runs_df.iterrows():
        name = row.get("tags.mlflow.runName")
        if name is None or (isinstance(name, float) and name != name):
            name = row.get("run_name")
        if name is None or (isinstance(name, float) and name != name):
            continue
        name_str = str(name)
        if run_name is not None and name_str != run_name:
            continue
        if name_str in selected:
            continue
        selected[name_str] = RunSummary(
            run_name=name_str,
            run_id=str(row["run_id"]),
            metrics=_mean_metrics_from_row(row),
        )

    return sorted(selected.values(), key=lambda r: r.run_name)


def collect_cases_for_run(
    *,
    experiment_id: str,
    run: RunSummary,
    notes_map: Mapping[str, str],
    title_map: Mapping[str, str],
) -> list[CaseDetail]:
    traces = mlflow.search_traces(
        locations=[experiment_id],
        run_id=run.run_id,
        return_type="list",
        max_results=500,
    )
    cases: list[CaseDetail] = []
    for trace in traces:
        case = _case_from_trace(
            trace,
            run_name=run.run_name,
            notes_map=notes_map,
            title_map=title_map,
        )
        if case is not None:
            cases.append(case)
    return cases


def inspect_experiment(
    *,
    experiment_name: str = _DEFAULT_EXPERIMENT,
    run_name: str | None = None,
    tracking_uri: str | None = None,
) -> tuple[list[RunSummary], list[CaseDetail]]:
    """Consulta MLflow y materializa resúmenes + detalle por caso."""
    uri = (
        tracking_uri
        or os.environ.get("MLFLOW_TRACKING_URI")
        or _DEFAULT_TRACKING_URI
    ).strip()
    mlflow.set_tracking_uri(uri)

    experiment = mlflow.get_experiment_by_name(experiment_name)
    if experiment is None:
        raise LookupError(f"No existe el experimento {experiment_name!r} en {uri}.")

    runs_df = mlflow.search_runs(
        experiment_ids=[experiment.experiment_id],
        order_by=["start_time DESC"],
        max_results=200,
    )
    runs = select_latest_runs(runs_df, run_name=run_name)
    if not runs:
        raise LookupError(
            f"No hay corridas en {experiment_name!r}"
            + (f" con run_name={run_name!r}." if run_name else ".")
        )

    notes_map, title_map = _load_golden_lookups()
    cases: list[CaseDetail] = []
    for run in runs:
        cases.extend(
            collect_cases_for_run(
                experiment_id=experiment.experiment_id,
                run=run,
                notes_map=notes_map,
                title_map=title_map,
            )
        )
    return runs, cases


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=(
            "Inspecciona métricas y traces del experimento de deduplicación MLflow."
        )
    )
    parser.add_argument(
        "--experiment",
        default=_DEFAULT_EXPERIMENT,
        help=f"Nombre del experimento (default: {_DEFAULT_EXPERIMENT}).",
    )
    parser.add_argument(
        "--run-name",
        default=None,
        help="Si se indica, solo inspecciona esa corrida (la más reciente).",
    )
    parser.add_argument(
        "--tracking-uri",
        default=None,
        help="Tracking URI MLflow (default: MLFLOW_TRACKING_URI o localhost:5000).",
    )
    parser.add_argument(
        "--output",
        default=None,
        help="Ruta opcional para exportar el informe Markdown.",
    )
    args = parser.parse_args(list(argv) if argv is not None else None)

    try:
        runs, cases = inspect_experiment(
            experiment_name=args.experiment,
            run_name=args.run_name,
            tracking_uri=args.tracking_uri,
        )
    except LookupError as exc:
        print(str(exc), file=sys.stderr)
        return 1

    report = render_experiment_markdown(args.experiment, runs, cases)
    print(report)

    if args.output:
        out_path = Path(args.output)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(report, encoding="utf-8")
        print(f"\nInforme escrito en {out_path}", file=sys.stderr)

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
