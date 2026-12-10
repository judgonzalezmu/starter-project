# Contract: Runner comparativo baseline vs agente

**Feature**: `006-triage-agent-evals`  
**Entry**: `python -m evals.run_triage_eval`  
**Module**: `evals/run_triage_eval.py`

## CLI

```text
uv run --env-file .env python -m evals.run_triage_eval [--skip-judge]
```

| Flag | Efecto |
| :--- | :--- |
| _(ninguno)_ | Scorers deterministas + juez |
| `--skip-judge` | Solo scorers deterministas |

## Environment

| Variable | Rol |
| :--- | :--- |
| `GEMINI_API_KEY` | Obligatoria en live (embeddings + agente) |
| `EVAL_DATABASE_URL` | DSN `…/incidentops_eval` (sufijo `_eval`) |
| `MLFLOW_TRACKING_URI` | Default `http://localhost:5000` |
| `GEMINI_JUDGE_MODEL` | Modelo del juez (opcional) |
| `GEMINI_MODEL` | Modelo del agente (opcional; se loguea) |

`DATABASE_URL` operativo **no** es la fuente de verdad del runner; la resolución eval MUST rechazar el DB name operativo sin sufijo `_eval`.

## Named runs

| Constante | Valor |
| :--- | :--- |
| Experiment | `incidentops-triage-evals` |
| Baseline run | `triage_rules_baseline` → `RuleBasedTriageClassifier` |
| Agent run | `triage_langgraph_agent` → `LangGraphTriageAgent` |

Ambas corridas usan el **mismo** golden set y los **mismos** scorers (misma expectativa agéntica).

## Predict projection

`classify(incident_id, raw_text)` → dict con al menos:

`severity`, `recommended_team`, `component`, `duplicate_group_key`, `strategy`, `rationale`, `similar_incident_ids`

## Side effects

| Permitido | Prohibido |
| :--- | :--- |
| Sembrar / leer `db-eval` | Mutar `db` / volumen operativo |
| Escribir runs en MLflow eval | Escribir/modificar archivos bajo `src/` |
| Imprimir resumen comparativo | Condicionar exit code a “agente > baseline” |

## Exit semantics

| Situación | Código / resultado |
| :--- | :--- |
| Corrida completa (con o sin juez omitido) | `0` + métricas + resumen lado a lado |
| Falta `GEMINI_API_KEY` / DSN eval inválido | `≠0` + error claro |
| Juez requerido falla a mitad | Abortar (`≠0` / excepción); sin informe “completo” parcial |

## Success of the milestone

Producir contraste reportable + pasar offline suite. **No** exige superioridad del agente ni piso de exactitud.
