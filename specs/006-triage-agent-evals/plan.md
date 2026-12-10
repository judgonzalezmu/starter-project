# Implementation Plan: Evaluación comparativa de triaje (H006)

**Branch**: `006-triage-agent-evals` | **Date**: 2026-12-09 | **Spec**: [spec.md](./spec.md)

**Input**: Feature specification from `/specs/006-triage-agent-evals/spec.md`, más ADR-006, `.specify/memory/constitution.md` v1.3.0 y clarifications 2026-12-09. La suite vive en `evals/` (sujeto bajo prueba = clasificadores outbound H005); el gate mínimo es offline en `tests/`.

**Note**: This template is filled in by the `/speckit-plan` command; its definition describes the execution workflow.

## Summary

Comparar cuantitativamente `RuleBasedTriageClassifier` (baseline) frente a `LangGraphTriageAgent` sobre un conjunto dorado fijo (≥10 casos) midiendo exact match de severidad y equipo, cumplimiento de literales + estrategia agéntica esperada (`langgraph_agent`), y calidad de justificación vía LLM-as-a-Judge (`GEMINI_JUDGE_MODEL`). Las corridas live usan MLflow 3 autohospedado + `db-eval` bajo Compose `profiles: ["eval"]` sin mutar `db`. El éxito del hito es producir el contraste reportable y pasar la validación offline de la suite; no exige superioridad del agente ni umbral de exactitud. Código de grading solo en `evals/`; dominio/aplicación/inbound no importan `mlflow`.

## Technical Context

**Language/Version**: Python ≥ 3.10 (`requires-python` en `pyproject.toml`), gestionado con `uv`.

**Primary Dependencies**: Suite en `evals/`: `mlflow` (≥3.14, GenAI: `evaluate`, `@scorer`, `make_judge`). Sujetos bajo prueba ya en outbound: `RuleBasedTriageClassifier`, `LangGraphTriageAgent`, `PgVectorIncidentSemanticStore`. Persistencia eval: `psycopg[binary]` vía `EVAL_DATABASE_URL` / siembra en `evals/seed_corpus.py`. Sin dependencias nuevas de producto en `src/`. Calidad: pytest, Ruff (TID251 `mlflow` en domain/application/inbound).

**Storage**: Live eval → PostgreSQL `incidentops_eval` (`db-eval`, puerto host 5433) + backend SQLite propio del contenedor `mlflow` (volumen `mlflow_data`). Operativo `db` / `DATABASE_URL` / `incidentops` **no** se usa ni se muta. Golden set versionado en `evals/datasets/triage_golden.json` (archivo, no BD).

**Testing**: `uv run pytest -v` con aceptación H006 en `tests/test_spec_006_triage_agent_evals.py` **100 % offline** (estructura golden, scorers, construcción del juez, configuración de corridas; sin red/Docker/MLflow server). Smoke live opcional: `docker compose --profile eval up -d` + `uv run --env-file .env python -m evals.run_triage_eval` ([--skip-judge]). Frontera: `uv run ruff check src/`.

**Target Platform**: Laboratorio local (Windows/Linux); Compose perfil `eval` opcional para corridas live.

**Project Type**: Suite de evaluación aislada (`evals/`) sobre backend hexagonal existente; no añade canales inbound ni cambia el núcleo de dominio.

**Performance Goals**: Sin SLO de throughput. Gate offline debe completar en segundos sin red. Corrida live acotada por latencia LLM (clasificador + juez opcional) sobre ~10 casos × 2 corridas.

**Constraints**: Constitución I–IV / ADR-006: grading solo en `evals/`; `mlflow` prohibido en `src/domain/`, `src/application/`, `src/adapters/inbound/` (Ruff TID251). Exact match solo severidad y equipo (no componente ni `duplicate_group_key`). Misma expectativa `expected_agent_strategy=langgraph_agent` en ambas corridas; baseline falla estrategia a propósito. Juez omitible (`--skip-judge`); si el juez está requerido y falla, abortar la corrida (no informe “completo” parcial). No reabrir ADR-002 ni consenso Spec 001. No cambiar reglas de triaje ni contratos H001–H005. Secretos solo por entorno (`GEMINI_API_KEY`, `GEMINI_JUDGE_MODEL`, `EVAL_DATABASE_URL`, `MLFLOW_TRACKING_URI`). Auditoría humano-vs-juez fuera del gate del hito.

**Scale/Scope**: 10 casos dorados etiquetados; 3 scorers deterministas + 1 juez; 2 runs MLflow nombrados (`triage_rules_baseline`, `triage_langgraph_agent`); experimento `incidentops-triage-evals`; tests BDD offline; runner CLI; sin umbral de superioridad.

## Constitution Check

*GATE: Must pass before Phase 0 research. Re-check after Phase 1 design.*

Fuente: `.specify/memory/constitution.md` v1.3.0, ADR-006 (Opción A) y skill de fronteras hexagonales. Evaluación previa a la investigación: **PASS**. Ninguna puerta obliga a `NEEDS CLARIFICATION` ni a justificar violación.

| Puerta | Resultado | Cómo se cumple en este diseño |
| :--- | :--- | :--- |
| I. Núcleo determinista | PASS | No se modifica `triage_rules` / SLA / modelos de negocio; clasificadores existentes son sujetos bajo prueba. |
| II. Hexagonal + evals (ADR-003/005/006) | PASS | Suite en `evals/`; producto no importa grading; inbound no usa MLflow. |
| III. Gobierno y calidad | PASS | Scorers deterministas + juez `GEMINI_JUDGE_MODEL`; tests offline en `tests/`; Compose `profiles: ["eval"]`; TID251 `mlflow`. |
| IV. Plataforma eval aislada | PASS | `db-eval` + `mlflow` disjuntos de `db`; runner siembra solo eval DSN. |
| Invariantes de dominio | PASS | Literales P0–P3 y cuatro equipos en scorers/golden; fallback ADR-005 observable vía `strategy`. |

## Project Structure

### Documentation (this feature)

```text
specs/006-triage-agent-evals/
├── plan.md              # This file (/speckit-plan command output)
├── research.md          # Phase 0 output
├── data-model.md        # Phase 1 output
├── quickstart.md        # Phase 1 output
├── contracts/           # Phase 1 output
│   ├── triage-golden-dataset.md
│   ├── triage-deterministic-scorers.md
│   ├── triage-rationale-judge.md
│   └── comparative-eval-runner.md
└── tasks.md             # Phase 2 (/speckit-tasks — NOT created by /speckit-plan)
```

### Source Code (repository root)

```text
evals/
├── datasets/
│   └── triage_golden.json          # ≥10 casos etiquetados (P0–P3 + 4 equipos)
├── scorers/
│   └── triage_scorers.py           # severity/team exact + contract/strategy + judge builder
├── seed_corpus.py                  # siembra reproducible en db-eval (no toca db)
├── run_triage_eval.py              # dos corridas MLflow + resumen comparativo + --skip-judge
└── inspect_eval.py                 # inspección opcional de traces/runs (operativo)
src/                                # sujeto bajo prueba; sin imports mlflow en domain/app/inbound
├── adapters/outbound/
│   ├── langgraph_triage_agent.py   # RuleBasedTriageClassifier + LangGraphTriageAgent
│   └── pgvector_semantic_store.py  # recuperación en EVAL_DATABASE_URL
docker-compose.yml                  # services db-eval + mlflow under profiles: ["eval"]
tests/
└── test_spec_006_triage_agent_evals.py   # BDD offline (gate mínimo)
```

**Structure Decision**: Layout de evaluación aislada (ADR-006). No se añade paquete bajo `src/` ni se reubica grading en application/inbound. El patrón espeja la suite de deduplicación ya presente en `evals/` (`run_*_eval.py`, `scorers/`, `datasets/*_golden.json`). `tasks.md` queda para `/speckit-tasks`.

Orden de construcción (si hay gaps respecto al repo): golden + validación estructural → scorers deterministas → juez parametrizable → runner comparativo (abort on judge failure) → tests offline → quickstart/smoke `eval` profile.

## Complexity Tracking

> **Fill ONLY if Constitution Check has violations that must be justified**

No hay violaciones. Esta sección no aplica.

## Phase 0 — Research

Artefacto: [research.md](./research.md).

Decisiones cerradas allí (ninguna queda en `NEEDS CLARIFICATION`):

- Aislamiento `evals/` + Compose `eval` (ADR-006 Opción A) sin tocar `db`.
- Golden set versionado JSON con expectativas agénticas uniformes; exact match solo severity/team.
- Scorers MLflow `@scorer` deterministas + `make_judge` con `gemini:/` y `GEMINI_JUDGE_MODEL`.
- Dos runs nombrados; éxito = reporte comparable, no superioridad.
- `--skip-judge` vs abort obligatorio si el juez requerido falla.
- Gate offline en `tests/`; live smoke opcional; auditoría humana fuera del hito.

## Phase 1 — Design & Contracts

Artefactos: [data-model.md](./data-model.md), [contracts/](./contracts/), [quickstart.md](./quickstart.md).

## Constitution Check (post-Phase 1)

Re-evaluación tras diseño: **PASS**. Contratos y modelo de datos mantienen grading fuera del hexágono, literales de dominio en scorers (no reimplementación de reglas), aislamiento `db-eval`/`mlflow`, y aceptación offline sin red. Sin entradas nuevas en Complexity Tracking.
