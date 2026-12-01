# Data Model: H005 Triaje agéntico con respaldo determinista

**Feature**: `005-langgraph-triage-agent`  
**Date**: 2026-11-30  
**Spec**: [spec.md](./spec.md) · **Research**: [research.md](./research.md)

H005 no añade tablas ni cambia el esquema físico de ADR-004. Extiende el resultado de clasificación en dominio y la vista de alta en aplicación. El historial similar se reutiliza vía `SimilarIncidentMatch` / `IncidentSemanticSearchPort`.

## 1. TriageResult (dominio) — extensión aditiva

`src/domain/models.py`. Frozen dataclass. Campos previos intactos.

| Campo | Tipo | Default | Regla |
| :--- | :--- | :--- | :--- |
| `incident_id` | `str` | — | Id lógico del reporte |
| `severity` | `SeverityLevel` | — | `P0`–`P3` |
| `component` | `str` | — | Componente afectado |
| `rationale` | `str` | — | Justificación |
| `recommended_team` | `TeamName` | — | Solo equipos canónicos |
| `duplicate_group_key` | `str` | — | Clave canónica de dominio |
| `consistency_ratio` | `float` | `1.0` | Sin cambio |
| `strategy` | `str` | `"heuristic"` | Catálogo cerrado (abajo) |
| `similar_incident_ids` | `tuple[str, ...]` | `()` | Hasta 3 IDs de referencia; puede estar vacío |

### Catálogo `strategy`

| Valor | Significado |
| :--- | :--- |
| `heuristic` | Clasificador por reglas usado de forma directa (sin intento agéntico / default de contrato) |
| `langgraph_agent` | Camino agéntico completó con literales válidos |
| `heuristic_fallback` | Respaldo determinista tras fallo, timeout o literales inválidos del agente |

Validación de negocio (invariantes existentes):

- Bloqueo individual con «hoy» → `P2` / `Security-IAM` (nunca P0 solo por «hoy»).
- Outage pasarela HTTP 502 que impide cobros → `P0` / `Backend-Core` / `payments-gateway:http-502-outage`.
- Exposición entre organizaciones → `P0` / `Security-IAM`.

## 2. CreationResult (aplicación) — campos de clasificación enriquecidos

Vista de `IncidentService.create_incident` (no Pydantic). Conserva campos H003 y añade:

| Campo | Tipo | Origen |
| :--- | :--- | :--- |
| `triage_strategy` | `str` | `TriageResult.strategy` |
| `similar_incident_ids` | `tuple[str, ...]` | `TriageResult.similar_incident_ids` |

El resto (`severity`, `component`, `rationale`, `recommended_team`, `duplicate_group_key`, `consistency_ratio`, duplicados, etc.) no cambia de semántica.

## 3. SimilarIncidentMatch (dominio) — sin cambio de forma

Ya existe. El camino agéntico consume hasta 3 matches con `similarity_score >= 0.45` (abiertos o resueltos) y proyecta solo los `incident_id` en `similar_incident_ids`.

| Uso | Regla |
| :--- | :--- |
| Tope | 3 |
| Umbral | `min_similarity=0.45` |
| Alcance | `only_open=False` (historial completo registrado) |
| Playbooks | No se usan |
| Fallo / vacío | Lista vacía; la clasificación continúa |

## 4. TriageClassifierPort (aplicación) — contrato, no entidad persistida

Protocolo secundario. No se serializa ni se guarda.

Entrada: `incident_id: str`, `raw_text: str` (ya validados/strip por el servicio).  
Salida: `TriageResult` completo (incluidos `strategy` y `similar_incident_ids`).

Implementaciones:

- `RuleBasedTriageClassifier` (outbound) → dominio `classify_incident_report`.
- `LangGraphTriageAgent` (outbound) → grafo + posible fallback.

## 5. Estado / transiciones de clasificación (lógico)

No es un estado de `Incident`. Es el camino de producción del `TriageResult`:

```text
[entrada válida]
    ├─ sin clasificador inyectado / RuleBased directo → strategy=heuristic
    └─ LangGraphTriageAgent
           retrieve (0..3 ids) → reason
                ├─ OK literales → strategy=langgraph_agent
                └─ error / inválido → RuleBased fallback → strategy=heuristic_fallback
```

`Incident.status` (`OPEN`, …) no se redefine.

## 6. Validación de entrada (sin cambio)

`incident_id` / `raw_text` (triaje) y `title` / `raw_text` (alta) vacíos o solo espacios → `ValidationError` (HTTP 422 / CLI exit 1 / error controlado MCP). No se inventa clasificación.

## 7. Persistencia

Ninguna columna nueva. Los campos enriquecidos son de **respuesta de clasificación**, no columnas de `incidents`. Tras el alta, el incidente guardado sigue llevando severity/component/team/key del resultado clasificado; `strategy` y `similar_incident_ids` viajan en la respuesta de esa operación.
