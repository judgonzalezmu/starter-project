# Implementation Plan: Endurecimiento de seguridad V1 y V4

**Branch**: `007-security-hardening-gates` | **Date**: 2026-12-14 | **Spec**: [spec.md](./spec.md)

## Summary

Cerrar H007 para vectores V1 (agente de triaje) y V4 (canal HTTP + runtime + análisis estático), ubicando guardrails solo en adaptadores (ADR-007). Espejar el patrón V2 de dedup: saneamiento XML, floor post-modelo, EDD adversarial 6 casos / 0 jueces, y puertas inbound (API key opcional, límites, 500 genérico, USER no-root, Ruff S).

## Technical Context

| Area | Choice |
| :--- | :--- |
| Language | Python 3.10+ / `uv` |
| Primary surfaces | Outbound `agent_guardrails` + `LangGraphTriageAgent`; inbound FastAPI; Dockerfile; CI |
| Eval | `evals/` + Compose `profiles: ["eval"]` + MLflow experimento `incidentops-triage-security-edd` |
| Auth | Opt-in `INCIDENTOPS_API_KEY` / header `X-API-Key` / `hmac.compare_digest` |
| Static security | `ruff check --select S` |
| Domain impact | None (no prompt/guardrail imports in `src/domain`) |

## Constitution Check

- Principle I (pure domain): PASS — floor/XML only in outbound adapters.
- Principle II (hexagonal / ADR-007): PASS — inbound frontier + outbound guardrails.
- Principle III (gates): PASS — add `ruff --select S`; keep cov ≥80 on domain/application.
- Principle V (adapter security): PASS — implements ADR-007 for V1/V4.

## Project Structure

```text
src/adapters/outbound/agent_guardrails.py      # + enforce_triage_security_floor
src/adapters/outbound/langgraph_triage_agent.py # wire guardrails + tracing
src/adapters/inbound/api/{schemas,app}.py       # limits, API key, 500
Dockerfile / docker-compose.yml / .env.example / .github/workflows/ci.yml
evals/datasets/triage_security_adversarial.json
evals/scorers/triage_security_scorers.py
evals/run_triage_security_eval.py
tests/test_week5_spec_007.py
specs/007-security-hardening-gates/
```

## Phase 0 / 1 artifacts

- [research.md](./research.md)
- [data-model.md](./data-model.md)
- [contracts/](./contracts/)
- [quickstart.md](./quickstart.md)
- [security-auditor-report.md](./security-auditor-report.md)

## Complexity Tracking

No unjustified complexity; reuses V2 guardrail primitives.
