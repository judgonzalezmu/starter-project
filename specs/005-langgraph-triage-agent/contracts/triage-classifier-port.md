# Contract: `TriageClassifierPort`

**Feature**: H005  
**Layer**: Application (`src/application/ports.py`)  
**Consumers**: `IncidentService.triage_incident`, `IncidentService.create_incident`  
**Implementors**: outbound `RuleBasedTriageClassifier`, `LangGraphTriageAgent` (y dobles de prueba)

## Signature

```python
def classify(self, incident_id: str, raw_text: str) -> TriageResult: ...
```

## Preconditions

- El servicio de aplicación ya aplicó `.strip()` y rechazó vacíos (`ValidationError`).
- El adaptador **no** revalida vacíos como regla de producto distinta; puede asumir texto no vacío.

## Postconditions

- Devuelve un `TriageResult` con severidad, componente, rationale, equipo canónico, `duplicate_group_key`, `consistency_ratio`, `strategy` y `similar_incident_ids`.
- `strategy` ∈ {`heuristic`, `langgraph_agent`, `heuristic_fallback`}.
- `len(similar_incident_ids) <= 3`.
- Nunca propaga un fallo de proveedor LLM hacia el caller sin haber intentado el fallback determinista (implementaciones agénticas).
- No persiste incidentes; no abre sockets de base de datos por sí mismo (puede consultar `IncidentSemanticSearchPort`).

## Non-goals

- No calcula SLA.
- No detecta duplicados abiertos (eso sigue en `DuplicateDetectorPort` / repo).
- No vive en inbound ni en dominio como clase AI.
