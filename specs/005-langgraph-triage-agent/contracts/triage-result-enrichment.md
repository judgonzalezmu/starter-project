# Contract: enriquecimiento de resultado de triaje

**Feature**: H005  
**Domain type**: `TriageResult`  
**Transport**: JSON en REST / CLI stdout / MCP tool result

## Campos aditivos

| Dominio | JSON triaje | JSON alta | Default |
| :--- | :--- | :--- | :--- |
| `strategy: str` | `strategy` | `triage_strategy` | `"heuristic"` |
| `similar_incident_ids: tuple[str, ...]` | `similar_incident_ids` (array) | `similar_incident_ids` (array) | `[]` |

## Compatibilidad

- Clientes y pruebas que solo leen campos H001–H003 siguen válidos.
- Construcciones de `TriageResult` existentes sin los nuevos kwargs usan defaults.
- No se eliminan ni renombran campos previos.

## Semántica de `strategy` / `triage_strategy`

Ver [data-model.md](../data-model.md). El valor en alta es copia del `strategy` del `TriageResult` usado al registrar.
