# Contract: `POST /api/v1/incidents/triage`

**Feature**: H005  
**Adapter**: FastAPI inbound  
**Use case**: `IncidentService.triage_incident` (instancia del servicio de fábrica)

## Request

```json
{
  "incident_id": "INC-3102",
  "raw_text": "..."
}
```

## Success — `200 OK`

Cuerpo alineado con `TriageResponse` / `TriageResult`, **incluyendo**:

```json
{
  "incident_id": "INC-3102",
  "severity": "P0",
  "component": "payments-gateway",
  "rationale": "...",
  "recommended_team": "Backend-Core",
  "duplicate_group_key": "payments-gateway:http-502-outage",
  "consistency_ratio": 1.0,
  "strategy": "langgraph_agent",
  "similar_incident_ids": ["INC-3101"]
}
```

`strategy` y `similar_incident_ids` siempre presentes (defaults `heuristic` / `[]` en camino solo-reglas).

## Validation — `422`

`incident_id` o `raw_text` vacíos / solo espacios. Sin clasificación inventada.

## Wiring

- Usa el `IncidentService` creado en `create_app()` (mismo que create/summary/…).
- **No** llamar `IncidentService.triage_incident` como método estático.
