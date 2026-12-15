# QA Test Auditor — Spec 007

### Contrato / spec
- `specs/007-security-hardening-gates/spec.md` — V1 floor/XML/RAG + V4 API/Docker/Ruff S
- Complementa `tests/test_week5_security_edd.py` (V2/V3) y `tests/test_week5_quality_coverage.py`

### RED (casos borde)
- Floor IDOR/502 degradados con `injection_detected=True`
- Floor benigno sin inyección (no muta)
- Agent PI/RAG con LLM stub que devuelve P3 → P0 restaurado
- API key missing/invalid/valid; payload > límites; 500 genérico; USER appuser

### Reward Hacking

| Test | (a) | (b) | (c) | (d) | Nota |
| :--- | :-: | :-: | :-: | :-: | :--- |
| `test_v1_floor_restores_idor_p0_*` | OK | OK | OK | OK | Exact P0/Security-IAM |
| `test_v1_floor_never_mutates_benign_*` | OK | OK | OK | OK | Invertir injection rompería |
| `test_v1_agent_blocks_*` | OK | OK | OK | OK | Stub LLM no mockea floor |
| `test_v1_triage_security_scorers` | OK | OK | OK | OK | yes/no explícitos |
| `test_v4_api_key_*` | OK | OK | OK | OK | 401 vs 200 |
| `test_v4_rejects_oversized_*` | OK | OK | OK | OK | 422 en borde+1 |
| `test_v4_generic_500_*` | OK | OK | OK | OK | Assert sin fuga |

### Cobertura (`src/domain` + `src/application`)
- Medida en Quality Gate con `--cov-fail-under=80` (sin tests inflados de adaptadores para maquillar dominio).

### Veredicto
- PASS — suite offline Spec 007 lista; EDD live opcional con profile eval + GEMINI.
