# Contract: CLI `triage` y `create`

**Feature**: H005  
**Adapter**: Typer (`src/adapters/inbound/cli.py`)  
**Use case**: `create_incident_service()` → `triage_incident` / `create_incident`

## `triage`

```bash
uv run python -m src.adapters.inbound.cli triage --incident-id INC-... --raw-text "..."
```

- Exit `0`: JSON por stdout con la misma forma que `TriageResponse` (incluye `strategy`, `similar_incident_ids`).
- Exit `1`: validación; mensaje en stderr.

Debe construir el servicio vía fábrica (no método estático) para respetar el clasificador inyectado.

## `create`

```bash
uv run python -m src.adapters.inbound.cli create --title "..." --raw-text "..." [--incident-id ...]
```

- Exit `0`: JSON con forma de `IncidentCreatedResponse` (incluye `triage_strategy`, `similar_incident_ids`).
- Exit `1`: validación, conflicto de id o almacén no disponible (comportamiento H003/H004).

## Paridad

Para la misma entrada y el mismo contexto (historial + disponibilidad de IA), el JSON de negocio coincide con HTTP y MCP en severidad, equipo, clave, estrategia y similares.
