# Contract: MCP `triage_incident` y `create_incident`

**Feature**: H005  
**Adapter**: `src/adapters/inbound/mcp_server.py`  
**Use case**: `_service.triage_incident` / `_service.create_incident`  
**Test hook**: `configure_service(service)` para inyección en BDD

## `triage_incident`

- Invoca **`_service.triage_incident`** (no el antiguo estático).
- Retorno: dict JSON-compatible con `strategy` y `similar_incident_ids` además de los campos H001.
- Docstring MUST documentar:
  - Campos de salida nuevos y catálogo `heuristic` | `langgraph_agent` | `heuristic_fallback`.
  - Rol de la memoria semántica (hasta 3 similares, umbral 0.45, sin playbooks).
  - Fallback determinista ante falta de clave, error/timeout o literales inválidos.

## `create_incident`

- Retorno alineado a `IncidentCreatedResponse` con `triage_strategy` y `similar_incident_ids`.
- Docstring MUST documentar los mismos puntos de estrategia, memoria semántica y fallback, más el efecto de persistencia.

## Errores

Sin cambio de semántica: `ValidationError`, `IncidentAlreadyExistsError`, `PersistenceUnavailableError` según el caso.

## Paridad

El escenario BDD 5 compara el payload MCP con REST/CLI sobre el mismo `IncidentService` configurado con dobles.
