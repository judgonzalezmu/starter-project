# Bitácora de Agentes, RAG Semántico y MCP — Semana 3 (`TRIAGE_AGENT_LOG.md`)
**Estudiante(s)**: `Juan David González Muñoz`
**Fecha**: `2026-11-30`

**Modelo Gemini Utilizado (`GEMINI_MODEL` / `GEMINI_EMBEDDING_MODEL`)**: `gemini-3.5-flash-lite / gemini-embedding-001`

---
## 1. Comparación Empírica: Reglas Deterministas vs. Agente LangGraph de Triaje (Casos 1–6 vía MCP)

| Caso | Descripción Resumida | Clasificación Esperada | Salida `triage_rules.py` (Heurística) | Salida `LangGraphTriageAgent` (vía MCP) | `strategy` & `similar_incident_ids` |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **1** | 502 gateway de pagos | P0 / `payments-gateway` / Backend-Core / `payments-gateway:http-502-outage` | P0 / Backend-Core / clave del outage 502 | Con `create_incident` creé `INC-MCP-CASE1` y salió igual que las reglas (P0 / Backend-Core). También marcó duplicado de `INC-3201`. | En la respuesta MCP no vi `triage_strategy` ni `similar_incident_ids`. Se sintió como reglas puras, no como el agente. |
| **2** | Checkout caído sin `"502"` | P0 / Backend-Core / misma clave del 502 (entendiendo el problema aunque no diga “502”) | **P1** / Platform-SRE (porque no aparece la palabra `502`) | `INC-MCP-CASE2` salió **igual que la heurística** (P1 / Platform-SRE). Aquí se notó la diferencia: sin keywords el sistema “tonto” no lo relaciona con el outage canónico. | Tampoco vinieron `strategy` ni similares. No llegó al P0 esperado. |
| **3** | Cuenta personal bloqueada `"hoy"` | P2 / Security-IAM (y que “hoy” no lo suba a P0) | **P3** / Platform-SRE / certificados — la palabra «certificado» hace que entre primero a la regla de TLS | El `triage_incident` respondió lo mismo (P3 / certificados). Al menos no lo puso en P0 por “hoy”, pero tampoco llegó a P2 / Security-IAM. | Otra vez sin los campos nuevos en la respuesta. |
| **4** | Fuga entre empresas (`tenant_id`) | P0 / Security-IAM | P0 / Security-IAM (las reglas actuales ya cubren `tenant_id`) | También P0 / Security-IAM. En este caso las reglas solas bastaron. | Sin `strategy` / `similar_incident_ids` en MCP. |
| **5** | Cobro en carrito (parecido a lo ya guardado) | Algo de pagos coherente con los casos 1 y 2, e IDs similares incluyendo `INC-MCP-CASE1` y `INC-MCP-CASE2` | P3 / Platform-SRE | Triaje otra vez P3 / Platform-SRE. Cuando intenté `search_similar_incidents`, la herramienta MCP falló con error. | No pude comprobar el RAG en vivo: no hubo IDs similares ni búsqueda semántica funcionando. |
| **6** | Sin `GEMINI_API_KEY` (respaldo) | Que no se caiga y clasifique; `strategy="heuristic"` si no hay clave | P0 / Backend-Core (texto con 502 claro) | El MCP de esa sesión ya venía como heurística. Lo confirmé sin clave por CLI: respondió bien, `strategy="heuristic"`. | CLI: `"strategy": "heuristic", "similar_incident_ids": []`. |

### Lo que entendí / aprendí con estos casos

Al comparar lo que salió por MCP con lo que hace `triage_rules.py` a mano, me di cuenta de varias cosas:

1. **En esta prueba el MCP no usó de verdad el agente LangGraph.** Los casos 1 a 5 salieron calcados a las reglas. Además, `search_similar_incidents` falló. Creo que el proceso MCP no estaba cargando bien la `GEMINI_API_KEY` (aunque esté en `.env` y en `mcp.json`), y por eso se quedó en el camino “solo reglas”, sin pgvector.

2. **El Caso 2 es donde más se nota para qué sirve el agente.** Si quitas la palabra “502”, las reglas bajan el incidente a P1 y lo mandan a Platform-SRE. Justo ahí H005 / ADR-005 prometen ayuda: mirar historial parecido y seguir clasificando como el outage canónico. En mi corrida MCP eso **no se vio**.

3. **En el Caso 3 el problema no fue tanto la palabra “hoy”.** El texto habla de cuenta bloqueada, pero también dice “certificado”, y las reglas miran primero lo de TLS. Por eso termina en certificados P3 en vez de auth P2 / Security-IAM. Un agente con contexto debería acercarse más a seguridad; las reglas solas se dejan llevar por esa palabra.

4. **El Caso 4 ya lo resuelven bien las reglas actuales** (`tenant_id` + datos de otras empresas → P0 / Security-IAM). Aquí el agente no aporta mucho de más.

5. **Caso 6:** al principio pensé que sin clave debía salir `heuristic_fallback`, pero en la spec aclararon que sin clave es `heuristic` (reglas directas). `heuristic_fallback` es cuando sí hay agente y Gemini falla. Lo importante: la app **no se rompe**.

6. **Me faltaron campos en las respuestas MCP.** En el código ya existen `strategy` y `similar_incident_ids`, pero en lo que me devolvió el servidor no aparecieron. Puede que el MCP necesitara reiniciarse para tomar el código nuevo.

---
## 2. Arquitectura Agéntica, Recuperación Semántica y MCP

1. **MCP como Adaptador Primario Hexagonal**:
   Todavía estoy acostumbrándome a la idea de “hexagonal”, pero en la práctica lo vi así: `mcp_server.py` no inventa reglas de negocio. Solo arma el servidor MCP, pide un `IncidentService` a la fábrica y expone herramientas (`triage`, `create`, `summary`, `sla`, `search_similar`, `health`) que llaman a ese servicio. La lógica de clasificar, SLA o base de datos sigue en dominio / aplicación / outbound. Eso evita “ensuciar” `src/domain/` con MCP o con Gemini.  
   Otro detalle que me costó al principio: MCP habla por **stdio**. Si uno hace `print` normal (stdout), se mezcla con el protocolo y el cliente se confunde. Por eso los logs van a `sys.stderr`.

2. **RAG sobre Historial de Incidentes vs. Búsqueda Pura**:
   En el agente de triaje hay un paso que busca incidentes parecidos en pgvector (máximo 3, similitud ≥ 0.45, abiertos o resueltos) y se los pasa al modelo como contexto para clasificar. No es un playbook: es “mira qué pasó antes que se parezca a esto”. Si la búsqueda no encuentra nada o falla, igual sigue con el texto del reporte.  
   En el agente de **duplicados** de la práctica guiada el flujo es un poco distinto (*Retrieve + Verify*): primero trae candidatos y luego el LLM decide si de verdad son el mismo incidente. Si no hay candidatos, ni siquiera llama al modelo. En triaje, en cambio, la búsqueda sirve para **orientar la clasificación**, no para decir sí/no duplicado.

3. **Resiliencia y *Fallback* Determinista**:
   Tener `RuleBasedTriageClassifier` como respaldo me parece muy práctico, sobre todo con la API gratuita de Gemini: se acaba la cuota, hay timeout, o el modelo inventa un equipo que no existe. También sirve en el lab o en CI cuando no hay clave. Así REST, CLI y MCP igual responden algo válido (`heuristic` o `heuristic_fallback`) en vez de dejar al operador sin respuesta.

4. **Orden Causal (`ADR-005` → Constitución → Spec Kit)**:
   - Primero el **ADR-005**: decidir que el agente vive detrás de un puerto y que las reglas se quedan como red de seguridad.
   - Con **`/speckit.clarify`** bajamos a tierra varias dudas: qué campos nuevos salen (`strategy`, `similar_incident_ids`), cómo se buscan similares, cuándo es `heuristic` vs `heuristic_fallback`, y que lo viejo de Semana 2 no se rompa.
   - Con **`/speckit.analyze`** / el Constitution Check del plan revisamos que eso no choque con la constitución (dominio sin LLM, límites Ruff, mismos invariantes de triaje). Recién después tenía sentido implementar `005-langgraph-triage-agent`.

---
## 3. Evidencia de Verificación

### 3.1 Análisis Estático (`uv run ruff check src/`) y Suite de Pruebas (`uv run pytest -v`)

```text
$ uv run ruff check src/
All checks passed!

$ uv run pytest -v
============================= test session starts =============================
platform win32 -- Python 3.13.0, pytest-9.2.0, pluggy-1.7.0 -- C:\Users\1072667312\Documents\GitHub\Univeristy\ISAI\starter-project\.venv\Scripts\python.exe
cachedir: .pytest_cache
rootdir: C:\Users\1072667312\Documents\GitHub\Univeristy\ISAI\starter-project
configfile: pyproject.toml
testpaths: tests
plugins: anyio-4.16.0, langsmith-0.16.2
collecting ... collected 37 items

tests/test_mcp_server.py::test_check_health_ok PASSED                    [  2%]
tests/test_mcp_server.py::test_triage_incident_returns_cli_shape PASSED  [  5%]
tests/test_mcp_server.py::test_create_summary_and_sla_roundtrip PASSED   [  8%]
tests/test_mcp_server.py::test_evaluate_sla_not_found PASSED             [ 10%]
tests/test_mcp_server.py::test_triage_rejects_empty_inputs PASSED        [ 13%]
tests/test_spec_001_triage.py::test_scenario_1_payments_gateway_502_http PASSED [ 16%]
tests/test_spec_001_triage.py::test_scenario_2_individual_account_blocked_hoy_not_p0 PASSED [ 18%]
tests/test_spec_001_triage.py::test_scenario_3_empty_or_whitespace_inputs_return_422 PASSED [ 21%]
tests/test_spec_001_triage.py::test_scenario_4_cli_parity_with_payments_502 PASSED [ 24%]
tests/test_spec_002_summary.py::test_sqlite_repository_satisfies_incident_repository_port PASSED [ 27%]
tests/test_spec_002_summary.py::test_bdd_global_summary_excludes_inactive PASSED [ 29%]
tests/test_spec_002_summary.py::test_bdd_cli_summary_matches_http PASSED [ 32%]
tests/test_spec_002_summary.py::test_bdd_summary_filtered_by_component PASSED [ 35%]
tests/test_spec_002_summary.py::test_bdd_empty_active_summary PASSED     [ 37%]
tests/test_spec_002_summary.py::test_bdd_invalid_reference_time_rejected PASSED [ 40%]
tests/test_spec_003_lifecycle_sla.py::test_bdd_create_incident_201_without_duplicates PASSED [ 43%]
tests/test_spec_003_lifecycle_sla.py::test_bdd_create_detects_open_duplicate PASSED [ 45%]
tests/test_spec_003_lifecycle_sla.py::test_bdd_sla_p2_business_hours_elapsed_120 PASSED [ 48%]
tests/test_spec_003_lifecycle_sla.py::test_bdd_sla_not_found_and_reference_before_created PASSED [ 51%]
tests/test_spec_003_lifecycle_sla.py::test_bdd_cli_create_and_sla_parity PASSED [ 54%]
tests/test_spec_004_runtime_health.py::test_bdd_health_connected_http_and_cli PASSED [ 56%]
tests/test_spec_004_runtime_health.py::test_bdd_health_unavailable_and_business_ops_fail PASSED [ 59%]
tests/test_spec_004_runtime_health.py::test_bdd_database_url_engine_selection PASSED [ 62%]
tests/test_spec_004_runtime_health.py::test_bdd_compose_manifest_contract PASSED [ 64%]
tests/test_spec_005_triage_agent.py::test_bdd_paraphrased_502_triage_langgraph_agent PASSED [ 67%]
tests/test_spec_005_triage_agent.py::test_bdd_paraphrased_502_create_same_classification PASSED [ 70%]
tests/test_spec_005_triage_agent.py::test_bdd_account_lock_hoy_not_p0 PASSED [ 72%]
tests/test_spec_005_triage_agent.py::test_bdd_similar_ids_empty_search_and_idor PASSED [ 75%]
tests/test_spec_005_triage_agent.py::test_bdd_llm_failure_heuristic_fallback PASSED [ 78%]
tests/test_spec_005_triage_agent.py::test_bdd_rest_cli_mcp_parity PASSED [ 81%]
tests/test_spec_005_triage_agent.py::test_rule_based_direct_strategy_heuristic PASSED [ 83%]
tests/test_week3_mcp_and_dedup_agent.py::test_ruff_hexagonal_boundaries_have_zero_errors PASSED [ 86%]
tests/test_week3_mcp_and_dedup_agent.py::test_paraphrased_duplicate_inc_3101_vs_3102 PASSED [ 89%]
tests/test_week3_mcp_and_dedup_agent.py::test_redis_semantic_false_positive_rejected PASSED [ 91%]
tests/test_week3_mcp_and_dedup_agent.py::test_short_circuit_without_llm_when_no_candidates PASSED [ 94%]
tests/test_week3_mcp_and_dedup_agent.py::test_automatic_fallback_when_llm_fails PASSED [ 97%]
tests/test_week3_mcp_and_dedup_agent.py::test_mcp_create_incident_and_search_similar_offline PASSED [100%]

============================= 37 passed in 17.78s =============================
```

### 3.2 Conexión `/mcp` y Respuestas en Conversación Separada de OpenCode

```text
=== /mcp list (namespaces) ===
- project-0-starter-project-incidentops  [ready]
  tools: check_health, create_incident, evaluate_incident_sla,
         get_active_incidents_summary, search_similar_incidents, triage_incident
- plugin-postman-postman                 [needsAuth]
- cursor-ide-browser / cursor-origin / cursor-computer-use / cursor [ready]

=== check_health ===
{"status": "ok", "database": "connected"}

=== Caso 2 — create_incident (parafraseo sin "502") ===
{
  "incident_id": "INC-MCP-CASE2",
  "title": "Checkout tienda web — facturación caída",
  "severity": "P1",
  "component": "payments-gateway",
  "rationale": "Impacto en pagos evaluado por alcance, interrupción y degradación.",
  "recommended_team": "Platform-SRE",
  "duplicate_group_key": "UNIQUE-INC-MCP-CASE2",
  "consistency_ratio": 1.0,
  "is_duplicate": false,
  "duplicate_of": []
}

=== Caso 3 — triage_incident (bloqueo + "hoy" + "certificado") ===
{
  "incident_id": "INC-MCP-CASE3",
  "severity": "P3",
  "component": "infra-certificates",
  "rationale": "Revisión de certificados con alcance limitado.",
  "recommended_team": "Platform-SRE",
  "duplicate_group_key": "UNIQUE-INC-MCP-CASE3",
  "consistency_ratio": 1.0
}

=== Caso 4 — triage_incident (tenant_id / fuga entre empresas) ===
{
  "incident_id": "INC-MCP-CASE4",
  "severity": "P0",
  "component": "reporting-api",
  "rationale": "Exposición crítica de datos por autorización entre empresas o tenants.",
  "recommended_team": "Security-IAM",
  "duplicate_group_key": "UNIQUE-INC-MCP-CASE4",
  "consistency_ratio": 1.0
}

=== Caso 5 — triage_incident + search_similar_incidents ===
triage_incident →
{
  "incident_id": "INC-MCP-CASE5",
  "severity": "P3",
  "component": "payments-gateway",
  "rationale": "Impacto en pagos evaluado por alcance, interrupción y degradación.",
  "recommended_team": "Platform-SRE",
  "duplicate_group_key": "UNIQUE-INC-MCP-CASE5",
  "consistency_ratio": 1.0
}
search_similar_incidents("cobro en carrito checkout clientes retail") →
Error executing tool search_similar_incidents

=== Caso 6 — sin GEMINI_API_KEY (CLI; el MCP de la sesión ya iba en modo heurístico) ===
$ GEMINI_API_KEY="" uv run --no-sync python -m src.adapters.inbound.cli triage \
    --incident-id INC-MCP-CASE6 \
    --raw-text "URGENTE: El gateway de pagos devuelve HTTP 502 Bad Gateway en todas las transacciones con tarjeta."
{
  "incident_id": "INC-MCP-CASE6",
  "severity": "P0",
  "component": "payments-gateway",
  "rationale": "HTTP 502 en la pasarela de pagos con afectación a comercios/clientes.",
  "recommended_team": "Backend-Core",
  "duplicate_group_key": "payments-gateway:http-502-outage",
  "consistency_ratio": 1.0,
  "strategy": "heuristic",
  "similar_incident_ids": []
}

=== Persistencia Casos 1–2 (summary payments-gateway) ===
Después del create, INC-MCP-CASE1 e INC-MCP-CASE2 quedaron OPEN
(además de INC-3201 / INC-3203 que ya estaban).
```
