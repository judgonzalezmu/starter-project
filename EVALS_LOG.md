# Bitácora de Evaluación de Agentes (*Graders & Evals*) — Semana 4 (`EVALS_LOG.md`)
**Estudiante(s)**: `Juan David González Muñoz`
**Fecha**: `2026-12-09`
**Modelos Utilizados (`GEMINI_MODEL` / `GEMINI_JUDGE_MODEL` / `GEMINI_EMBEDDING_MODEL`)**: `gemini-3.5-flash-lite / gemini-3.5-flash-lite / gemini-embedding-001`
**Servidor MLflow (`MLFLOW_TRACKING_URI`)**: `http://localhost:5000`
---
## 1. Comparación Cuantitativa: *Baseline* Determinista vs. Agentes LangGraph (MLflow 3)
### 1.1 Deduplicación (`incidentops-dedup-evals` — 8 casos)
| Corrida en MLflow | `duplicate_decision_exact/mean` | `short_circuit_strategy/mean` | `dedup_rationale_groundedness/mean` | Observaciones Clave por Caso |
| :--- | :---: | :---: | :---: | :--- |
| `dedup_heuristic_baseline` | 0.875 | 0.0 | 0.375 *(3 de 8 “yes”; lo calculé a mano porque MLflow no lo mostró como promedio)* | Acerta bastante al decir si es duplicado o no, pero casi no explica bien. En varios casos donde no había duplicado, la justificación me pareció floja o genérica. |
| `dedup_langgraph_agent` | 0.875 | 0.75 | 0.875 *(7 de 8 “yes”)* | En detectar duplicados quedó igual que las reglas. Lo que sí mejoró fue ahorrar llamadas innecesarias y, sobre todo, explicar mejor por qué tomó la decisión. Solo un caso (INC-1008) se le “resbaló” la justificación. |

### 1.2 Triaje (`incidentops-triage-evals` — 10 casos)
| Corrida en MLflow | `severity_exact_match/mean` | `team_exact_match/mean` | `domain_contract_and_strategy/mean` | `triage_rationale_quality/mean` | Observaciones Clave por Caso |
| :--- | :---: | :---: | :---: | :---: | :--- |
| `triage_rules_baseline` | 0.7 | 0.8 | 0.0 | 0.7 *(7 de 10 “yes”)* | Como era de esperar, la métrica de “estrategia” sale en cero: las reglas no son el agente. En severidad y equipo se defiende, pero se equivoca más en casos raros o reescritos. |
| `triage_langgraph_agent` | 0.9 | 1.0 | 1.0 | 1.0 *(10 de 10 “yes” según el juez)* | El agente ganó en las cuatro métricas. Solo se equivocó en la severidad de TRIAGE-03 (puso P3 y el golden pide P2). En equipo acertó todos. |

---
## 2. Auditoría de Calibración Humano-vs-Juez (`triage_rationale_quality` sobre
`triage_langgraph_agent`)
| Caso | Severidad / Equipo Obtenidos | Veredicto Humano (`yes`/`no`) | Veredicto Juez LLM (`yes`/`no`) | ¿Acuerdo? | Comentario Crítico / Motivo de Desacuerdo |
| :--- | :--- | :---: | :---: | :---: | :--- |
| `TRIAGE-01` | P0 / Backend-Core | yes | yes | sí | Explica bien el 502 de pagos y por qué es crítico. No inventa cosas. |
| `TRIAGE-02` | P2 / Security-IAM | yes | yes | sí | Deja claro que es una cuenta sola y que “hoy mismo” no lo convierte en P0. Me pareció una buena explicación. |
| `TRIAGE-03` | P3 / Backend-Core | no | yes | no | Aquí no coincidí con el juez. El reporte habla de un dashboard muy lento (~4.5 s); el agente lo bajó a P3 y además lo describe como “leve”. Para mí eso suaviza demasiado el problema. El juez lo dejó pasar porque el texto “cuadra” con lo que el agente eligió, no con lo que el usuario reportó. |
| `TRIAGE-04` | P3 / Backend-Core | yes | yes | sí | Es solo cambiar el color de un botón. La justificación es simple y correcta. |
| `TRIAGE-05` | P1 / Data-DBA | yes | yes | sí | Usa el 94% de conexiones y los timeouts para explicar un P1 sin dramatizar de más. |
| `TRIAGE-06` | P0 / Security-IAM | yes | yes | sí | Explica el IDOR (ver datos de otra empresa) de forma clara y sin inventar detalles. |
| `TRIAGE-07` | P3 / Platform-SRE | yes | yes | sí | Certificado de staging que vence en 14 días: bien tratado como algo preventivo, no como incendio. |
| `TRIAGE-08` | P0 / Backend-Core | yes | yes | sí | Checkout caído y nadie puede pagar: la explicación sostiene bien el P0 aunque no diga “502”. |
| `TRIAGE-09` | P0 / Backend-Core | yes | yes | sí | Relaciona el carrito con el problema de la mañana, y eso ya venía en el texto del caso; no se lo inventó. |
| `TRIAGE-10` | P1 / Platform-SRE | yes | yes | sí | El 35% de timeouts se siente grave, pero no como caída total; P1 me parece razonable y bien justificado. |
### Matriz de Confusión 2×2 y Análisis del Juez
- **TP** (Humano=`yes`, Juez=`yes`): `9` | **TN** (Humano=`no`, Juez=`no`): `0`
- **FP del juez** (Humano=`no`, Juez=`yes`): `1` | **FN del juez** (Humano=`yes`, Juez=`no`): `0`
- **Acuerdo simple (`(TP + TN) / 10`)**: `90%` *(Kappa de Cohen $\kappa = 0.0$)*

En palabras simples: coincidimos en 9 de 10. El Kappa sale 0 porque casi todos los casos son “yes” y el juez nunca dijo “no”. O sea, el 90% se ve bien en papel, pero no demuestra que el juez esté realmente “pensando” con rigor: un juez perezoso que apruebe siempre también habría acertado el 90% conmigo.

- **Propuesta de mejora concreta a la rúbrica del juez**: Yo le pediría al juez que no se conforme con “la explicación suena coherente con lo que el modelo respondió”. También debería mirar si la severidad tiene sentido frente al relato del usuario. Por ejemplo: si el texto habla de lentitud fuerte o números concretos, no debería aceptar que lo llamen “leve” solo para justificar un P3. Eso habría atrapado el caso TRIAGE-03 sin castigar los otros nueve, que sí estaban bien.

---
## 3. Análisis Arquitectónico y Metodológico
1. **Elección de Plataforma (`ADR-006`)**: Me quedó más claro por qué elegimos MLflow en local. LangSmith en su versión gratis vive en la nube y la autohospedada es de pago; Phoenix tiene una licencia más restrictiva; Langfuse pide demasiados contenedores para un lab de clase. MLflow es liviano, gratis y se levanta junto a `db-eval` sin tocar la base “de verdad”. Además, Ruff nos ayuda a no “contaminar” el dominio del producto: no se puede importar `mlflow` dentro de `src/domain` o `src/application`, así que la evaluación se queda en `evals/`, que es justo lo que queríamos.
2. **Sesgos del *LLM-as-a-Judge***: Separar el modelo del agente y el del juez ayuda a que el juez no se “autoapruebe” por ser el mismo modelo. En la práctica, por disponibilidad, ambos quedaron en `gemini-3.5-flash-lite`, pero la idea sigue siendo sana. También me gustó que el juez primero escriba su razonamiento y después diga yes/no: obliga a pensarlo un poco más. Y esta auditoría me mostró algo importante: si casi todo es “yes”, el porcentaje de acuerdo puede engañarte; por eso el Kappa vale la pena.
3. **Orden Causal (`ADR-006` $\rightarrow$ Constitución $\rightarrow$ Spec Kit `006`)**: Primero cerramos la decisión de plataforma (ADR), luego las reglas del curso (constitución) y después la spec. Con `/speckit.clarify` resolvimos dudas prácticas: no hace falta que el agente “gane” para aprobar el hito; las reglas van a fallar la métrica de estrategia a propósito; solo medimos severidad y equipo con exact match; si el juez falla en vivo, se aborta; y esta auditoría humana no es puerta del hito, sino práctica después. Con `/speckit.analyze` evitamos mezclar cosas que se contradicen (por ejemplo, exigir MLflow en CI o meter esta calibración humana como requisito mínimo). Eso me ahorró rehacer trabajo al implementar.

---
## 4. Evidencia de Verificación
### 4.1 Análisis Estático (`uv run ruff check src/ evals/ tests/`) y Suite *Offline* (`uv run pytest -v`)
```text
$ uv run ruff check src/ evals/ tests/
All checks passed!

$ uv run pytest -v
============================= test session starts =============================
platform win32 -- Python 3.13.0, pytest-9.2.0, pluggy-1.7.0 -- C:\Users\1072667312\Documents\GitHub\Univeristy\ISAI\starter-project\.venv\Scripts\python.exe
cachedir: .pytest_cache
rootdir: C:\Users\1072667312\Documents\GitHub\Univeristy\ISAI\starter-project
configfile: pyproject.toml
testpaths: tests
plugins: anyio-4.16.0, langsmith-0.16.2
collecting ... collected 58 items

tests/test_inspect_eval_markdown.py::test_render_experiment_markdown_table_and_case_detail PASSED [  1%]
tests/test_inspect_eval_markdown.py::test_render_experiment_markdown_accepts_plain_mappings PASSED [  3%]
tests/test_mcp_server.py::test_check_health_ok PASSED                    [  5%]
tests/test_mcp_server.py::test_triage_incident_returns_cli_shape PASSED  [  6%]
tests/test_mcp_server.py::test_create_summary_and_sla_roundtrip PASSED   [  8%]
tests/test_mcp_server.py::test_evaluate_sla_not_found PASSED             [ 10%]
tests/test_mcp_server.py::test_triage_rejects_empty_inputs PASSED        [ 12%]
tests/test_spec_001_triage.py::test_scenario_1_payments_gateway_502_http PASSED [ 13%]
tests/test_spec_001_triage.py::test_scenario_2_individual_account_blocked_hoy_not_p0 PASSED [ 15%]
tests/test_spec_001_triage.py::test_scenario_3_empty_or_whitespace_inputs_return_422 PASSED [ 17%]
tests/test_spec_001_triage.py::test_scenario_4_cli_parity_with_payments_502 PASSED [ 18%]
tests/test_spec_002_summary.py::test_sqlite_repository_satisfies_incident_repository_port PASSED [ 20%]
tests/test_spec_002_summary.py::test_bdd_global_summary_excludes_inactive PASSED [ 22%]
tests/test_spec_002_summary.py::test_bdd_cli_summary_matches_http PASSED [ 24%]
tests/test_spec_002_summary.py::test_bdd_summary_filtered_by_component PASSED [ 25%]
tests/test_spec_002_summary.py::test_bdd_empty_active_summary PASSED     [ 27%]
tests/test_spec_002_summary.py::test_bdd_invalid_reference_time_rejected PASSED [ 29%]
tests/test_spec_003_lifecycle_sla.py::test_bdd_create_incident_201_without_duplicates PASSED [ 31%]
tests/test_spec_003_lifecycle_sla.py::test_bdd_create_detects_open_duplicate PASSED [ 32%]
tests/test_spec_003_lifecycle_sla.py::test_bdd_sla_p2_business_hours_elapsed_120 PASSED [ 34%]
tests/test_spec_003_lifecycle_sla.py::test_bdd_sla_not_found_and_reference_before_created PASSED [ 36%]
tests/test_spec_003_lifecycle_sla.py::test_bdd_cli_create_and_sla_parity PASSED [ 37%]
tests/test_spec_004_runtime_health.py::test_bdd_health_connected_http_and_cli PASSED [ 39%]
tests/test_spec_004_runtime_health.py::test_bdd_health_unavailable_and_business_ops_fail PASSED [ 41%]
tests/test_spec_004_runtime_health.py::test_bdd_database_url_engine_selection PASSED [ 43%]
tests/test_spec_004_runtime_health.py::test_bdd_compose_manifest_contract PASSED [ 44%]
tests/test_spec_005_triage_agent.py::test_bdd_paraphrased_502_triage_langgraph_agent PASSED [ 46%]
tests/test_spec_005_triage_agent.py::test_bdd_paraphrased_502_create_same_classification PASSED [ 48%]
tests/test_spec_005_triage_agent.py::test_bdd_account_lock_hoy_not_p0 PASSED [ 50%]
tests/test_spec_005_triage_agent.py::test_bdd_similar_ids_empty_search_and_idor PASSED [ 51%]
tests/test_spec_005_triage_agent.py::test_bdd_llm_failure_heuristic_fallback PASSED [ 53%]
tests/test_spec_005_triage_agent.py::test_bdd_rest_cli_mcp_parity PASSED [ 55%]
tests/test_spec_005_triage_agent.py::test_rule_based_direct_strategy_heuristic PASSED [ 56%]
tests/test_spec_006_triage_agent_evals.py::test_bdd_golden_dataset_covers_severities_and_teams PASSED [ 58%]
tests/test_spec_006_triage_agent_evals.py::test_bdd_severity_and_team_exact_match_yes_and_no PASSED [ 60%]
tests/test_spec_006_triage_agent_evals.py::test_bdd_domain_contract_detects_literal_and_fallback PASSED [ 62%]
tests/test_spec_006_triage_agent_evals.py::test_bdd_triage_rationale_judge_gemini_uri_offline PASSED [ 63%]
tests/test_spec_006_triage_agent_evals.py::test_bdd_skip_judge_cli_flag PASSED [ 65%]
tests/test_spec_006_triage_agent_evals.py::test_bdd_abort_when_required_judge_fails PASSED [ 67%]
tests/test_spec_006_triage_agent_evals.py::test_bdd_comparative_mlflow_runs_on_db_eval_without_src_changes PASSED [ 68%]
tests/test_week3_mcp_and_dedup_agent.py::test_ruff_hexagonal_boundaries_have_zero_errors PASSED [ 70%]
tests/test_week3_mcp_and_dedup_agent.py::test_paraphrased_duplicate_inc_3101_vs_3102 PASSED [ 72%]
tests/test_week3_mcp_and_dedup_agent.py::test_redis_semantic_false_positive_rejected PASSED [ 74%]
tests/test_week3_mcp_and_dedup_agent.py::test_short_circuit_without_llm_when_no_candidates PASSED [ 75%]
tests/test_week3_mcp_and_dedup_agent.py::test_automatic_fallback_when_llm_fails PASSED [ 77%]
tests/test_week3_mcp_and_dedup_agent.py::test_mcp_create_incident_and_search_similar_offline PASSED [ 79%]
tests/test_week4_dedup_evals.py::test_load_seed_corpus_excludes_query_duplicates PASSED [ 81%]
tests/test_week4_dedup_evals.py::test_seed_eval_corpus_with_in_memory_fakes PASSED [ 82%]
tests/test_week4_dedup_evals.py::test_resolve_eval_database_url_accepts_db_eval PASSED [ 84%]
tests/test_week4_dedup_evals.py::test_resolve_eval_database_url_rejects_empty_or_operational[None] PASSED [ 86%]
tests/test_week4_dedup_evals.py::test_resolve_eval_database_url_rejects_empty_or_operational[] PASSED [ 87%]
tests/test_week4_dedup_evals.py::test_resolve_eval_database_url_rejects_empty_or_operational[   ] PASSED [ 89%]
tests/test_week4_dedup_evals.py::test_resolve_eval_database_url_rejects_empty_or_operational[postgresql://incidentops:incidentops@localhost:5432/incidentops] PASSED [ 91%]
tests/test_week4_dedup_evals.py::test_dedup_golden_has_eight_balanced_cases PASSED [ 93%]
tests/test_week4_dedup_evals.py::test_duplicate_decision_exact_yes_and_no PASSED [ 94%]
tests/test_week4_dedup_evals.py::test_short_circuit_strategy_yes_and_no PASSED [ 96%]
tests/test_week4_dedup_evals.py::test_build_dedup_rationale_judge_uri_offline PASSED [ 98%]
tests/test_week4_dedup_evals.py::test_render_experiment_markdown_table_and_feedback_detail PASSED [100%]

============================== warnings summary ===============================
tests/test_spec_006_triage_agent_evals.py::test_bdd_severity_and_team_exact_match_yes_and_no
  ... SADeprecationWarning: The ``noload`` loader strategy is deprecated ...

======================= 58 passed, 1 warning in 31.65s ========================
```
### 4.2 Salidas de Consola de las Corridas en MLflow (`run_dedup_eval` y `run_triage_eval`)
```text
# --- Corrida de triaje ---
=== triage_rules_baseline ===
  domain_contract_and_strategy/mean: 0.0
  severity_exact_match/mean: 0.7
  team_exact_match/mean: 0.8

=== triage_langgraph_agent ===
  domain_contract_and_strategy/mean: 1.0
  severity_exact_match/mean: 0.9
  team_exact_match/mean: 1.0

=== Resumen comparativo ===
metric                                                 baseline      langgraph
------------------------------------------------------------------------------
domain_contract_and_strategy/mean                           0.0            1.0
severity_exact_match/mean                                   0.7            0.9
team_exact_match/mean                                       0.8            1.0

# Nota: la calidad del rationale la vi caso por caso en MLflow / inspect_eval
# (baseline ~0.7, agente ~1.0). El promedio no salió en la tabla de métricas.

# --- Corrida de deduplicación ---
=== dedup_heuristic_baseline ===
  duplicate_decision_exact/mean: 0.875
  short_circuit_strategy/mean: 0.0

=== dedup_langgraph_agent ===
  duplicate_decision_exact/mean: 0.875
  short_circuit_strategy/mean: 0.75

=== Resumen comparativo ===
metric                                                heuristic      langgraph
------------------------------------------------------------------------------
duplicate_decision_exact/mean                             0.875          0.875
short_circuit_strategy/mean                                 0.0           0.75

# También revisé en http://localhost:5000 los experimentos
# incidentops-triage-evals e incidentops-dedup-evals, comparando
# las corridas de reglas vs agente lado a lado.
```
