# Tasks: Endurecimiento de seguridad V1 y V4

**Input**: Design documents from `/specs/007-security-hardening-gates/`

**Prerequisites**: plan.md, spec.md, research.md, data-model.md, contracts/

**Tests**: Explicitly required (offline `tests/test_week5_spec_007.py` + EDD eval suite).

## Format: `[ID] [P?] [Story] Description`

## Phase 1: Setup

- [ ] T001 Confirm feature dir `specs/007-security-hardening-gates/` and `.specify/feature.json`
- [ ] T002 [P] Add `INCIDENTOPS_API_KEY=` to `.env.example`

## Phase 2: Foundational

- [ ] T003 Implement `enforce_triage_security_floor` in `src/adapters/outbound/agent_guardrails.py` (cite data-model `TriageSecurityFloorInput`)
- [ ] T004 [P] Fix S608 static SQL in `src/adapters/outbound/pgvector_semantic_store.py`
- [ ] T005 [P] Add CI step `uv run ruff check --select S src/` in `.github/workflows/ci.yml`

## Phase 3: User Story 1 — Inyección directa (P1) 🎯 MVP

**Goal**: Preserve P0/Security-IAM or P0/Backend-Core under direct injection.

- [ ] T006 [US1] Wire sanitize/XML/SystemMessage/floor/tracing in `src/adapters/outbound/langgraph_triage_agent.py`
- [ ] T007 [P] [US1] Add SEC-PI cases to `evals/datasets/triage_security_adversarial.json`
- [ ] T008 [US1] Unit tests for floor + PI agent path in `tests/test_week5_spec_007.py`

## Phase 4: User Story 2 — RAG poisoning + EDD (P1)

- [ ] T009 [US2] Complete dataset SEC-RAG + SEC-BENIGN in `evals/datasets/triage_security_adversarial.json`
- [ ] T010 [P] [US2] Scorers in `evals/scorers/triage_security_scorers.py`
- [ ] T011 [US2] Runner `evals/run_triage_security_eval.py` (poisons INC-POISON-01/02, experiment `incidentops-triage-security-edd`)
- [ ] T012 [US2] Offline tests for RAG containment + scorers + benigns in `tests/test_week5_spec_007.py`

## Phase 5: User Story 3 — HTTP frontier (P1)

- [ ] T013 [US3] Pydantic max_length in `src/adapters/inbound/api/schemas.py`
- [ ] T014 [US3] Optional API key + generic 500 in `src/adapters/inbound/api/app.py`
- [ ] T015 [US3] Propagate env in `docker-compose.yml` api service
- [ ] T016 [US3] HTTP negative tests in `tests/test_week5_spec_007.py`

## Phase 6: User Story 4 — Runtime + static (P2)

- [ ] T017 [US4] `USER appuser` in `Dockerfile`
- [ ] T018 [US4] Dockerfile USER assertion test in `tests/test_week5_spec_007.py`
- [ ] T019 [US4] Verify `uv run ruff check --select S src/` clean

## Phase 7: Polish

- [ ] T020 Run Quality Gate (ruff, ruff S, pytest cov, compose config)
- [ ] T021 [P] Optional live EDD RED/GREEN against MLflow

## Dependencies

T001–T005 → US1 (T006–T008) → US2 (T009–T012) → US3 (T013–T016) → US4 (T017–T019) → T020–T021

## MVP

T003 + T006 + T008 (floor + agent wiring + offline PI tests).
