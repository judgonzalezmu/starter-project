# Research: H006 Evaluación comparativa de triaje

**Date**: 2026-12-09  
**Spec**: [spec.md](./spec.md)  
**Plan**: [plan.md](./plan.md)

Todas las elecciones técnicas quedan resueltas aquí. No permanece ningún `NEEDS CLARIFICATION`. Clarifications de la spec (2026-12-09), ADR-006 y constitución 1.3.0 prevalecen.

Contexto medido en el repo antes de decidir:

- ADR-006 Opción A ya fija MLflow 3 autohospedado + `db-eval` bajo `profiles: ["eval"]`.
- `docker-compose.yml` ya declara `db-eval` (puerto 5433, DB `incidentops_eval`) y `mlflow` (`ghcr.io/mlflow/mlflow:v3.18.0`).
- Existe superficie `evals/` espejo de dedup: `run_triage_eval.py`, `scorers/triage_scorers.py`, `datasets/triage_golden.json`, `seed_corpus.py`.
- Clasificadores H005 (`RuleBasedTriageClassifier`, `LangGraphTriageAgent`) y `strategy` ∈ {`heuristic`, `langgraph_agent`, `heuristic_fallback`} ya están en outbound.
- Ruff TID251 ya prohíbe `mlflow` en domain/application/inbound.
- `mlflow` ya figura en `pyproject.toml`; no se añaden dependencias nuevas.
- Constitución exige scorers deterministas + juez `GEMINI_JUDGE_MODEL` y tests offline en `tests/`.

---

## 1. Frontera de evaluación (dónde vive la suite)

**Decision**: Todo grading, datasets, runners y cliente MLflow viven bajo `evals/`. El hexágono (`src/domain`, `src/application`, `src/adapters/inbound`) no importa `mlflow` ni módulos de `evals/`. Los runners importan clasificadores outbound como **sujetos bajo prueba**.

**Rationale**: Constitución II/IV y ADR-006; evita invertir dependencias y contaminar el núcleo con SDKs de grading.

**Alternatives considered**: Meter scorers en `src/application` (viola aislamiento). Usar LangSmith cloud (ADR-006 Opción B rechazada: cuenta externa). Phoenix/Langfuse (licencia o topología pesada).

---

## 2. Plataforma live: MLflow + db-eval

**Decision**: Corridas live contra `MLFLOW_TRACKING_URI` (default `http://localhost:5000`) y `EVAL_DATABASE_URL` apuntando a `incidentops_eval` (nombre con sufijo `_eval`). Siembra vía `evals.seed_corpus.prepare_eval_environment` / `resolve_eval_database_url` que **rechaza** DSN operativo `incidentops` sin sufijo eval. Experiment name: `incidentops-triage-evals`. Runs: `triage_rules_baseline` y `triage_langgraph_agent`.

**Rationale**: Aislamiento de datos (FR-007, SC-005); coherente con Compose y con la suite de dedup.

**Alternatives considered**: Evaluar contra `db` operativo (prohibido). Tracking solo local-file sin UI (empeora reproducibilidad pedagógica frente al contenedor ya previsto).

---

## 3. Conjunto dorado y métricas exactas

**Decision**: Dataset versionado `evals/datasets/triage_golden.json` con ≥10 casos. Cada caso: `case_id`, `inputs` (`incident_id`, `raw_text`), `expectations` (`severity`, `recommended_team`, `expected_agent_strategy`). Cobertura obligatoria P0–P3 y los cuatro equipos canónicos. Exact match **solo** severidad y equipo; componente y `duplicate_group_key` pueden aparecer en outputs del predict_fn pero **no** se puntúan (FR-003a).

**Rationale**: Clarifications 2026-12-09; SC-002; reutiliza casos Semanas 1–3 + borde (p. ej. Ingress prod).

**Alternatives considered**: Exact match también de componente/clave (fuera de alcance del hito). Generar golden solo en BD eval (menos portable para gate offline).

---

## 4. Expectativa de estrategia (ambas corridas)

**Decision**: Todos los casos dorados fijan `expected_agent_strategy = "langgraph_agent"`. El scorer `domain_contract_and_strategy` exige literales válidos **y** strategy == expectativa; marca fallo en los valores de producto H005 `heuristic` y `heuristic_fallback`, y de forma defensiva en el alias no emitido `heuristic_baseline` (el baseline de producto emite `heuristic`). En la corrida baseline el fallo de estrategia es **esperado** y forma parte del contraste, no del fallo del hito.

**Rationale**: Clarification de scoring del baseline; detecta degradación silenciosa del agente (FR-004, SC-003).

**Alternatives considered**: Expectativa distinta por corrida (oculta degradaciones al comparar). Solo validar literales sin strategy (no detecta fallback).

---

## 5. Scorers deterministas (MLflow GenAI)

**Decision**: Tres `@scorer` en `evals/scorers/triage_scorers.py` devolviendo `Feedback` con `value` `"yes"`/`"no"`:

1. `severity_exact_match`
2. `team_exact_match`
3. `domain_contract_and_strategy`

Literales canónicos embebidos en el scorer (espejo de dominio, no reimplementación de reglas de impacto).

**Rationale**: Constitución III (scorers deterministas); BDD offline puede invocar scorers sin red.

**Alternatives considered**: Scoring ad-hoc fuera de MLflow (rompe registro unificado live). Importar catálogos desde domain vía side-effects (aceptable leer constantes; no acoplar a `mlflow` desde domain).

---

## 6. Juez LLM de justificación

**Decision**: `build_triage_rationale_judge(judge_model=None)` usa `mlflow.genai.judges.make_judge` con `model=f"gemini:/{name}"`, default `gemini-2.5-flash`, override `GEMINI_JUDGE_MODEL` o argumento explícito. Feedback `Literal["yes","no"]` (acepta / no acepta). Instrucciones de groundedness sobre `rationale` vs inputs/similares/severidad-equipo elegidos. Construcción del juez es testeable offline (URI/modelo) sin llamar al proveedor.

**Rationale**: FR-005; constitución exige `GEMINI_JUDGE_MODEL`; paridad con `dedup_scorers`.

**Alternatives considered**: Juez embebido en el agente (acopla grading al producto). Rubrica multi-escala 1–5 (sobre-especifica el hito; spec pide acepta/no acepta).

---

## 7. Omisión del juez vs fallo del juez

**Decision**:

- Flag CLI `--skip-judge`: omite el juez; conserva scorers deterministas (FR-006).
- Si el juez **está incluido** y falla/no está disponible a mitad de corrida: **abortar** propagando el error (exit ≠ 0 / excepción); no completar publicando justificación parcial como corrida completa (FR-006a). El evaluador relanza con `--skip-judge` para métricas solo deterministas.
- No tragar excepciones del juez en un `except` silencioso dentro del runner.

**Rationale**: Clarification 2026-12-09; SC-004.

**Alternatives considered**: Continuar sin juez tras el primer fallo (rechazado). Marcar N/A y seguir (presenta informe engañoso).

---

## 8. Criterio de éxito del hito (sin umbral de superioridad)

**Decision**: Éxito = (a) gate offline verde + (b) capacidad de producir contraste reportable baseline vs agente. **No** hay umbral de exactitud ni requisito de que el agente supere al baseline (FR-001, FR-001a, SC-001).

**Rationale**: Clarification explícita; evita convertir un experimento de medición en puerta de producto.

**Alternatives considered**: Gate CI que falle si agent_accuracy < baseline (fuera de alcance). Floor numérico fijo (rechazado).

---

## 9. Aceptación offline vs smoke live

**Decision**: Gate mínimo: `tests/test_spec_006_triage_agent_evals.py` valida estructura golden, scorers yes/no, construcción del juez (`gemini:/…`), y configuración estática del runner (nombres de runs, `--skip-judge`, uso de `prepare_eval_environment`, sin escrituras a `src/`). Sin red, Docker ni servidor MLflow. Live Compose + `python -m evals.run_triage_eval` es operativo/opcional.

**Rationale**: FR-010, SC-006; constitución “unit tests 100% offline”.

**Alternatives considered**: Exigir MLflow en CI (frágil, lento). Mezclar tests live en la misma puerta (viola offline).

---

## 10. Auditoría humano-vs-juez

**Decision**: Queda como práctica operativa de calibración **posterior** al hito; no forma parte de aceptación mínima ni de artefactos obligatorios de este plan.

**Rationale**: Clarification 2026-12-09; constitución menciona auditoría periódica como norma de gobernanza continua, no como gate H006.

**Alternatives considered**: Exigir dataset humano versionado en este hito (fuera de alcance acordado).

---

## 11. Predict function y superficie de outputs

**Decision**: `predict_fn(incident_id, raw_text)` llama `classifier.classify(...)` y proyecta dict con al menos: `severity`, `recommended_team`, `strategy`, `rationale`, más campos aditivos no puntuados (`component`, `duplicate_group_key`, `similar_incident_ids`) para el juez/contexto.

**Rationale**: Firma alineada a llaves de `inputs` de MLflow GenAI; juez necesita `rationale` y opcionales similares.

**Alternatives considered**: Evaluar vía HTTP REST (añade acoplamiento inbound y flakiness). Solo devolver campos puntuados (empeora groundedness del juez).
