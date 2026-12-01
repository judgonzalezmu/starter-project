# Implementation Plan: Triaje agéntico con respaldo determinista (H005)

**Branch**: `005-langgraph-triage-agent` | **Date**: 2026-11-30 | **Spec**: [spec.md](./spec.md)

**Input**: Feature specification from `/specs/005-langgraph-triage-agent/spec.md`, más ADR-005, `.specify/memory/constitution.md` v1.2.0 y skill `hexagonal-architecture`. Instrucciones de planificación: extender `TriageResult`, puerto `TriageClassifierPort`, adaptadores outbound `RuleBasedTriageClassifier` / `LangGraphTriageAgent`, cableado por `GEMINI_API_KEY`, enriquecimiento REST/CLI/MCP y BDD offline en `tests/test_spec_005_triage_agent.py`.

**Note**: This template is filled in by the `/speckit-plan` command; its definition describes the execution workflow.

## Summary

Cuando llega un reporte (triaje directo o alta), `IncidentService` clasifica a través de `TriageClassifierPort`. Con `GEMINI_API_KEY`, la fábrica inyecta `LangGraphTriageAgent`: recupera hasta 3 similares (`min_similarity=0.45`, abiertos y resueltos) vía `IncidentSemanticSearchPort`, razona con `ChatGoogleGenerativeAI` + salida estructurada y, si falla o produce literales inválidos, cae a reglas de dominio con `strategy="heuristic_fallback"`. Sin clave, `RuleBasedTriageClassifier` adapta `classify_incident_report` con `strategy="heuristic"`. El dominio solo gana campos aditivos en `TriageResult` (`strategy`, `similar_incident_ids`); no importa LangGraph ni LLM SDKs. REST, CLI y MCP exponen los mismos observables (`strategy` en triaje; `triage_strategy` en creación) y las pruebas H005 corren 100 % offline con dobles.

## Technical Context

**Language/Version**: Python ≥ 3.10 (`requires-python` en `pyproject.toml`), gestionado con `uv`.

**Primary Dependencies**: FastAPI, Pydantic v2 y Typer solo en inbound; `mcp[cli]` en inbound MCP. Dominio/aplicación: stdlib. Outbound de triaje: `langgraph` y `langchain-google-genai` (ya en `pyproject.toml` / `uv.lock`). Persistencia y semántica existentes: `sqlite3`, `psycopg[binary]`, `pgvector`. Calidad: pytest, httpx, Ruff. Sin dependencias nuevas.

**Storage**: Sin cambio de topología (ADR-004). El agente **reutiliza** `IncidentSemanticSearchPort` (pgvector en PostgreSQL+Gemini; en pruebas un doble en memoria). SQLite sin store: recuperación vacía, el grafo continúa con el texto.

**Testing**: `uv run pytest -v`. Aceptación H005 en `tests/test_spec_005_triage_agent.py` (5 escenarios BDD, dobles de búsqueda + LLM falso, sin red ni Docker; paridad directa sobre `mcp_server.py`). Regresión H001–H004 y práctica Semana 3 en verde. Campos nuevos aditivos / defaults seguros. Frontera: `uv run ruff check src/`.

**Target Platform**: Proceso local de laboratorio (Windows/Linux); runtime Docker H004 opcional y fuera del gate de este hito.

**Project Type**: Backend hexagonal (dominio + aplicación + inbound REST/CLI/MCP + outbound persistencia/semántica/AI).

**Performance Goals**: Sin SLO de throughput. Timeout LLM alineado al patrón del detector de duplicados (~30 s) en el camino agéntico; el fallback no espera al proveedor si no hay clave.

**Constraints**: Dirección adapters → application → domain (ADR-003 / constitución I–II). Dominio sin FastAPI/Typer/Pydantic transport, SQL drivers, LangGraph, LLM SDKs ni MCP. Aplicación sin adapters ni SDKs AI. Clasificadores AI solo en `src/adapters/outbound/`, implementando `TriageClassifierPort`, con fallback determinista a `classify_incident_report`. Inbound no importa `langgraph_triage_agent` (ban Ruff ya presente). Catálogo cerrado de `strategy`: `heuristic` | `langgraph_agent` | `heuristic_fallback`. No reabrir ADR-002 ni consenso de triaje Spec 001. Compatibilidad hacia atrás obligatoria (FR-013). Secretos solo por entorno (`GEMINI_API_KEY`); nunca hardcodeados. Auth, playbooks, batch y rediseño UI fuera de alcance.

**Scale/Scope**: Un puerto nuevo, dos implementaciones outbound de clasificador, extensión aditiva de `TriageResult` / `CreationResult` / schemas, cableado en fábrica, paridad en tres canales, cinco escenarios BDD offline.

## Constitution Check

*GATE: Must pass before Phase 0 research. Re-check after Phase 1 design.*

Fuente: `.specify/memory/constitution.md` v1.2.0, ADR-005 (Opción B) y skill `hexagonal-architecture`. Evaluación previa a la investigación: **PASS**. Ninguna puerta obliga a `NEEDS CLARIFICATION` ni a justificar violación.

| Puerta | Resultado | Cómo se cumple en este diseño |
| :--- | :--- | :--- |
| I. Núcleo determinista | PASS | `classify_incident_report` permanece en dominio como baseline/fallback. `TriageResult` solo añade defaults aditivos. Sin imports LLM/LangGraph/MCP en `src/domain/`. |
| II. Hexagonal (ADR-003/005) | PASS | `TriageClassifierPort` en `ports.py`; `IncidentService` orquesta; `LangGraphTriageAgent` y `RuleBasedTriageClassifier` solo outbound; inbound delega al servicio de fábrica. |
| III. Gobierno y calidad | PASS | Stack autorizado; tests AI 100 % offline con dobles; Ruff TID; BDD + pytest; secretos por entorno. |
| Invariantes de dominio | PASS | Severidades, equipos, «hoy»≠P0, outage 502, exposición P0/Security-IAM y claves canónicas intactos. Fallback ADR-005 preservado. |
| Skill hexagonal | PASS | Bans existentes de LangGraph/LLM en dominio/aplicación/inbound; ban inbound de `langgraph_triage_agent` ya declarado; fábrica único cableado. |

El encabezado de ADR-005 sigue en Estado Propuesto; la constitución 1.2.0 ya adopta la gobernanza. Este plan no reescribe el ADR. El diagrama del ADR sitúa «RuleBasedTriageClassifier» junto al dominio; el plan (y la constitución) lo materializan como **adaptador outbound** que envuelve la función pura de dominio — misma política, frontera correcta.

## Project Structure

### Documentation (this feature)

```text
specs/005-langgraph-triage-agent/
├── plan.md              # This file (/speckit-plan command output)
├── research.md          # Phase 0 output
├── data-model.md        # Phase 1 output
├── quickstart.md        # Phase 1 output
├── contracts/           # Phase 1 output
│   ├── triage-classifier-port.md
│   ├── triage-result-enrichment.md
│   ├── http-post-triage.md
│   ├── http-post-create.md
│   ├── cli-triage-create.md
│   ├── mcp-triage-create.md
│   └── langgraph-triage-agent.md
├── checklists/
│   └── requirements.md
└── tasks.md             # Phase 2 (/speckit-tasks — NOT created by /speckit-plan)
```

### Source Code (repository root)

```text
src/
├── domain/
│   ├── models.py                 # TriageResult += strategy, similar_incident_ids (defaults)
│   ├── triage_rules.py           # classify_incident_report intacto (fallback)
│   └── ruff.toml                 # bans LLM/LangGraph/MCP ya presentes
├── application/
│   ├── ports.py                  # + TriageClassifierPort
│   ├── services.py               # inject triage_classifier; triage instance method; create usa puerto
│   └── ruff.toml
├── adapters/
│   ├── inbound/
│   │   ├── api/schemas.py        # TriageResponse.strategy; IncidentCreatedResponse.triage_strategy + similar_incident_ids
│   │   ├── api/app.py            # triage vía service de fábrica (no staticmethod)
│   │   ├── cli.py                # idem
│   │   ├── mcp_server.py         # _service.triage_incident; docstrings enriquecidos
│   │   └── ruff.toml             # ban langgraph_triage_agent ya presente
│   └── outbound/
│       ├── langgraph_triage_agent.py   # RuleBasedTriageClassifier + LangGraphTriageAgent
│       └── factory.py                  # GEMINI_API_KEY → agente; else reglas
tests/
└── test_spec_005_triage_agent.py       # 5 BDD offline + paridad MCP
```

**Structure Decision**: Se mantiene el layout hexagonal. H005 añade el puerto de clasificación, un módulo outbound de triaje agéntico y campos aditivos de producto. No hay frontend ni paquete nuevo. `langgraph` / `langchain-google-genai` ya están en el manifiesto. `tasks.md` queda para `/speckit-tasks`.

Orden de construcción: modelo + puerto → `IncidentService` (inyección + instance triage) → `RuleBasedTriageClassifier` → `LangGraphTriageAgent` (grafo + fallback) → fábrica → schemas/REST/CLI/MCP → `tests/test_spec_005_triage_agent.py` → Ruff + regresión.

## Complexity Tracking

> **Fill ONLY if Constitution Check has violations that must be justified**

No hay violaciones. Esta sección no aplica.

## Phase 0 — Research

Artefacto: [research.md](./research.md).

Decisiones cerradas allí (ninguna queda en `NEEDS CLARIFICATION`):

- Extensión aditiva de `TriageResult` y de `CreationResult` (`triage_strategy` en alta).
- `TriageClassifierPort.classify` → `TriageResult`; `triage_incident` deja de ser estático.
- `RuleBasedTriageClassifier` en outbound (no en dominio); modos `heuristic` vs `heuristic_fallback`.
- Grafo LangGraph: `retrieve_similar_incidents` → `reason_triage` → condicional a `fallback_rule_based`.
- Recuperación: `limit=3`, `min_similarity=0.45`, `only_open=False`; fallo/vacío no aborta.
- Fábrica: `GEMINI_API_KEY` presente → `LangGraphTriageAgent`; ausente → `RuleBasedTriageClassifier`.
- Cinco escenarios BDD offline con dobles (semántica + LLM) y paridad MCP.

## Phase 1 — Design & Contracts

| Artefacto | Rol |
| :--- | :--- |
| [data-model.md](./data-model.md) | `TriageResult`, `CreationResult`, catálogo `strategy`, similares |
| [contracts/triage-classifier-port.md](./contracts/triage-classifier-port.md) | Puerto de aplicación |
| [contracts/triage-result-enrichment.md](./contracts/triage-result-enrichment.md) | Campos aditivos y compatibilidad |
| [contracts/http-post-triage.md](./contracts/http-post-triage.md) | `POST .../triage` enriquecido |
| [contracts/http-post-create.md](./contracts/http-post-create.md) | `POST /api/v1/incidents` + `triage_strategy` |
| [contracts/cli-triage-create.md](./contracts/cli-triage-create.md) | Paridad CLI |
| [contracts/mcp-triage-create.md](./contracts/mcp-triage-create.md) | Herramientas MCP + docstrings |
| [contracts/langgraph-triage-agent.md](./contracts/langgraph-triage-agent.md) | Grafo, fallback, cableado fábrica |
| [quickstart.md](./quickstart.md) | Gates offline y smoke opcional con Gemini |

### Constitution Check (post-design)

Revisión después de `research.md`, `data-model.md`, `contracts/` y `quickstart.md`: **PASS**.

- Dominio sigue libre de SDKs AI; `classify_incident_report` es el único motor determinista.
- Aplicación solo conoce el puerto; no importa `src.adapters`.
- Outbound concentra LangGraph/LLM y garantiza fallback con `heuristic_fallback`.
- Inbound solo serializa / documenta; REST, CLI y MCP llaman al mismo `IncidentService`.
- Pruebas H005 obligan dobles offline; no hay gate de red ni Docker para el agente.
- Campos nuevos son aditivos; suites previas no dependen de su ausencia.
