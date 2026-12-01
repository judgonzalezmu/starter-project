<!--
Sync Impact Report
- Version change: 1.1.0 → 1.2.0
- Modified principles:
  - I. Deterministic Domain Nucleus → expanded: domain MUST stay free of LLM
    SDKs, LangGraph, and MCP; `classify_incident_report` remains deterministic
    fallback (ADR-005)
  - II. Strict Hexagonal Architecture → expanded: `TriageClassifierPort` in
    application; AI classifiers MUST live only in outbound adapters with
    guaranteed deterministic fallback
  - III. Technical Governance and Quality Gates → expanded: AI-classifier
    automated tests MUST run 100% offline via test doubles
- Added sections: none
- Removed sections: none
- Follow-up TODOs:
  - ADR-005's file header still says Estado Propuesto. This amendment treats
    the governance rule as approved for constitution purposes. Updating that
    Estado is outside this command.
  - docs/constitution.md remains an informal mirror and was not updated.
-->

# IncidentOps Constitution

## Core Principles

### I. Deterministic Domain Nucleus (NON-NEGOTIABLE)

Business rules MUST live exactly once in the domain nucleus under `src/domain/`,
in `models.py`, `triage_rules.py`, and `sla_calculator.py`. Adapters (REST, CLI,
MCP, persistence, AI classifiers, or any other channel) MUST NOT reimplement
triage, SLA evaluation, lifecycle states, or duplicate grouping. Domain modules
MUST remain 100% pure and deterministic: no FastAPI, Typer, Pydantic transport
schemas, SQL drivers (`sqlite3`, `psycopg`), LLM SDKs, LangGraph, MCP client
libraries, or other infrastructure imports. The deterministic entry
`classify_incident_report` MUST be preserved as the offline baseline and
automatic fallback for classification (ADR-005). Product requirements MUST NOT
be invented outside this constitution, `docs/ROADMAP.md`, or accepted ADRs.

**Rationale**: One deterministic core keeps Spec 001 and ADR-002 contracts
identical across every delivery surface, preserves availability without LLM
connectivity or quota, and prevents divergent severity, team routing, or SLA
behavior.

### II. Strict Hexagonal Architecture (ADR-003 / ADR-005)

Dependency direction MUST point inward toward the domain. Inbound and outbound
adapters depend on application and domain; the domain MUST NOT import adapters,
frameworks, persistence details, or AI stacks.

| Layer | Location | Role |
| :--- | :--- | :--- |
| Domain | `src/domain/` | Pure models and policies (triage, SLA, duplicates); deterministic `classify_incident_report` as baseline/fallback; no external imports. |
| Application | `src/application/` | Shared use cases in `services.py`; secondary ports in `ports.py` (`typing.Protocol`), including `TriageClassifierPort` and other outbound contracts. |
| Inbound | `src/adapters/inbound/` | Primary adapters: FastAPI (REST), Typer (CLI), and MCP when present; MUST NOT duplicate use-case or classification logic. |
| Outbound | `src/adapters/outbound/` | Secondary adapters for persistence, infrastructure, and AI; MUST be interchangeable via ports. Every AI triage classifier MUST live here, implement `TriageClassifierPort`, and guarantee deterministic fallback to the domain rules path. |

Roadmap use cases (classify without persisting, list actives, register with open-duplicate alert, audit SLA at a reference instant, agentic triage with deterministic backup) MUST be exposed through application services, not reimplemented per channel.

**Rationale**: The product needs multiple consumers, evolving persistence
(H001–H004), and agentic triage with offline backup (H005 / ADR-005).
Hexagonal edges keep frameworks, storage, and LLM stacks substitutable around a
stable core.

### III. Technical Governance and Quality Gates

| Area | Norm |
| :--- | :--- |
| Runtime | Python **≥ 3.10**, managed with **`uv`**. |
| REST | **FastAPI** + **Pydantic v2** only in inbound adapters; never in domain. |
| CLI | **Typer** only in inbound adapters. |
| Persistence | Dual **SQLite / PostgreSQL**, **no ORM**, per **ADR-004** (approved 2026-11-24). **SQLite3** stdlib serves `sqlite:///`. **PostgreSQL** uses **`psycopg[binary]`** (driver only) for `postgresql://`. The outbound factory MUST select the engine solely from **`DATABASE_URL`**. ADR-004 partially supersedes ADR-001's "stdlib sqlite3 only, no external dependencies" rule. Heavy ORMs remain forbidden. |
| Agentic triage | AI classifiers (LangGraph / LLM SDKs) MUST reside only in `src/adapters/outbound/`, MUST implement `TriageClassifierPort`, and MUST guarantee deterministic fallback to domain `classify_incident_report` (ADR-005). |
| Hexagonal lint | Static boundary verification with Ruff is mandatory: `uv run ruff check src/` MUST pass. |
| Specification | Acceptance scenarios MUST use BDD form (`Given` / `When` / `Then`). |
| Tests | Automated acceptance is mandatory via `uv run pytest -v`. Domain and application MUST be verifiable without starting the web stack or a real database when the scenario allows. Tests that exercise AI classification paths MUST run **100% offline** using test doubles; they MUST NOT call live LLM providers or require network/quota. |
| Secrets | Credentials and secrets MUST NOT be hardcoded in source, docs, logs, or examples. |
| Structural decisions | Material structural or persistence changes MUST be recorded as ADRs using `docs/adr/000-template.md`. |

**Rationale**: A fixed pedagogical stack plus enforceable gates (Ruff frontiers,
BDD pytest, offline doubles for AI) prevent silent erosion of hexagonal
boundaries and domain purity. `psycopg[binary]` is the only authorized
persistence dependency beyond the stdlib, and only inside outbound adapters.
LLM stacks are authorized only as outbound triage adapters behind
`TriageClassifierPort`.

## Domain Business Invariants

These invariants are non-negotiable contracts of the deterministic nucleus. Changes
require an explicit constitution amendment and, when structural, an ADR.

| Topic | Invariant |
| :--- | :--- |
| Severity | `P0` \| `P1` \| `P2` \| `P3` (`Literal`, not Enum). Triage by **impact/scope**, not loose keywords. |
| SLA (ADR-002) | P0/P1: **24/7**. P2/P3: business hours **Mon–Fri `[08:00, 18:00)`**. Accumulate seconds and truncate to minutes **once**. |
| Escalation | **75%** budget threshold only if the incident is **not** `RESOLVED` and **not** `breached`. |
| Instants | `resolved_at` takes priority over `reference_time` when evaluating SLA. |
| States | `OPEN`, `IN_PROGRESS`, `ESCALATION_REQUIRED`, `RESOLVED`. |
| Teams | Only: `Backend-Core`, `Platform-SRE`, `Data-DBA`, `Security-IAM`. |
| Duplicates | Canonical `duplicate_group_key` lives in domain (e.g. payments 502, large-dataset); external layers MUST NOT invent parallel keys. |
| Triage fallback (ADR-005) | Deterministic `classify_incident_report` remains the offline baseline and automatic fallback; AI classifiers MUST NOT replace or delete that domain path. |

## Conflict Precedence and Compliance

On conflict, **this constitution and accepted ADRs** (including domain contracts)
prevail over adapters, operational docs, and informal notes. Runtime agent map:
`AGENTS.md`. Product milestones: `docs/ROADMAP.md`. Structural decisions:
`docs/adr/`.

Compliance review expectations:

- Pull requests that touch domain, application, or adapters MUST verify
  dependency direction (adapters → application → domain).
- Reviewers MUST confirm domain purity (no framework, SQL-driver, LLM SDK,
  LangGraph, or MCP imports in `src/domain/`, including `sqlite3` and `psycopg`).
- Reviewers MUST confirm the outbound factory selects SQLite or PostgreSQL
  only from `DATABASE_URL`, and that no ORM is introduced.
- Reviewers MUST confirm any AI triage classifier lives under
  `src/adapters/outbound/`, implements `TriageClassifierPort`, preserves
  deterministic fallback, and is covered by offline tests with doubles.
- Merges that affect triage, SLA, ports, or adapters MUST leave
  `uv run ruff check src/` and `uv run pytest -v` green.
- Complexity that bypasses ports, duplicates use cases per channel, hardcodes a
  persistence engine, or couples LLM SDKs into the domain MUST be rejected
  unless justified by a new ADR and a constitution amendment when governance
  rules change.

## Governance

This constitution supersedes conflicting project practices for IncidentOps
governance. Amendments MUST:

1. Update `.specify/memory/constitution.md` with declarative, testable rules.
2. Bump **Version** using semantic versioning:
   - **MAJOR**: backward-incompatible removal or redefinition of principles.
   - **MINOR**: new principle/section or materially expanded guidance.
   - **PATCH**: clarifications, wording, or non-semantic refinements.
3. Keep **Ratified** as the original adoption date; set **Last Amended** to the
   amendment date (`YYYY-MM-DD`).
4. Record structural follow-through in ADRs when the change alters architecture,
   persistence, or domain calculation policy.

Guidance for day-to-day implementation remains in `AGENTS.md`; this document
defines non-negotiable rules those guides MUST NOT contradict.

**Version**: 1.2.0 | **Ratified**: 2026-11-23 | **Last Amended**: 2026-11-30
