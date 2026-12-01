# Research: H005 Triaje agéntico con respaldo determinista

**Date**: 2026-11-30  
**Spec**: [spec.md](./spec.md)  
**Plan**: [plan.md](./plan.md)

Todas las elecciones técnicas quedan resueltas aquí. No permanece ningún `NEEDS CLARIFICATION`. Clarifications de la spec (2026-11-30) y la instrucción de planificación prevalecen sobre el diagrama esquemático de ADR-005 cuando discrepan en la ubicación del wrapper de reglas.

Contexto medido en el repo antes de decidir:

- `TriageResult` en `src/domain/models.py` no tiene `strategy` ni `similar_incident_ids`.
- `IncidentService.triage_incident` es `@staticmethod` y llama directo a `classify_incident_report`; REST, CLI y MCP lo invocan como estático (bypass de fábrica).
- `create_incident` también llama a `classify_incident_report` sin puerto.
- `IncidentSemanticSearchPort` y `PgVectorIncidentSemanticStore` ya existen; fábrica cablea store solo con PostgreSQL + `GEMINI_API_KEY`.
- `langgraph` / `langchain-google-genai` ya están en `pyproject.toml`; el patrón de grafo + fallback vive en `langgraph_duplicate_detector.py`.
- Ruff de inbound ya banea `src.adapters.outbound.langgraph_triage_agent`.
- Constitución 1.2.0 exige `TriageClassifierPort`, clasificadores AI solo outbound y tests AI 100 % offline.

---

## 1. Extensión aditiva de `TriageResult`

**Decision**: En `src/domain/models.py`:

```python
strategy: str = "heuristic"
similar_incident_ids: tuple[str, ...] = ()
```

Literales canónicos de `strategy`: `heuristic` | `langgraph_agent` | `heuristic_fallback`. El tipo permanece `str` (no Enum) para no romper serialización existente. En JSON / Pydantic, `similar_incident_ids` se expone como `list[str]` (máx. 3).

**Rationale**: Defaults seguros mantienen Semana 1/2 y práctica Semana 3 (FR-013). El catálogo de tres valores evita colapsar «reglas directas» y «fallback post-agente».

**Alternatives considered**: Enum estricto (rompe `asdict`/contratos string). Un solo valor `heuristic` para ambos caminos de reglas (rechazado por clarification). Campos opcionales `None` (empeora contratos y asserts).

---

## 2. `TriageClassifierPort` y orquestación en `IncidentService`

**Decision**: En `ports.py`:

```python
class TriageClassifierPort(Protocol):
    def classify(self, incident_id: str, raw_text: str) -> TriageResult: ...
```

`IncidentService.__init__` recibe `triage_classifier: TriageClassifierPort | None = None`.  
`triage_incident` pasa a **método de instancia**: valida strip; si el clasificador es `None`, llama `classify_incident_report` (compatibilidad de tests unitarios); si no, `self._triage_classifier.classify(...)`.  
`create_incident` usa el mismo camino de clasificación y propaga a `CreationResult` los campos `triage_strategy` (= `TriageResult.strategy`) y `similar_incident_ids`.

REST (`create_app` ya tiene `service`), CLI `triage`/`create` y MCP dejan de llamar el estático: usan `create_incident_service()` / `_service`.

**Rationale**: Un solo puerto detrás de todos los canales (ADR-005, skill hexagonal). El `None` preserva construcción mínima en pruebas sin fábrica.

**Alternatives considered**: Mantener estático + agente solo en create (rompe paridad y H005). Inyectar LLM en dominio (prohibido). Dos puertos distintos para triaje vs create (duplicación).

---

## 3. `RuleBasedTriageClassifier` en outbound

**Decision**: Clase en `src/adapters/outbound/langgraph_triage_agent.py` que adapta `classify_incident_report` y devuelve el resultado con `dataclasses.replace`:

- Modo directo (sin haber intentado el agente): `strategy="heuristic"`.
- Modo respaldo (invocado desde el nodo `fallback_rule_based` o tras fallo del agente): `strategy="heuristic_fallback"`.
- `similar_incident_ids=()` salvo que el llamador del fallback quiera conservar IDs ya recuperados (opcional; por defecto vacío en el camino solo-reglas).

**Rationale**: Constitución: AI/adapters outbound; dominio conserva la función pura. El wrapper no reimplementa reglas.

**Alternatives considered**: Colocar la clase en `src/domain/` como en el diagrama ADR (viola «AI/adapters outbound» y mezcla responsabilidades de cableado). Duplicar reglas en el adaptador (prohibido).

---

## 4. `LangGraphTriageAgent` (StateGraph)

**Decision**: Mismo módulo outbound. Grafo con nodos:

1. `retrieve_similar_incidents` — si hay `IncidentSemanticSearchPort`, `search_similar(query_text=raw_text, limit=3, only_open=False, exclude_incident_id=incident_id, min_similarity=0.45)`. Vacío, `None` store o excepción → lista vacía y continúa (FR-004).
2. `reason_triage` — `ChatGoogleGenerativeAI` (modelo alineado al dedup, p. ej. `gemini-3.5-flash-lite`) con `.with_structured_output(...)` hacia un schema Pydantic **local al adaptador** (severity, component, rationale, recommended_team, duplicate_group_key). Prompt con criterios P0–P3, equipos canónicos y componentes IncidentOps; incluye snippets de similares como contexto (sin playbooks).
3. `fallback_rule_based` — `RuleBasedTriageClassifier` en modo fallback.

Aristas condicionales tras `reason_triage`: éxito con literales válidos (`SeverityLevel` y `TeamName` del dominio) → END con `strategy="langgraph_agent"` y `similar_incident_ids` de la recuperación; error/timeout/literales inválidos → `fallback_rule_based` → `strategy="heuristic_fallback"`.

**Rationale**: Cumple FR-002–FR-005 y reutiliza el puerto semántico existente. El schema Pydantic del LLM no entra en dominio.

**Alternatives considered**: Sustituir `triage_rules` por el LLM (prohibido). Recuperar solo abiertos (clarification exige abiertos y resueltos). Abortar si la búsqueda falla (FR-004 lo prohíbe).

---

## 5. Fábrica y `GEMINI_API_KEY`

**Decision**: `create_incident_service()`:

| Condición | `triage_classifier` |
| :--- | :--- |
| `(os.environ.get("GEMINI_API_KEY") or "").strip()` no vacío | `LangGraphTriageAgent(semantic_store=..., ...)` |
| Sin clave | `RuleBasedTriageClassifier()` modo `heuristic` |

El store semántico sigue las reglas actuales (pgvector solo PostgreSQL+Gemini). Si hay Gemini pero no store (p. ej. SQLite), el agente opera con recuperación vacía. No hardcodear la clave. No loguear su valor.

**Rationale**: Instrucción de planificación y FR-005 (falta de clave → camino determinista vía reglas directas, no vía fallo del grafo). Distinción: sin clave ni se instancia el agente (`heuristic`); con clave pero fallo runtime → `heuristic_fallback`.

**Alternatives considered**: Exigir PostgreSQL para el agente (la instrucción solo menciona la clave). Inyectar agente siempre y mockear en prod (acopla inbound a Gemini).

---

## 6. Contratos inbound enriquecidos

**Decision**:

| Superficie | Campo de estrategia | Similares |
| :--- | :--- | :--- |
| `TriageResponse` / CLI triage / MCP `triage_incident` | `strategy` | `similar_incident_ids: list[str]` |
| `IncidentCreatedResponse` / CLI create / MCP `create_incident` | `triage_strategy` | `similar_incident_ids: list[str]` |

Defaults Pydantic alineados al dominio (`heuristic`, `[]`) para no romper clientes. Docstrings MCP documentan memoria semántica, catálogo de `strategy` y fallback determinista.

**Rationale**: Clarification + instrucción (`triage_strategy` en creación). Paridad de negocio FR-010.

**Alternatives considered**: Usar `strategy` también en create (rompe el naming pedido). Omitir MCP (rompe H005 multi-canal).

---

## 7. Cinco escenarios BDD offline

**Decision**: `tests/test_spec_005_triage_agent.py` con doble en memoria de `IncidentSemanticSearchPort` (reutilizar el patrón TF-coseno de `test_week3_mcp_and_dedup_agent.py`) y LLM falso determinista inyectado en el agente (sin red). Escenarios:

1. Triaje parafraseado 502 con historial similar → P0, Backend-Core, `payments-gateway:http-502-outage`, `strategy=langgraph_agent`, `similar_incident_ids` no vacío (≤3).
2. Alta del mismo caso → misma clasificación de negocio y `triage_strategy=langgraph_agent`.
3. Bloqueo individual con «hoy» → P2, Security-IAM, no P0.
4. Fallo/literales inválidos del LLM → `heuristic_fallback` con clasificación canónica 502.
5. Paridad REST / CLI / MCP (`configure_service` + llamada directa a `mcp_server.triage_incident` / `create_incident`) sobre el mismo servicio con dobles.

**Rationale**: SC-006 y constitución III. Cubre US1–US4 + fallback.

**Alternatives considered**: Llamadas reales a Gemini en CI (prohibido). Solo unit tests del grafo sin canales (falla paridad FR-010).

---

## 8. Compatibilidad y regresión

**Decision**: Suites H001–H004 y Semana 3 siguen verdes. Sin clave Gemini en el entorno de pytest por defecto, la fábrica inyecta reglas → mismas severidades/equipos que antes; campos nuevos aparecen con defaults y no se asertan en tests viejos. Actualizar solo los call sites que rompan por el cambio static→instance.

**Rationale**: FR-013.

**Alternatives considered**: Feature flag por request (fuera de alcance). Duplicar endpoint «legacy» (prohibido por paridad).
