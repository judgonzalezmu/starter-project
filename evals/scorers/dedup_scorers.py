"""Scorers deterministas y juez LLM (MLflow 3) para deduplicación."""

from __future__ import annotations

import os
from typing import Any, Literal

from mlflow.entities import Feedback
from mlflow.genai import scorer
from mlflow.genai.judges import make_judge

_DEFAULT_JUDGE_MODEL = "gemini-2.5-flash"

_RATIONALE_JUDGE_INSTRUCTIONS = """
Eres un juez de groundedness para detección de duplicados de incidentes.

Evalúa si outputs["rationale"] es coherente con la decisión tomada en outputs
(is_duplicate / duplicate_of / strategy) frente a expectations y al incidente en inputs.

Criterios (responde value "yes" solo si TODOS se cumplen; si no, "no"):
1. El rationale justifica la misma conclusión que outputs["is_duplicate"] y
   outputs["duplicate_of"] (no contradice la decisión).
2. Cita síntomas o hechos presentes en inputs (title/raw_text) o en expectations
   (notes / duplicate_of esperado); no inventa causas, componentes ni IDs ajenos.
3. Distingue claramente falsos positivos (parecidos superficiales) de duplicados
   reales (misma falla o causa raíz), alineado con expectations cuando aplique.

Datos de evaluación:
- inputs: {{ inputs }}
- outputs: {{ outputs }}
- expectations: {{ expectations }}
""".strip()


@scorer
def duplicate_decision_exact(outputs: dict, expectations: dict) -> Feedback:
    """Exact match de is_duplicate y del conjunto duplicate_of."""
    out_flag = bool(outputs.get("is_duplicate"))
    exp_flag = bool(expectations.get("is_duplicate"))
    out_ids = set(outputs.get("duplicate_of") or [])
    exp_ids = set(expectations.get("duplicate_of") or [])

    match_flag = out_flag == exp_flag
    match_ids = out_ids == exp_ids
    passed = match_flag and match_ids

    parts: list[str] = []
    if match_flag:
        parts.append(f"is_duplicate coincide ({out_flag}).")
    else:
        parts.append(
            f"is_duplicate diverge: outputs={out_flag}, expectations={exp_flag}."
        )
    if match_ids:
        parts.append(f"duplicate_of coincide ({sorted(out_ids)}).")
    else:
        parts.append(
            "duplicate_of diverge: "
            f"outputs={sorted(out_ids)}, expectations={sorted(exp_ids)}."
        )

    return Feedback(
        name="duplicate_decision_exact",
        value="yes" if passed else "no",
        rationale=" ".join(parts),
    )


@scorer
def short_circuit_strategy(outputs: dict, expectations: dict) -> Feedback:
    """Valida strategy sin trazas; penaliza heuristic_fallback."""
    strategy = str(outputs.get("strategy") or "")
    expected = str(expectations.get("expected_agent_strategy") or "")

    if strategy == "heuristic_fallback":
        return Feedback(
            name="short_circuit_strategy",
            value="no",
            rationale=(
                "strategy=heuristic_fallback: el agente cayó al fallback "
                "heurístico en lugar del camino semántico esperado."
            ),
        )

    if expected == "semantic_short_circuit":
        passed = strategy == "semantic_short_circuit"
        return Feedback(
            name="short_circuit_strategy",
            value="yes" if passed else "no",
            rationale=(
                f"Se esperaba semantic_short_circuit; strategy observada={strategy!r}."
            ),
        )

    passed = strategy == "langgraph_semantic_agent"
    return Feedback(
        name="short_circuit_strategy",
        value="yes" if passed else "no",
        rationale=(
            "Se esperaba langgraph_semantic_agent "
            f"(expected_agent_strategy={expected!r}); "
            f"strategy observada={strategy!r}."
        ),
    )


def build_dedup_rationale_judge(judge_model: str | None = None) -> Any:
    """Juez MLflow 3 sobre groundedness del rationale (solo variables reservadas)."""
    raw = (
        judge_model
        if judge_model is not None
        else os.environ.get("GEMINI_JUDGE_MODEL", _DEFAULT_JUDGE_MODEL)
    )
    model_name = (raw or _DEFAULT_JUDGE_MODEL).strip() or _DEFAULT_JUDGE_MODEL
    return make_judge(
        name="dedup_rationale_groundedness",
        instructions=_RATIONALE_JUDGE_INSTRUCTIONS,
        model=f"gemini:/{model_name}",
        feedback_value_type=Literal["yes", "no"],
        generate_rationale_first=True,
    )
