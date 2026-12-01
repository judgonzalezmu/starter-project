# Contract: `POST /api/v1/incidents`

**Feature**: H005 (enriquecimiento sobre H003)  
**Adapter**: FastAPI inbound  
**Use case**: `IncidentService.create_incident`

## Success — `201 Created`

Además de los campos H003, el cuerpo **debe** incluir:

| Campo | Tipo JSON | Notas |
| :--- | :--- | :--- |
| `triage_strategy` | string | Mismos literales que `strategy` de triaje |
| `similar_incident_ids` | array of string | ≤ 3; puede ser `[]` |

Ejemplo (fragmento):

```json
{
  "incident_id": "INC-3102",
  "severity": "P0",
  "recommended_team": "Backend-Core",
  "duplicate_group_key": "payments-gateway:http-502-outage",
  "triage_strategy": "langgraph_agent",
  "similar_incident_ids": ["INC-3101"],
  "is_duplicate": false,
  "duplicate_of": []
}
```

## Errores existentes (sin cambio de código)

| Caso | Status |
| :--- | :--- |
| Validación de entrada | `422` |
| Id ya existe | `409` |
| Almacén caído | `503` |

## Clasificación

La severidad/equipo/clave provienen del mismo `TriageClassifierPort` que el triaje directo. Un fallo de IA no convierte el alta en error de negocio si el fallback produce clasificación válida (`triage_strategy="heuristic_fallback"`).
