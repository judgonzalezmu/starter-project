# Contract: Scorers deterministas de triaje

**Feature**: `006-triage-agent-evals`  
**Module**: `evals/scorers/triage_scorers.py`  
**Runtime**: MLflow GenAI `@scorer` → `mlflow.entities.Feedback`

## Shared I/O

**Inputs** (por caso):

- `outputs: dict` — proyección del clasificador (`severity`, `recommended_team`, `strategy`, …)
- `expectations: dict` — etiqueta dorada

**Output**: `Feedback(name=..., value="yes"|"no", rationale=str)`

## `severity_exact_match`

| | |
| :--- | :--- |
| Pass (`yes`) | `str(outputs["severity"]) == str(expectations["severity"])` |
| Fail (`no`) | cualquier divergencia o vacío inesperado |

## `team_exact_match`

| | |
| :--- | :--- |
| Pass (`yes`) | `str(outputs["recommended_team"]) == str(expectations["recommended_team"])` |
| Fail (`no`) | divergencia |

## `domain_contract_and_strategy`

Valida **las tres** condiciones; falla si cualquiera es falsa:

1. `outputs["severity"]` ∈ `{P0,P1,P2,P3}`
2. `outputs["recommended_team"]` ∈ `{Backend-Core, Platform-SRE, Data-DBA, Security-IAM}`
3. `outputs["strategy"] == expectations.get("expected_agent_strategy", "langgraph_agent")`

Reglas especiales de strategy:

| Observada | Resultado |
| :--- | :--- |
| `langgraph_agent` (y coincide expectativa) | pass (si literales OK) |
| `heuristic` | **fail** (baseline de producto H005 esperado en contraste) |
| `heuristic_baseline` | **fail** (alias defensivo **no** emitido por H005; el baseline de producto emite `heuristic`) |
| `heuristic_fallback` | **fail** (degradación) + rationale menciona fallback |
| otro literal distinto de expectativa | **fail** |

## Offline testability

Los tres scorers MUST ser invocables en pytest sin red, MLflow server ni API keys.
