---
description: "Task list for H006 comparative triage agent evaluation"
---

# Tasks: Evaluación comparativa de triaje (H006)

**Input**: Design documents from `/specs/006-triage-agent-evals/`

**Prerequisites**: plan.md, spec.md, research.md, data-model.md, contracts/, quickstart.md, `.specify/memory/constitution.md` v1.3.0, ADR-006

**Tests**: Incluidos. La spec exige aceptación offline (FR-010 / SC-006) en `tests/test_spec_006_triage_agent_evals.py` (BDD sin red ni contenedores). Escribir el test de cada historia y verlo fallar antes de implementar esa historia cuando el comportamiento aún no exista.

**Organization**: Tareas por historia de usuario. Grading solo en `evals/`; no importar `mlflow` desde `src/domain/`, `src/application/` ni `src/adapters/inbound/`. No reabrir ADR-002 ni consenso Spec 001. Sin umbral de superioridad agente vs baseline. Sin dependencias nuevas (`mlflow` ya en `pyproject.toml`).

## Format: `[ID] [P?] [Story] Description`

- **[P]**: Puede ejecutarse en paralelo (archivos distintos, sin depender de tareas incompletas)
- **[Story]**: Historia a la que pertenece la tarea (`US1`–`US4`)
- Las fases Setup, Foundational y Polish no llevan etiqueta de historia

## Path Conventions

- Proyecto único: `evals/`, `src/`, `tests/` en la raíz
- Diseño: `specs/006-triage-agent-evals/`

## Phase 1: Setup (Shared Infrastructure)

**Purpose**: Confirmar frontera de evaluación y esqueleto de aceptación sin dependencias nuevas

- [X] T001 [P] Crear o confirmar el esqueleto `tests/test_spec_006_triage_agent_evals.py` con docstring H006 (BDD offline del gate mínimo) según `specs/006-triage-agent-evals/plan.md` y `specs/006-triage-agent-evals/quickstart.md`
- [X] T002 [P] Confirmar en `pyproject.toml` / `uv.lock` que `mlflow` (≥3.14) ya está declarado; no añadir dependencias según `specs/006-triage-agent-evals/research.md`
- [X] T003 [P] Verificar bans Ruff TID251 de `mlflow` en `src/domain/ruff.toml`, `src/application/ruff.toml` y `src/adapters/inbound/ruff.toml`; no relajar fronteras según constitución III–IV
- [X] T004 [P] Confirmar paquete `evals/` (`evals/__init__.py`, `evals/scorers/`, `evals/datasets/`) fuera de `src/` según ADR-006 y `specs/006-triage-agent-evals/plan.md`

---

## Phase 2: Foundational (Blocking Prerequisites)

**Purpose**: Dataset dorado, resolución segura de `db-eval`, perfil Compose `eval` y loader compartido — bloquean todas las historias

**⚠️ CRITICAL**: Ninguna historia empieza hasta cerrar esta fase

- [X] T005 Autorizar data-model.md caso etiquetado: crear/completar `evals/datasets/triage_golden.json` con ≥10 filas citando data-model.md `inputs.incident_id`, data-model.md `inputs.raw_text`, data-model.md `expectations.severity` (`P0`–`P3`), data-model.md `expectations.recommended_team` (cuatro equipos canónicos), data-model.md `expectations.expected_agent_strategy` (`langgraph_agent` en todos), data-model.md `case_id` únicos; cobertura unión severidades/equipos; sin etiquetas obligatorias de componente/`duplicate_group_key`; según `specs/006-triage-agent-evals/contracts/triage-golden-dataset.md`
- [X] T006 Implementar `load_triage_dataset` en `evals/run_triage_eval.py` proyectando filas `{inputs, expectations}` desde `evals/datasets/triage_golden.json` según contrato golden (depends on T005)
- [X] T007 [P] Asegurar servicios `db-eval` y `mlflow` bajo `profiles: ["eval"]` en `docker-compose.yml` (DB `incidentops_eval`, volumen distinto de `db`, MLflow imagen/puerto acordados) según data-model.md sección Entorno de evaluación aislado y ADR-006
- [X] T008 [P] Completar `resolve_eval_database_url` / `prepare_eval_environment` en `evals/seed_corpus.py` para exigir DSN con sufijo `_eval` (data-model.md `EVAL_DATABASE_URL`) y rechazar el nombre operativo `incidentops` sin sufijo; no mutar `DATABASE_URL`/`db` según `specs/006-triage-agent-evals/research.md`

**Checkpoint**: Golden válido, loader listo, plano Compose eval declarado, siembra eval aislada. Aún sin scorers/juez/resumen comparativo completos por historia.

---

## Phase 3: User Story 1 - Comparar agente frente a reglas sobre casos representativos (Priority: P1) 🎯 MVP

**Goal**: Medir exact match de severidad y equipo para baseline y agente sobre el mismo golden set y producir contraste reportable sin umbral de superioridad

**Independent Test**: Con golden disponible, evaluar ambos clasificadores (offline vía scorers + configuración de corridas; live opcional) y contrastar exactitud severity/team lado a lado

### Tests for User Story 1 ⚠️

> **NOTE: Write these tests FIRST, ensure they FAIL before implementation**

- [X] T009 [US1] Escribir `test_bdd_golden_dataset_covers_severities_and_teams` en `tests/test_spec_006_triage_agent_evals.py` validando data-model.md `case_id`, data-model.md `expectations.severity`, data-model.md `expectations.recommended_team`, data-model.md `expectations.expected_agent_strategy` y `load_triage_dataset`; Escenario US1 / FR-009 (depends on T001, T005, T006)
- [X] T010 [P] [US1] Escribir `test_bdd_severity_and_team_exact_match_yes_and_no` en `tests/test_spec_006_triage_agent_evals.py` para Feedback data-model.md valoración `value` `"yes"`/`"no"` de severity/team; Escenarios US1.1–US1.2 (depends on T001)

### Implementation for User Story 1

- [X] T011 [P] [US1] Implementar `severity_exact_match` en `evals/scorers/triage_scorers.py` comparando outputs vs data-model.md `expectations.severity` → data-model.md Feedback `value`/`rationale`; según `specs/006-triage-agent-evals/contracts/triage-deterministic-scorers.md` (depends on T010 para TDD)
- [X] T012 [P] [US1] Implementar `team_exact_match` en `evals/scorers/triage_scorers.py` comparando outputs vs data-model.md `expectations.recommended_team` → data-model.md Feedback; según contrato scorers (depends on T010)
- [X] T013 [US1] En `evals/run_triage_eval.py`, cablear `_make_predict_fn` proyectando data-model.md predict-output `severity`, data-model.md predict-output `recommended_team`, data-model.md predict-output `strategy`, data-model.md predict-output `rationale`, y sin puntuar data-model.md predict-output `component`, data-model.md predict-output `duplicate_group_key`, data-model.md predict-output `similar_incident_ids`; ejecutar dos corridas MLflow con data-model.md `run_name` `triage_rules_baseline` / `triage_langgraph_agent` sobre el mismo dataset + scorers de exact match; resumen comparativo sin gate de superioridad; según `specs/006-triage-agent-evals/contracts/comparative-eval-runner.md` (depends on T006, T011, T012)

**Checkpoint**: Exactitud severity/team medible y contrastable baseline vs agente (MVP).

---

## Phase 4: User Story 2 - Verificar contrato de clasificación y estrategia observada (Priority: P1)

**Goal**: Detectar literales inválidos y degradación a heurística/`heuristic_fallback`; baseline falla estrategia de forma esperada con la misma expectativa agéntica

**Independent Test**: Scorer de contrato/estrategia marca yes en camino agéntico válido y no ante literales inválidos, `heuristic_fallback` o baseline `heuristic`

### Tests for User Story 2 ⚠️

- [X] T014 [US2] Escribir `test_bdd_domain_contract_detects_literal_and_fallback` en `tests/test_spec_006_triage_agent_evals.py` cubriendo pass agéntico, literal inválido, `heuristic_fallback` y baseline `heuristic` con data-model.md `expectations.expected_agent_strategy`; Escenarios US2.1–US2.4 (depends on T001)

### Implementation for User Story 2

- [X] T015 [US2] Implementar `domain_contract_and_strategy` en `evals/scorers/triage_scorers.py` validando literales de severidad/equipo y data-model.md predict-output `strategy` vs data-model.md `expectations.expected_agent_strategy`; fallar productos H005 `heuristic`/`heuristic_fallback` y, de forma defensiva, el alias no emitido `heuristic_baseline`; según `specs/006-triage-agent-evals/contracts/triage-deterministic-scorers.md` (depends on T014)
- [X] T016 [US2] Incluir `domain_contract_and_strategy` en `_build_scorers` de `evals/run_triage_eval.py` para **ambas** corridas (misma expectativa dorada); el fallo de estrategia del baseline permanece interpretable en el resumen; no puntuar componente/`duplicate_group_key` (FR-003a) (depends on T013, T015)

**Checkpoint**: Contrato/estrategia puntuado; degradaciones y baseline heurístico visibles.

---

## Phase 5: User Story 3 - Auditar calidad de la justificación técnica (Priority: P1)

**Goal**: Juez LLM parametrizable (`GEMINI_JUDGE_MODEL`), omitible con `--skip-judge`, y aborto explícito si el juez requerido falla

**Independent Test**: Construcción offline del juez; corrida con juez valora justificación; pasada rápida sin juez conserva métricas exactas; fallo del juez requerido aborta

### Tests for User Story 3 ⚠️

- [X] T017 [P] [US3] Escribir `test_bdd_triage_rationale_judge_gemini_uri_offline` en `tests/test_spec_006_triage_agent_evals.py` assertando data-model.md Feedback del juez (`name`/`value` contract) vía URI `gemini:/…` default, env y argumento; Escenario US3.1 (depends on T001)
- [X] T018 [US3] En `tests/test_spec_006_triage_agent_evals.py`, cubrir FR-006/FR-006a offline: (1) assert de `--skip-judge` en el CLI/parser de `evals/run_triage_eval.py`; (2) con juez requerido, forzar fallo del juez mediante monkeypatch/doble (p. ej. `build_triage_rationale_judge` o el scorer del juez lanza excepción) y assert de que `run_triage_eval(skip_judge=False)` propaga el error / exit ≠ 0 y no trata la corrida como completa con justificación parcial; sin red ni MLflow server (depends on T001)

### Implementation for User Story 3

- [X] T019 [US3] Implementar `build_triage_rationale_judge` en `evals/scorers/triage_scorers.py` con `make_judge`, fijando data-model.md `Feedback.name`=`triage_rationale_quality` y data-model.md `Feedback.value` ∈ {`"yes"`,`"no"`}; modelo vía arg / `GEMINI_JUDGE_MODEL` / default `gemini:/…`; según `specs/006-triage-agent-evals/contracts/triage-rationale-judge.md` (depends on T017)
- [X] T020 [US3] En `evals/run_triage_eval.py`, añadir CLI `--skip-judge`, incluir juez solo si no se omite, y **propagar/abortar** (exit ≠ 0) si el juez requerido falla a mitad de corrida sin publicar informe “completo” parcial; según `specs/006-triage-agent-evals/contracts/comparative-eval-runner.md` y data-model.md transiciones de corrida (depends on T013, T018, T019)

**Checkpoint**: Justificación auditable; omisión y aborto correctos.

---

## Phase 6: User Story 4 - Ejecutar la comparación en un entorno aislado y reproducible (Priority: P2)

**Goal**: Live eval solo contra plano `eval`; suite de medición fuera del núcleo; gate offline sin red/Docker

**Independent Test**: Runner usa `prepare_eval_environment`/`resolve_eval_database_url`; no escribe `src/`; tests offline pasan sin contenedores

### Tests for User Story 4 ⚠️

- [X] T021 [US4] Escribir `test_bdd_comparative_mlflow_runs_on_db_eval_without_src_changes` en `tests/test_spec_006_triage_agent_evals.py` verificando data-model.md `run_name`s, experimento, `--skip-judge`, siembra eval y ausencia de escrituras a `src/`; Escenarios US4.1–US4.3 / FR-008–FR-010 (depends on T001)

### Implementation for User Story 4

- [X] T022 [US4] Asegurar que `run_triage_eval` en `evals/run_triage_eval.py` llama `resolve_eval_database_url`/`prepare_eval_environment`, fija tracking URI MLflow, usa solo data-model.md `EVAL_DATABASE_URL`/`db-eval`, y no muta `db` ni archivos bajo `src/`; documentar invocación en docstring del módulo alineada a `specs/006-triage-agent-evals/quickstart.md` (depends on T007, T008, T013, T021)
- [X] T023 [US4] Confirmar que `uv run pytest -v tests/test_spec_006_triage_agent_evals.py` completa en verde sin red ni `docker compose` como puerta mínima (SC-006); smoke live permanece opcional (depends on T009–T012, T014–T015, T017–T021)

**Checkpoint**: Aislamiento eval + gate offline reproducible.

---

## Phase 7: Polish & Cross-Cutting Concerns

**Purpose**: Cierre de calidad y docs operativos

- [X] T024 [P] Alinear `specs/006-triage-agent-evals/quickstart.md` con comandos reales del runner/Compose si hubo drift durante la implementación
- [X] T025 [P] Ejecutar `uv run ruff check src/` y confirmar ausencia de `mlflow` en domain/application/inbound
- [X] T026 Ejecutar regresión `uv run pytest -v` (al menos Spec 006 + suites previas relevantes) en verde
- [X] T027 [P] Nota operativa breve (comentario en quickstart o docstring): auditoría humano-vs-juez queda **fuera** del gate H006 (clarification / SC-006)

---

## Dependencies & Execution Order

### Phase Dependencies

- **Setup (Phase 1)**: Sin dependencias
- **Foundational (Phase 2)**: Depende de Setup — **bloquea** todas las historias
- **US1 (Phase 3)**: Tras Foundational — MVP
- **US2 (Phase 4)**: Tras Foundational; integra scorers en el runner de US1 (T016 → T013)
- **US3 (Phase 5)**: Tras Foundational; extiende el mismo runner (T020 → T013)
- **US4 (Phase 6)**: Tras Foundational; consolida aislamiento sobre runner/Compose ya usados
- **Polish (Phase 7)**: Tras las historias deseadas

### User Story Dependencies

- **US1**: No depende de US2–US4 para su test independiente de exact match
- **US2**: Independiente a nivel scorer; el cableado en runner reutiliza T013
- **US3**: Independiente a nivel builder del juez; abort/`--skip-judge` en runner reutiliza T013
- **US4**: Independiente en asserts de aislamiento; implementación afirma contratos de T007/T008/T013

### Within Each User Story

- Tests primero (deben fallar si falta comportamiento)
- Scorers/builders antes de cablear el runner
- Historia completa antes de priorizar la siguiente si se va en serie

### Parallel Opportunities

- T001–T004 en paralelo
- T007–T008 en paralelo tras T005/T006 (T006 depende T005)
- T011–T012 en paralelo tras T010
- T017 en paralelo con otras pruebas US3 una vez T001 exista
- T024, T025, T027 en paralelo en Polish

---

## Parallel Example: User Story 1

```bash
# Tests US1 en paralelo cuando el harness base existe:
Task: "T009 golden coverage test in tests/test_spec_006_triage_agent_evals.py"
Task: "T010 severity/team scorer yes/no test in tests/test_spec_006_triage_agent_evals.py"

# Scorers en paralelo:
Task: "T011 severity_exact_match in evals/scorers/triage_scorers.py"
Task: "T012 team_exact_match in evals/scorers/triage_scorers.py"
```

---

## Parallel Example: User Story 3

```bash
Task: "T017 offline judge URI test in tests/test_spec_006_triage_agent_evals.py"
Task: "T018 skip-judge / abort policy asserts in tests/test_spec_006_triage_agent_evals.py"
```

---

## Implementation Strategy

### MVP First (User Story 1 Only)

1. Phase 1 Setup
2. Phase 2 Foundational
3. Phase 3 US1 (golden + exact match + dos corridas / resumen)
4. **STOP and VALIDATE** con T009/T010 y scorers

### Incremental Delivery

1. Setup + Foundational → base eval lista
2. US1 → contraste severity/team (MVP)
3. US2 → contrato/estrategia
4. US3 → juez + skip/abort
5. US4 → aislamiento y puerta offline formal
6. Polish → ruff, pytest, quickstart

### Parallel Team Strategy

1. Equipo cierra Setup + Foundational
2. Luego:
   - Dev A: US1 scorers + runner exact match
   - Dev B: US2 `domain_contract_and_strategy`
   - Dev C: US3 juez + flags de abort/skip
3. US4 integra aislamiento sobre el runner compartido

---

## Notes

- [P] = archivos distintos, sin depender de trabajo incompleto en el mismo archivo
- Etiqueta `[USn]` solo en fases de historia
- Citar campos canónicos vía `data-model.md Entity.field` en tareas de implementación; no duplicar constraints
- Éxito del hito ≠ agente supera baseline
- Live Compose `eval` es smoke opcional; gate = offline
- Auditoría humano-vs-juez fuera de aceptación mínima
- Commit sugerido por tarea o grupo lógico; prefijo `test`/`feat`/`docs` `[evals]`
