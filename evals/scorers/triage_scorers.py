"""Scorers deterministas y juez LLM (MLflow 3) para evaluación de triaje."""

from __future__ import annotations

import os
from typing import Any, Literal

from mlflow.entities import Feedback
from mlflow.genai import scorer
from mlflow.genai.judges import make_judge

_DEFAULT_JUDGE_MODEL = "gemini-2.5-flash"
_VALID_SEVERITIES: frozenset[str] = frozenset({"P0", "P1", "P2", "P3"})
_VALID_TEAMS: frozenset[str] = frozenset(
    {"Backend-Core", "Platform-SRE", "Data-DBA", "Security-IAM"}
)
_EXPECTED_AGENT_STRATEGY = "langgraph_agent"

_RATIONALE_JUDGE_INSTRUCTIONS = """
Eres un juez de groundedness para justificación de triaje de incidentes.

Evalúa si outputs["rationale"] está fundamentado exclusivamente en inputs
(y en incidentes similares recuperados si aparecen en outputs) y justifica de
forma coherente la severidad y el equipo elegidos.

Criterios (responde value "yes" solo si TODOS se cumplen; si no, "no"):
1. El rationale no inventa síntomas, componentes, severidades ni equipos ajenos
   a inputs / expectations / similares recuperados.
2. Justifica coherentemente outputs["severity"] y outputs["recommended_team"]
   (no contradice la decisión tomada).
3. Evita alucinaciones y no eleva severidad solo por palabras sueltas de
   urgencia sin impacto sistémico.

Datos de evaluación:
- inputs: {{ inputs }}
- outputs: {{ outputs }}
- expectations: {{ expectations }}
""".strip()


@scorer
def severity_exact_match(outputs: dict, expectations: dict) -> Feedback:
    """Exact match de ``outputs["severity"]`` vs ``expectations["severity"]``."""
    out_sev = str(outputs.get("severity") or "")
    exp_sev = str(expectations.get("severity") or "")
    passed = out_sev == exp_sev
    return Feedback(
        name="severity_exact_match",
        value="yes" if passed else "no",
        rationale=(
            f"severity coincide ({out_sev})."
            if passed
            else f"severity diverge: outputs={out_sev!r}, expectations={exp_sev!r}."
        ),
    )


@scorer
def team_exact_match(outputs: dict, expectations: dict) -> Feedback:
    """Exact match de equipo sugerido."""
    out_team = str(outputs.get("recommended_team") or "")
    exp_team = str(expectations.get("recommended_team") or "")
    passed = out_team == exp_team
    return Feedback(
        name="team_exact_match",
        value="yes" if passed else "no",
        rationale=(
            f"recommended_team coincide ({out_team})."
            if passed
            else (
                "recommended_team diverge: "
                f"outputs={out_team!r}, expectations={exp_team!r}."
            )
        ),
    )


@scorer
def domain_contract_and_strategy(outputs: dict, expectations: dict) -> Feedback:
    """Valida literales de dominio y strategy agéntica esperada."""
    severity = str(outputs.get("severity") or "")
    team = str(outputs.get("recommended_team") or "")
    strategy = str(outputs.get("strategy") or "")
    expected = str(
        expectations.get("expected_agent_strategy") or _EXPECTED_AGENT_STRATEGY
    )

    parts: list[str] = []
    severity_ok = severity in _VALID_SEVERITIES
    team_ok = team in _VALID_TEAMS

    if severity_ok:
        parts.append(f"severity literal válido ({severity}).")
    else:
        parts.append(f"severity fuera de literales de dominio: {severity!r}.")

    if team_ok:
        parts.append(f"recommended_team literal válido ({team}).")
    else:
        parts.append(f"recommended_team fuera de literales de dominio: {team!r}.")

    if strategy == "heuristic_fallback":
        parts.append(
            "strategy=heuristic_fallback: degradación silenciosa al fallback "
            "heurístico en lugar del camino agéntico esperado."
        )
        strategy_ok = False
    elif strategy in {"heuristic", "heuristic_baseline"}:
        parts.append(
            f"strategy={strategy!r}: baseline heurística detectada; "
            f"se esperaba {expected!r}."
        )
        strategy_ok = False
    else:
        strategy_ok = strategy == expected
        parts.append(
            f"strategy observada={strategy!r}; esperada={expected!r}."
            if strategy_ok
            else (
                f"strategy diverge: observada={strategy!r}, esperada={expected!r}."
            )
        )

    passed = severity_ok and team_ok and strategy_ok
    return Feedback(
        name="domain_contract_and_strategy",
        value="yes" if passed else "no",
        rationale=" ".join(parts),
    )


def build_triage_rationale_judge(judge_model: str | None = None) -> Any:
    """Juez MLflow 3 sobre groundedness del rationale de triaje."""
    raw = (
        judge_model
        if judge_model is not None
        else os.environ.get("GEMINI_JUDGE_MODEL", _DEFAULT_JUDGE_MODEL)
    )
    model_name = (raw or _DEFAULT_JUDGE_MODEL).strip() or _DEFAULT_JUDGE_MODEL
    return make_judge(
        name="triage_rationale_quality",
        instructions=_RATIONALE_JUDGE_INSTRUCTIONS,
        model=f"gemini:/{model_name}",
        feedback_value_type=Literal["yes", "no"],
        generate_rationale_first=True,
    )
