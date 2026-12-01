# Contract: adaptador outbound de triaje agéntico

**Feature**: H005  
**Module**: `src/adapters/outbound/langgraph_triage_agent.py`  
**Factory**: `src/adapters/outbound/factory.py` → `create_incident_service()`  
**Port**: [triage-classifier-port.md](./triage-classifier-port.md)

## `RuleBasedTriageClassifier`

- Implementa `TriageClassifierPort`.
- Delega en `src.domain.triage_rules.classify_incident_report`.
- `strategy="heuristic"` en uso directo; `strategy="heuristic_fallback"` cuando se invoca como respaldo del grafo.
- No importa FastAPI/Typer; no llama al LLM.

## `LangGraphTriageAgent`

- Implementa `TriageClassifierPort`.
- `StateGraph` con nodos:
  1. `retrieve_similar_incidents` — `IncidentSemanticSearchPort.search_similar(..., limit=3, only_open=False, min_similarity=0.45)`. Store ausente / vacío / excepción → continúa sin abortar.
  2. `reason_triage` — `ChatGoogleGenerativeAI.with_structured_output(...)`; prompt con severidades P0–P3, equipos y componentes IncidentOps; contexto de similares (sin playbooks).
  3. `fallback_rule_based` — reglas con `strategy="heuristic_fallback"`.
- Condicionales: literales válidos → `strategy="langgraph_agent"` + ids recuperados; en caso contrario → fallback.
- Schema estructurado del LLM: Pydantic **solo en outbound**, mapeado a `TriageResult` de dominio.

## Cableado de fábrica

| `GEMINI_API_KEY` | Clasificador inyectado |
| :--- | :--- |
| Presente (no vacío tras strip) | `LangGraphTriageAgent` |
| Ausente / vacío | `RuleBasedTriageClassifier` (`heuristic`) |

El store semántico sigue la política H004/Semana 3 (pgvector cuando PostgreSQL+Gemini). Con Gemini y sin store, el agente clasifica con recuperación vacía.

## Fronteras

- Inbound **no** importa este módulo (ban Ruff).
- Dominio / aplicación **no** importan LangGraph ni `langchain_google_genai`.
- Secretos solo desde entorno.
