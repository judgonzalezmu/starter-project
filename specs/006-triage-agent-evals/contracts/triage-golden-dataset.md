# Contract: Golden dataset de triaje

**Feature**: `006-triage-agent-evals`  
**Artifact**: `evals/datasets/triage_golden.json`  
**Loader**: `evals.run_triage_eval.load_triage_dataset`

## Shape

Array JSON de objetos. Cada objeto:

```json
{
  "case_id": "TRIAGE-01",
  "source": "INC-1001",
  "inputs": {
    "incident_id": "TRIAGE-01",
    "raw_text": "..."
  },
  "expectations": {
    "severity": "P0",
    "recommended_team": "Backend-Core",
    "expected_agent_strategy": "langgraph_agent",
    "notes": "opcional"
  }
}
```

## Constraints

| Regla | Valor |
| :--- | :--- |
| Mínimo de casos | 10 |
| Severidades cubiertas | `P0`, `P1`, `P2`, `P3` |
| Equipos cubiertos | `Backend-Core`, `Platform-SRE`, `Data-DBA`, `Security-IAM` |
| `expected_agent_strategy` | siempre `langgraph_agent` en este hito |
| Exact-match labels | solo `severity` y `recommended_team` |
| Fuera de puntaje | `component`, `duplicate_group_key` (no requeridos en expectations) |

## Loader projection

`load_triage_dataset` produce filas MLflow:

```text
{ "inputs": {...}, "expectations": {...} }
```

Ignora metadatos no necesarios para evaluate (`case_id`/`source`/`notes` pueden omitirse en la proyección).

## Validation failure

Si falta cobertura de severidades/equipos, campos obligatorios o tamaño &lt; 10, la validación offline **falla antes** de interpretar métricas live.
