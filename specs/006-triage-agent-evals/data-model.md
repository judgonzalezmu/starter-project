# Data Model: H006 Evaluación comparativa de triaje

**Feature**: `006-triage-agent-evals`  
**Date**: 2026-12-09  
**Spec**: [spec.md](./spec.md) · **Research**: [research.md](./research.md)

H006 no altera el esquema operativo de IncidentOps ni los modelos de dominio de producto. Define entidades de **medición** versionadas en `evals/` y registradas en MLflow/`db-eval` solo en corridas live.

## 1. Caso etiquetado de triaje (golden row)

Fuente canónica: `evals/datasets/triage_golden.json` (lista JSON).

| Campo | Tipo | Obligatorio | Regla |
| :--- | :--- | :--- | :--- |
| `case_id` | `str` | sí | Identificador estable (`TRIAGE-01` …); único en el archivo |
| `source` | `str` | no | Trazabilidad pedagógica (p. ej. `INC-1001`, `edge-new`) |
| `inputs.incident_id` | `str` | sí | Id pasado al clasificador (suele coincidir con `case_id`) |
| `inputs.raw_text` | `str` | sí | Texto del reporte |
| `expectations.severity` | `P0`–`P3` | sí | Etiqueta de severidad |
| `expectations.recommended_team` | team canónico | sí | Uno de: `Backend-Core`, `Platform-SRE`, `Data-DBA`, `Security-IAM` |
| `expectations.expected_agent_strategy` | `str` | sí | En este hito: siempre `langgraph_agent` |
| `expectations.notes` | `str` | no | Comentario humano; no se puntúa |

### Cobertura mínima (validación estructural)

- ≥ 10 casos.
- Unión de severidades esperadas = `{P0,P1,P2,P3}`.
- Unión de equipos esperados = los cuatro canónicos.
- **No** se exigen etiquetas de `component` ni `duplicate_group_key` para el puntaje.

### Relación con corpus de siembra

`evals/seed_corpus.py` siembra incidentes históricos en `db-eval` para similitud del agente. El golden set es independiente (consultas/casos de evaluación); no todos los `source` INC-* se insertan como queries.

## 2. Salida proyectada del clasificador (predict outputs)

Dict producido por el `predict_fn` del runner a partir de `TriageResult` (dominio H005):

| Campo | Puntuado exact match | Uso |
| :--- | :--- | :--- |
| `severity` | sí | `severity_exact_match` + contrato |
| `recommended_team` | sí | `team_exact_match` + contrato |
| `strategy` | vía contrato/estrategia | `domain_contract_and_strategy` |
| `rationale` | vía juez | `triage_rationale_quality` |
| `component` | no | contexto / inspección |
| `duplicate_group_key` | no | contexto / inspección |
| `similar_incident_ids` | no | contexto del juez |

## 3. Valoración de métrica (Feedback)

Entidad MLflow `Feedback` por caso y scorer/juez:

| Campo | Valores | Semántica |
| :--- | :--- | :--- |
| `name` | scorer id | p. ej. `severity_exact_match` |
| `value` | `"yes"` \| `"no"` | acierto / fallo (o acepta / no acepta en juez) |
| `rationale` | `str` | explicación corta determinista o del juez |

Agregados por corrida: métricas MLflow GenAI derivadas de los Feedback (proporciones / mean según el SDK); el resumen CLI las imprime lado a lado.

## 4. Corrida de evaluación (MLflow Run)

| Atributo | Baseline | Agente |
| :--- | :--- | :--- |
| `run_name` | `triage_rules_baseline` | `triage_langgraph_agent` |
| Clasificador | `RuleBasedTriageClassifier` | `LangGraphTriageAgent` |
| Experimento | `incidentops-triage-evals` | idem |
| Scorers | mismos (misma expectativa agéntica) | idem |
| Juez | incluido salvo `--skip-judge` | idem |

Params típicos logueados: `skip_judge`, `tracking_uri`, `eval_database`, `dataset_size`, `judge_model`, `classifier`.

### Transiciones / estados de una corrida

```text
configured → (optional seed db-eval) → evaluating →
  ├─ success (métricas + resumen)
  ├─ aborted (juez requerido falló / infra eval indisponible)
  └─ skipped_judge_pass (solo métricas deterministas si --skip-judge)
```

No hay estado “completo con justificación parcial”.

## 5. Entorno de evaluación aislado

| Recurso | Identidad | Relación |
| :--- | :--- | :--- |
| `db-eval` | PostgreSQL `incidentops_eval` | Volumen `postgres_eval_data`; distinto de `db`/`incidentops` |
| `mlflow` | Tracking UI/API :5000 | Volumen `mlflow_data` (SQLite interno) |
| `EVAL_DATABASE_URL` | DSN eval | MUST incluir sufijo `_eval`; MUST NOT ser el DSN operativo |
| `DATABASE_URL` | DSN operativo | No usado por el runner de triaje eval |

## 6. Invariantes (no negociables en este hito)

- Exact match solo severity + team.
- Expectativa de strategy agéntica uniforme en el golden set.
- Baseline con `strategy=heuristic` falla contrato/estrategia de forma esperada.
- `heuristic_fallback` cuenta como fallo de estrategia aunque severity/team coincidan.
- Literales inválidos → fallo de contrato.
- Producto operativo (`src/` de negocio + `db`) sin mutaciones atribuibles a la eval.
