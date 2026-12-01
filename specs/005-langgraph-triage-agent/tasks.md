---
description: "Task list for H005 agentic triage with deterministic fallback"
---

# Tasks: Triaje agéntico con respaldo determinista (H005)

**Input**: Design documents from `/specs/005-langgraph-triage-agent/`

**Prerequisites**: plan.md, spec.md, research.md, data-model.md, contracts/, quickstart.md, `.specify/memory/constitution.md` v1.2.0, ADR-005, skill hexagonal-architecture

**Tests**: Incluidos. La spec exige aceptación BDD y el plan fija `tests/test_spec_005_triage_agent.py` (5 `test_bdd_*`, dobles de `IncidentSemanticSearchPort` + LLM falso, sin red ni Docker; paridad directa sobre `mcp_server.py`). Escribir el test de cada historia y verlo fallar antes de implementar esa historia.

**Organization**: Tareas agrupadas por historia de usuario. Respetar constitución (dominio puro; AI solo outbound detrás de `TriageClassifierPort`; tests AI 100 % offline). No reabrir ADR-002 ni consenso Spec 001. Sin dependencias nuevas (`langgraph` / `langchain-google-genai` ya en `pyproject.toml`).

## Format: `[ID] [P?] [Story] Description`

- **[P]**: Puede ejecutarse en paralelo (archivos distintos, sin depender de tareas incompletas)
- **[Story]**: Historia a la que pertenece la tarea (`US1`–`US4`)
- Las fases Setup, Foundational y Polish no llevan etiqueta de historia

## Path Conventions

- Proyecto único: `src/`, `tests/` en la raíz
- Diseño: `specs/005-langgraph-triage-agent/`

## Phase 1: Setup (Shared Infrastructure)

**Purpose**: Preparar el módulo de aceptación H005 sin dependencias nuevas

- [X] T001 [P] Crear el esqueleto vacío `tests/test_spec_005_triage_agent.py` con docstring de feature H005 (5 BDD offline + paridad MCP) según `specs/005-langgraph-triage-agent/plan.md` y `specs/005-langgraph-triage-agent/quickstart.md`
- [X] T002 [P] Confirmar en `pyproject.toml` y `uv.lock` que `langgraph` y `langchain-google-genai` ya están declarados; no añadir dependencias según `specs/005-langgraph-triage-agent/research.md`
- [X] T003 [P] Verificar que `src/adapters/inbound/ruff.toml` ya banea `src.adapters.outbound.langgraph_triage_agent` (y LangGraph/LLM); no relajar bans de dominio/aplicación según skill hexagonal

---

## Phase 2: Foundational (Blocking Prerequisites)

**Purpose**: Extensión aditiva de dominio/aplicación, puerto de clasificación, clasificador por reglas outbound e inyección en `IncidentService`

**⚠️ CRITICAL**: Ninguna historia empieza hasta cerrar esta fase

- [X] T004 [P] Extender `TriageResult` en `src/domain/models.py` con data-model.md `TriageResult.strategy` (default `"heuristic"`; catálogo `heuristic` \| `langgraph_agent` \| `heuristic_fallback`) y data-model.md `TriageResult.similar_incident_ids` (default `()`; hasta 3 IDs) sin romper constructores existentes; `classify_incident_report` en `src/domain/triage_rules.py` permanece intacto como baseline
- [X] T005 [P] Declarar `TriageClassifierPort` con `classify(incident_id: str, raw_text: str) -> TriageResult` en `src/application/ports.py` según `specs/005-langgraph-triage-agent/contracts/triage-classifier-port.md` y data-model.md sección `TriageClassifierPort`
- [X] T006 Extender `CreationResult` en `src/application/services.py` con data-model.md `CreationResult.triage_strategy` y data-model.md `CreationResult.similar_incident_ids` (origen = campos de `TriageResult`) según `specs/005-langgraph-triage-agent/contracts/triage-result-enrichment.md` (depends on T004)
- [X] T007 Convertir `IncidentService.triage_incident` a método de instancia en `src/application/services.py`: inyectar `triage_classifier: TriageClassifierPort | None = None` en `__init__`; si es `None` delegar en `classify_incident_report`; si no, `self._triage_classifier.classify(...)`; `create_incident` usa el mismo camino y rellena data-model.md `CreationResult.triage_strategy` y data-model.md `CreationResult.similar_incident_ids` según `specs/005-langgraph-triage-agent/research.md` (depends on T004, T005, T006)
- [X] T008 Implementar `RuleBasedTriageClassifier` en `src/adapters/outbound/langgraph_triage_agent.py` adaptando `classify_incident_report` y fijando data-model.md `TriageResult.strategy` a `"heuristic"` (modo directo) o `"heuristic_fallback"` (modo respaldo) con data-model.md `TriageResult.similar_incident_ids`=`()` salvo IDs que el llamador del fallback quiera conservar; según `specs/005-langgraph-triage-agent/contracts/langgraph-triage-agent.md` (depends on T004, T005)

**Checkpoint**: Dominio aditivo listo, puerto declarado, servicio inyectable, reglas outbound disponibles. Aún no hay grafo LangGraph ni canales enriquecidos.

---

## Phase 3: User Story 1 - Entender el problema real aunque el texto esté parafraseado (Priority: P1) 🎯 MVP

**Goal**: Camino agéntico que clasifica (y registra) un outage 502 parafraseado como P0 / Backend-Core / `payments-gateway:http-502-outage` con data-model.md `TriageResult.strategy`=`langgraph_agent` cuando el agente completa

**Independent Test**: Escenarios BDD 1–2 — historial con outage 502 similar + reporte parafraseado (p. ej. INC-3102) vía triaje y vía alta; verificar severidad, equipo, clave y estrategia agéntica

### Tests for User Story 1 ⚠️

> **NOTE: Write these tests FIRST, ensure they FAIL before implementation**

- [X] T009 [US1] Escribir helpers offline en `tests/test_spec_005_triage_agent.py`: doble en memoria de `IncidentSemanticSearchPort` (patrón TF-coseno de `tests/test_week3_mcp_and_dedup_agent.py`) y LLM falso determinista inyectable en el agente; sin red ni Docker según `specs/005-langgraph-triage-agent/quickstart.md`
- [X] T010 [US1] Escribir `test_bdd_paraphrased_502_triage_langgraph_agent` en `tests/test_spec_005_triage_agent.py`: con historial similar 502, triaje del texto parafraseado → `P0`, `Backend-Core`, `payments-gateway:http-502-outage`, data-model.md `TriageResult.strategy`=`langgraph_agent`; según Escenario 1 US1 de `specs/005-langgraph-triage-agent/spec.md` (depends on T009)
- [X] T011 [US1] Escribir `test_bdd_paraphrased_502_create_same_classification` en `tests/test_spec_005_triage_agent.py`: alta del mismo caso → misma clasificación de negocio y data-model.md `CreationResult.triage_strategy`=`langgraph_agent`; según Escenario 2 US1 (depends on T009, T010: mismo archivo)

### Implementation for User Story 1

- [X] T012 [US1] Implementar `LangGraphTriageAgent` en `src/adapters/outbound/langgraph_triage_agent.py` con `StateGraph`: nodos `retrieve_similar_incidents`, `reason_triage` (`ChatGoogleGenerativeAI.with_structured_output` + prompt P0–P3 / equipos / componentes IncidentOps) y arista a éxito con data-model.md `TriageResult.strategy`=`langgraph_agent` y literales válidos de severidad/equipo; schema Pydantic solo en outbound; según `specs/005-langgraph-triage-agent/contracts/langgraph-triage-agent.md` y data-model.md sección Estado/transiciones (depends on T005, T008)
- [X] T013 [US1] Actualizar `create_incident_service` en `src/adapters/outbound/factory.py` para inyectar `LangGraphTriageAgent` cuando exista `GEMINI_API_KEY` (strip no vacío) y `RuleBasedTriageClassifier` cuando falte, sin hardcodear secretos; pasar `semantic_store` existente (puede ser `None` en SQLite); según `specs/005-langgraph-triage-agent/contracts/langgraph-triage-agent.md` (depends on T007, T008, T012)
- [X] T014 [US1] Asegurar que `IncidentService` con clasificador agéntico (dobles en test) cumple T010/T011 vía `triage_incident` y `create_incident` en `src/application/services.py` sin reimplementar reglas en aplicación (depends on T007, T012, T013)

**Checkpoint**: Con dobles, el outage parafraseado se clasifica y registra como el canónico 502 con `langgraph_agent`.

---

## Phase 4: User Story 2 - Usar incidentes pasados parecidos como contexto (Priority: P1)

**Goal**: Antes de clasificar, recuperar hasta 3 similares (abiertos y resueltos, similitud ≥ 0.45), exponerlos en data-model.md `TriageResult.similar_incident_ids`, continuar si la búsqueda está vacía/falla, y preservar invariantes «hoy»≠P0 e IDOR P0/Security-IAM

**Independent Test**: Escenario BDD 3 (+ asserts de similares / búsqueda vacía / INC-1007 en el mismo archivo de tests)

### Tests for User Story 2 ⚠️

- [X] T015 [US2] Escribir `test_bdd_account_lock_hoy_not_p0` en `tests/test_spec_005_triage_agent.py`: reporte tipo INC-1002 con «hoy» → `P2`, `Security-IAM`, no `P0`; según Escenario US2.3 de `specs/005-langgraph-triage-agent/spec.md` (depends on T009)
- [X] T016 [P] [US2] Ampliar asserts en `tests/test_spec_005_triage_agent.py` (o tests auxiliares en el mismo archivo): con historial similar → `len(similar_incident_ids) <= 3` y no vacío cuando score ≥ 0.45; con búsqueda vacía/fallida el camino agéntico no aborta y data-model.md `TriageResult.similar_incident_ids` puede ser `()`; exposición entre orgs (INC-1007) → `P0` / `Security-IAM`; citar data-model.md `TriageResult.similar_incident_ids` y reglas de SimilarIncidentMatch (tope 3, umbral 0.45, `only_open=False`) (depends on T009)

### Implementation for User Story 2

- [X] T017 [US2] Completar nodo `retrieve_similar_incidents` en `src/adapters/outbound/langgraph_triage_agent.py`: `search_similar(..., limit=3, only_open=False, min_similarity=0.45, exclude_incident_id=...)`; store `None` / vacío / excepción → lista vacía y continúa; proyectar IDs en data-model.md `TriageResult.similar_incident_ids`; sin playbooks; según `specs/005-langgraph-triage-agent/contracts/langgraph-triage-agent.md` y data-model.md sección SimilarIncidentMatch (depends on T012)
- [X] T018 [US2] Incluir snippets de similares en el prompt de `reason_triage` en `src/adapters/outbound/langgraph_triage_agent.py` solo como contexto histórico (no playbooks), de modo que T010/T015/T016 pasen con el LLM falso; según FR-003/FR-004 de `specs/005-langgraph-triage-agent/spec.md` (depends on T017)

**Checkpoint**: La memoria semántica alimenta la clasificación; IDs visibles; vacíos no tumba el camino; invariantes Spec 001 intactos.

---

## Phase 5: User Story 3 - Nunca dejar de responder si falla el servicio de IA (Priority: P1)

**Goal**: Ante error/timeout/literales inválidos del agente, invocar respaldo determinista con data-model.md `TriageResult.strategy`=`heuristic_fallback` (y data-model.md `CreationResult.triage_strategy` en alta) sin fallar la operación de negocio

**Independent Test**: Escenario BDD 4 — forzar fallo del LLM falso; triaje y alta de outage 502 válidos → clasificación canónica + `heuristic_fallback`

### Tests for User Story 3 ⚠️

- [X] T019 [US3] Escribir `test_bdd_llm_failure_heuristic_fallback` en `tests/test_spec_005_triage_agent.py`: LLM que lanza error o devuelve severidad/equipo inválidos; triaje y create de reporte 502 válido → `P0`, `Backend-Core`, `payments-gateway:http-502-outage`, data-model.md `TriageResult.strategy` / data-model.md `CreationResult.triage_strategy`=`heuristic_fallback`; sin red; según Escenarios US3 de `specs/005-langgraph-triage-agent/spec.md` (depends on T009)

### Implementation for User Story 3

- [X] T020 [US3] Añadir nodo `fallback_rule_based` y aristas condicionales en `src/adapters/outbound/langgraph_triage_agent.py`: tras fallo/timeout/literales fuera de `SeverityLevel`/`TeamName` → `RuleBasedTriageClassifier` modo respaldo con data-model.md `TriageResult.strategy`=`heuristic_fallback`; éxito agéntico conserva `langgraph_agent`; según `specs/005-langgraph-triage-agent/contracts/langgraph-triage-agent.md` y data-model.md sección Estado/transiciones (depends on T008, T012)
- [X] T021 [US3] Confirmar en `src/adapters/outbound/factory.py` que sin `GEMINI_API_KEY` se inyecta solo `RuleBasedTriageClassifier` con data-model.md `TriageResult.strategy`=`heuristic` (reglas directas, distinto de `heuristic_fallback`) y que el camino con clave + fallo runtime cubre T019; según `specs/005-langgraph-triage-agent/research.md` §5 (depends on T013, T020)

**Checkpoint**: El canal nunca queda mudo ante fallo de IA; `heuristic` vs `heuristic_fallback` no se colapsan.

---

## Phase 6: User Story 4 - Misma clasificación en todos los canales de producto (Priority: P2)

**Goal**: REST, CLI y MCP exponen los mismos observables (`strategy` / `triage_strategy`, `similar_incident_ids`) y delegan en el mismo `IncidentService` de fábrica (no staticmethod)

**Independent Test**: Escenario BDD 5 — paridad REST / CLI / MCP sobre el mismo servicio con dobles

### Tests for User Story 4 ⚠️

- [X] T022 [US4] Escribir `test_bdd_rest_cli_mcp_parity` en `tests/test_spec_005_triage_agent.py`: mismo reporte/contexto; comparar severidad, equipo, clave, estrategia y `similar_incident_ids` entre `TestClient`, `CliRunner` y llamadas directas a `mcp_server.triage_incident` / `create_incident` tras `configure_service`; según US4 y `specs/005-langgraph-triage-agent/contracts/mcp-triage-create.md` (depends on T009)

### Implementation for User Story 4

- [X] T023 [P] [US4] Extender `TriageResponse` y `IncidentCreatedResponse` en `src/adapters/inbound/api/schemas.py` con `strategy` (triaje), `triage_strategy` (alta) y `similar_incident_ids: list[str]` (defaults seguros) según `specs/005-langgraph-triage-agent/contracts/triage-result-enrichment.md`, `http-post-triage.md` y `http-post-create.md`; citar data-model.md `TriageResult.strategy`, data-model.md `TriageResult.similar_incident_ids`, data-model.md `CreationResult.triage_strategy`, data-model.md `CreationResult.similar_incident_ids`
- [X] T024 [P] [US4] Actualizar `POST /api/v1/incidents/triage` en `src/adapters/inbound/api/app.py` para usar `service.triage_incident` (instancia de fábrica, no staticmethod) y serializar campos enriquecidos según `specs/005-langgraph-triage-agent/contracts/http-post-triage.md` (depends on T007, T023)
- [X] T025 [P] [US4] Actualizar `POST /api/v1/incidents` en `src/adapters/inbound/api/app.py` para mapear data-model.md `CreationResult.triage_strategy` y data-model.md `CreationResult.similar_incident_ids` al schema según `specs/005-langgraph-triage-agent/contracts/http-post-create.md` (depends on T006, T023)
- [X] T026 [P] [US4] Actualizar comando `triage` (y `create` si hace falta el mapeo) en `src/adapters/inbound/cli.py` para usar `create_incident_service()` y emitir JSON con `strategy` / `triage_strategy` y `similar_incident_ids` según `specs/005-langgraph-triage-agent/contracts/cli-triage-create.md` (depends on T007, T013, T023)
- [X] T027 [US4] Actualizar `triage_incident` y `create_incident` en `src/adapters/inbound/mcp_server.py` para delegar en `_service` (no staticmethod) y enriquecer docstrings con catálogo de estrategia, memoria semántica y fallback determinista según `specs/005-langgraph-triage-agent/contracts/mcp-triage-create.md` (depends on T007, T023, T024)

**Checkpoint**: Los tres canales comparten resultado de negocio para el mismo contexto.

---

## Phase 7: Polish & Cross-Cutting Concerns

**Purpose**: Gates del quickstart, regresión y mapa de agentes

- [X] T028 [P] Actualizar la fila/comandos H005 en `AGENTS.md` (triaje agéntico, `GEMINI_API_KEY`, pytest `tests/test_spec_005_triage_agent.py`) sin reinventar requisitos ni reabrir ADR-002
- [X] T029 Ejecutar validación de `specs/005-langgraph-triage-agent/quickstart.md`: `uv run ruff check src/`, `uv run python -m src.domain.triage_rules`, `uv run python -m src.domain.sla_calculator`, `uv run pytest -v tests/test_spec_005_triage_agent.py`, `uv run pytest -v` (cinco `test_bdd_*` H005 + regresión H001–H004 / Semana 3 en verde). Smoke Gemini real es opcional y no es gate

---

## Dependencies & Execution Order

### Phase Dependencies

- **Setup (Phase 1)**: sin dependencias
- **Foundational (Phase 2)**: depende de Setup y bloquea todas las historias
- **User Stories (Phase 3–6)**: dependen de Foundational; orden recomendado US1 → US2 → US3 → US4 (el grafo se completa incrementalmente en el mismo módulo outbound)
- **Polish (Phase 7)**: depende de US1–US4

### User Story Dependencies

- **User Story 1 (P1)**: tras Phase 2. MVP. Introduce `LangGraphTriageAgent` + fábrica. No requiere schemas inbound completos (tests pueden ir al servicio + dobles)
- **User Story 2 (P1)**: depende del grafo de US1 (T012); completa retrieve + prompt con similares
- **User Story 3 (P1)**: depende del grafo de US1 y de `RuleBasedTriageClassifier` (T008); añade fallback condicional
- **User Story 4 (P2)**: depende del servicio inyectable (T007) y se beneficia de US1–US3 para paridad con estrategia/similares reales; schemas/canales pueden paralelizarse entre sí

### Within Each User Story

- El test de la historia se escribe primero y falla antes de implementar
- Outbound/agente antes de enriquecer inbound (salvo US4, que es inbound)
- Nodos del grafo: retrieve/reason antes de fallback condicional
- HTTP/CLI/schemas marcados `[P]` pueden ir en paralelo tras el schema base

### Parallel Opportunities

- Phase 1: T001 ∥ T002 ∥ T003
- Phase 2: T004 ∥ T005; luego T006; T007 tras T004–T006; T008 ∥ T006 tras T004/T005
- US1: T009 → T010 → T011 (mismo archivo); T012 → T013 → T014
- US2: T015 ∥ T016 tras T009; T017 → T018
- US3: T019 luego T020 → T021
- US4: T022; T023 luego T024 ∥ T025 ∥ T026; T027 tras schemas
- Polish: T028 ∥ preparación; T029 al final

---

## Parallel Example: User Story 1

```bash
# Tras Phase 2 y helpers T009:
Task: "test_bdd_paraphrased_502_triage_langgraph_agent en tests/test_spec_005_triage_agent.py"
# Luego (mismo archivo):
Task: "test_bdd_paraphrased_502_create_same_classification en tests/test_spec_005_triage_agent.py"

# Implementación secuencial en outbound/fábrica:
Task: "LangGraphTriageAgent en src/adapters/outbound/langgraph_triage_agent.py"
Task: "create_incident_service cablea agente vs reglas en src/adapters/outbound/factory.py"
```

## Parallel Example: User Story 4

```bash
# Tras T023 (schemas):
Task: "POST triage usa service instancia en src/adapters/inbound/api/app.py"
Task: "POST create mapea triage_strategy en src/adapters/inbound/api/app.py"
Task: "CLI triage/create vía create_incident_service en src/adapters/inbound/cli.py"
```

---

## Implementation Strategy

### MVP First (User Story 1 Only)

1. Completar Phase 1: Setup
2. Completar Phase 2: Foundational (CRITICAL)
3. Completar Phase 3: User Story 1 (agente + fábrica + BDD 1–2)
4. **STOP and VALIDATE**: outage parafraseado clasifica/registra con `langgraph_agent`
5. Demo de laboratorio si aplica

### Incremental Delivery

1. Setup + Foundational → puerto y reglas outbound listos
2. US1 → comprensión contextual del 502 parafraseado (MVP)
3. US2 → memoria semántica observable + invariantes
4. US3 → disponibilidad con `heuristic_fallback`
5. US4 → paridad REST/CLI/MCP
6. Polish → gates quickstart + regresión

### Parallel Team Strategy

Con varios desarrolladores tras Phase 2:

1. Dev A: US1 (grafo + fábrica)
2. Dev B: puede preparar dobles/helpers de test (T009) y esqueleto US4 schemas (T023) en archivos distintos
3. Tras US1: Dev A continúa US2/US3 en `langgraph_triage_agent.py`; Dev B cierra US4 inbound
4. Integrar en T029

---

## Notes

- [P] = archivos distintos, sin depender de tareas incompletas del mismo archivo
- Tests AI MUST ser offline (dobles); no gate de Gemini/Docker
- Citar data-model.md `Entity.field` en tareas que tocan campos acotados (ya aplicado arriba)
- `heuristic` (sin clave / reglas directas) ≠ `heuristic_fallback` (respaldo post-agente)
- Inbound no importa `langgraph_triage_agent`; solo la fábrica
- Commit tras cada tarea o grupo lógico; no mezclar refactor ajeno a H005
