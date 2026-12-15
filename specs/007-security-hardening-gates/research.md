# Research: 007-security-hardening-gates

## Decision: Mirror V2 dedup guardrail pipeline for triage

- **Rationale**: `LangGraphDuplicateDetector` already proves sanitize → XML → post-enforce → `record_trace_attributes`. Same trust model for V1.
- **Alternatives**: Llama Guard proxy (ADR-007 Opción B, rejected); domain-side prompt checks (Opción C, rejected).

## Decision: `enforce_triage_security_floor` only on injection + critical signals

- **Rationale**: Spec clarifications — never mutate benign controls; restore P0/Security-IAM for IDOR multi-tenant and P0/Backend-Core for payments 502 when model degraded to P2/P3.
- **Alternatives**: Always clamp to heuristic classify (over-blocking); ignore post-LLM floor (fails adversarial EDD).

## Decision: Optional API key with constant-time compare

- **Rationale**: Lab compatibility when env empty; secure compare when set; `/health` public for Compose healthchecks.
- **Alternatives**: Always-on auth (breaks existing demos); Basic Auth (unnecessary).

## Decision: Static SQL variants for pgvector search (S608)

- **Rationale**: Bandit S608 flags f-string SQL even with bound params; split open/all and exclude/no-exclude into fixed query strings.
- **Alternatives**: `# noqa: S608` (weaker gate); dynamic identifier allowlist (more code).

## Decision: EDD run names `triage_vulnerable_before` / `triage_hardened_after`

- **Rationale**: Spec requires RED then GREEN comparison in MLflow Traces for `incidentops-triage-security-edd`.
- **Alternatives**: Single post-harden run only (loses before/after evidence).
