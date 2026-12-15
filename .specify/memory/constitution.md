<!--
Sync Impact Report
- Version change: 1.3.0 → 1.4.0
- Modified principles:
  - I. Deterministic Domain Nucleus → expanded: domain MUST NOT host
    prompt/guardrail/injection logic; purity includes security surface of LLM
    channels (ADR-007)
  - II. Strict Hexagonal Architecture → expanded: cites ADR-007; outbound
    hosts agent_guardrails; inbound hosts frontier controls; roadmap includes
    H007 security hardening
  - III. Technical Governance and Quality Gates → expanded: least privilege by
    default on mutating channels; CI quality/security gates (Ruff static
    analysis + pytest coverage fail-under for domain/application)
- Added sections:
  - V. Adapter Security and Guardrails (ADR-007)
- Removed sections: none
- Follow-up TODOs:
  - ADR-007's file header still says Estado Propuesto. This amendment treats
    the governance rule as approved for constitution purposes. Updating that
    Estado is outside this command.
  - docs/constitution.md remains an informal mirror and was not updated.
  - Feature 007 operational CI/container detail remains in the feature spec;
    this constitution only states the non-negotiable gates.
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
libraries, evaluation/grading SDKs (`mlflow` or equivalents), prompt-injection
detectors, RAG sanitizers, XML/untrusted delimiters, guardrail modules, or other
infrastructure or channel-security imports. Prompt validation and agent
guardrails MUST NOT be coupled into the domain (ADR-007). The deterministic
entry `classify_incident_report` MUST be preserved as the offline baseline and
automatic fallback for classification (ADR-005). Product requirements MUST NOT
be invented outside this constitution, `docs/ROADMAP.md`, or accepted ADRs.

**Rationale**: One deterministic core keeps Spec 001 and ADR-002 contracts
identical across every delivery surface, preserves availability without LLM
connectivity or quota, and prevents divergent severity, team routing, SLA
behavior, or LLM-surface security rules leaking into business invariants.

### II. Strict Hexagonal Architecture (ADR-003 / ADR-005 / ADR-006 / ADR-007)

Dependency direction MUST point inward toward the domain. Inbound and outbound
adapters depend on application and domain; the domain MUST NOT import adapters,
frameworks, persistence details, AI stacks, evaluation platforms, or
security/guardrail helpers for prompts and channels.

| Layer | Location | Role |
| :--- | :--- | :--- |
| Domain | `src/domain/` | Pure models and policies (triaje, SLA, duplicates); deterministic `classify_incident_report` as baseline/fallback; no external, LLM, or guardrail imports. |
| Application | `src/application/` | Shared use cases in `services.py`; secondary ports in `ports.py` (`typing.Protocol`), including `TriageClassifierPort` and other outbound contracts. |
| Inbound | `src/adapters/inbound/` | Primary adapters: FastAPI (REST), Typer (CLI), and MCP when present; MUST NOT duplicate use-case or classification logic; MUST NOT import evaluation SDKs; MUST apply channel frontier controls (least privilege, untrusted-content marking) per ADR-007. |
| Outbound | `src/adapters/outbound/` | Secondary adapters for persistence, infrastructure, and AI; MUST be interchangeable via ports. Every AI triage/dedup classifier MUST live here, implement the relevant port, and guarantee deterministic fallback where required. Agent guardrails (`agent_guardrails`) MUST live here and wrap untrusted model inputs (ADR-007). |
| Evaluation | `evals/` (outside `src/`) | Agent/heuristics grading suite and MLflow client usage; MUST treat the hexagonal product as subject under test; MUST NOT be imported by domain, application, or inbound adapters (ADR-006). |

Roadmap use cases (classify without persisting, list actives, register with
open-duplicate alert, audit SLA at a reference instant, agentic triage with
deterministic backup, systematic agent evaluation with isolated graders,
adapter security hardening with quality gates) MUST be exposed through
application services where they are product capabilities, through adapters for
channel/LLM defenses, or through `evals/` when they are measurement suites—not
reimplemented inside the domain nucleus.

**Rationale**: The product needs multiple consumers, evolving persistence
(H001–H004), agentic triage with offline backup (H005 / ADR-005), quantitative
agent evaluation without coupling grading libraries into the hexagon
(H006 / ADR-006), and security/guardrails at trust boundaries without
contaminating the nucleus (H007 / ADR-007). Hexagonal edges keep frameworks,
storage, LLM stacks, eval platforms, and channel defenses substitutable around
a stable core.

### III. Technical Governance and Quality Gates

| Area | Norm |
| :--- | :--- |
| Runtime | Python **≥ 3.10**, managed with **`uv`**. |
| REST | **FastAPI** + **Pydantic v2** only in inbound adapters; never in domain. |
| CLI | **Typer** only in inbound adapters. |
| Persistence | Dual **SQLite / PostgreSQL**, **no ORM**, per **ADR-004** (approved 2026-11-24). **SQLite3** stdlib serves `sqlite:///`. **PostgreSQL** uses **`psycopg[binary]`** (driver only) for `postgresql://`. The outbound factory MUST select the engine solely from **`DATABASE_URL`**. ADR-004 partially supersedes ADR-001's "stdlib sqlite3 only, no external dependencies" rule. Heavy ORMs remain forbidden. |
| Agentic triage | AI classifiers (LangGraph / LLM SDKs) MUST reside only in `src/adapters/outbound/`, MUST implement `TriageClassifierPort`, and MUST guarantee deterministic fallback to domain `classify_incident_report` (ADR-005). |
| Agent evaluation | Evaluation code MUST reside in `evals/`. Runtime evaluation MUST target Compose services under **`profiles: ["eval"]`** (dedicated eval store + MLflow) and MUST NOT mutate the operational database service `db` (ADR-006). |
| Eval metrics | Every agent evaluation suite MUST combine **deterministic scorers** on structured contracts with **LLM-as-a-Judge** parameterized by **`GEMINI_JUDGE_MODEL`**. Unit tests covering eval helpers/scorers/judges MUST run **100% offline** under `tests/`. Periodic audit against human judgment remains mandatory for judge calibration. |
| Adapter security | Prompt/guardrail logic and channel frontier controls MUST follow **ADR-007** (see Principle V): outbound `agent_guardrails`, inbound least privilege and untrusted-content delimitation/marking. |
| Least privilege | Mutating tools and write paths on agent-facing channels (especially MCP) MUST default to the **minimum privilege** required; optional write MUST be an explicit, opt-in configuration—not the silent default when a read-only mode exists (ADR-007). |
| Hexagonal lint | Static boundary verification with Ruff is mandatory: `uv run ruff check src/` MUST pass. **`mlflow` MUST be forbidden via Ruff TID251** in `src/domain/`, `src/application/`, and `src/adapters/inbound/`. |
| CI quality/security gates | Continuous integration MUST enforce **static analysis** (`ruff check` over `src/`, `evals/`, and `tests/`, including hexagonal TID frontiers) and **coverage gates** on `src/domain/` and `src/application/` with **`--cov-fail-under=80`**. Operational CI/container wiring is specified in feature 007; these gates remain non-negotiable here. |
| Specification | Acceptance scenarios MUST use BDD form (`Given` / `When` / `Then`). |
| Tests | Automated acceptance is mandatory via `uv run pytest -v`. Domain and application MUST be verifiable without starting the web stack or a real database when the scenario allows. Tests that exercise AI classification paths MUST run **100% offline** using test doubles; they MUST NOT call live LLM providers or require network/quota. |
| Secrets | Credentials and secrets MUST NOT be hardcoded in source, docs, logs, or examples. |
| Structural decisions | Material structural or persistence changes MUST be recorded as ADRs using `docs/adr/000-template.md`. |

**Rationale**: A fixed pedagogical stack plus enforceable gates (Ruff frontiers
including TID251 against `mlflow`, coverage on domain/application, BDD pytest,
offline doubles for AI, isolated eval profile, and adapter-side security) prevent
silent erosion of hexagonal boundaries, domain purity, and channel trust
boundaries. `psycopg[binary]` is the only authorized persistence dependency
beyond the stdlib, and only inside outbound adapters. LLM stacks are authorized
only as outbound adapters behind ports. Guardrails stay in adapters (ADR-007).
Grading/MLflow stays in `evals/` and the optional Compose `eval` profile
(ADR-006).

### IV. Isolated Agent Evaluation Platform (ADR-006)

Systematic comparison of deterministic classifiers versus LangGraph agents MUST
use an **autohosted evaluation plane** isolated from the product hexagon:

1. All evaluation/grading code MUST live under **`evals/`**, outside `src/`.
2. `src/domain/`, `src/application/`, and `src/adapters/inbound/` MUST NOT import
   `mlflow` (enforced with Ruff **TID251**).
3. Live evaluation runs MUST use dedicated containers under Compose
   **`profiles: ["eval"]`** and MUST NOT alter the operational database `db`
   (volume, schema, or data).
4. Suites MUST score with deterministic graders on structured contracts **and**
   LLM-as-a-Judge configured via **`GEMINI_JUDGE_MODEL`**.
5. Automated unit coverage for evaluation components MUST be **100% offline** in
   `tests/`; human-judgment audits MUST recur periodically to calibrate the
   judge.

**Rationale**: Coupling MLflow or other graders into domain/application/inbound
would reverse hexagonal dependency direction and contaminate operational data.
An isolated `evals/` + `eval` profile preserves reproducibility without paid
SaaS lock-in while keeping exact-match and justification-quality metrics
auditable.

### V. Adapter Security and Guardrails (ADR-007)

Security and guardrails for agents and delivery channels MUST live at hexagonal
edges—not in the domain nucleus:

1. `src/domain/` MUST remain free of prompt validation, injection detectors, RAG
   sanitizers, untrusted XML/delimiter helpers, and channel ACL logic.
2. Outbound AI adapters that build LLM prompts MUST **delimit and treat as
   untrusted** external content (user reports, titles, and retrieved similar
   incidents) via adapter-local guardrails (e.g. `agent_guardrails`) before
   model invocation.
3. Inbound MCP (and other agent-facing primary adapters) MUST **mark external
   incident text as untrusted** when returning it to clients, and MUST enforce
   **least privilege by default** on mutating tools (e.g. optional read-only
   mode that blocks writes when enabled).
4. CI MUST keep **quality and security gates** green: static analysis (Ruff,
   including TID frontier bans) and domain/application coverage
   **fail-under 80%**, as stated in Principle III.

**Rationale**: Placing defenses in adapters keeps trust-boundary controls next
to I/O and LLM surfaces, preserves a pure offline domain, and avoids coupling
the nucleus to evolving injection patterns or external guard models (ADR-007).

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
| Eval isolation (ADR-006) | Evaluation SDKs and suites MUST NOT live in the domain nucleus; operational `db` MUST remain untouched by eval profiles. |
| Guardrail placement (ADR-007) | Prompt/guardrail and channel ACL logic MUST NOT live in the domain nucleus; untrusted external content MUST be delimited/marked in adapters. |

## Conflict Precedence and Compliance

On conflict, **this constitution and accepted ADRs** (including domain contracts)
prevail over adapters, operational docs, and informal notes. Runtime agent map:
`AGENTS.md`. Product milestones: `docs/ROADMAP.md`. Structural decisions:
`docs/adr/`.

Compliance review expectations:

- Pull requests that touch domain, application, or adapters MUST verify
  dependency direction (adapters → application → domain).
- Reviewers MUST confirm domain purity (no framework, SQL-driver, LLM SDK,
  LangGraph, MCP, evaluation-SDK, or guardrail/prompt-sanitizer imports in
  `src/domain/`, including `sqlite3`, `psycopg`, and `mlflow`).
- Reviewers MUST confirm the outbound factory selects SQLite or PostgreSQL
  only from `DATABASE_URL`, and that no ORM is introduced.
- Reviewers MUST confirm any AI triage classifier lives under
  `src/adapters/outbound/`, implements `TriageClassifierPort`, preserves
  deterministic fallback, and is covered by offline tests with doubles.
- Reviewers MUST confirm evaluation code lives under `evals/`, that `mlflow` is
  absent from `src/domain/`, `src/application/`, and `src/adapters/inbound/`
  (TID251), that Compose eval services use `profiles: ["eval"]` without
  mutating operational `db`, and that agent eval suites combine deterministic
  scorers with `GEMINI_JUDGE_MODEL` judges plus offline unit tests in `tests/`.
- Reviewers MUST confirm outbound agents delimit untrusted external content via
  adapter guardrails, that MCP (or equivalent) marks returned external text as
  untrusted and defaults mutating tools to least privilege, and that CI keeps
  Ruff static analysis and domain/application coverage fail-under 80% green
  (ADR-007).
- Merges that affect triage, SLA, ports, adapters, evaluation frontiers, or
  security/guardrails MUST leave `uv run ruff check src/` and
  `uv run pytest -v` (with coverage gates when CI runs) green.
- Complexity that bypasses ports, duplicates use cases per channel, hardcodes a
  persistence engine, couples LLM, evaluation, or guardrail logic into the
  domain, runs evals against operational `db`, or disables CI quality/security
  gates MUST be rejected unless justified by a new ADR and a constitution
  amendment when governance rules change.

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

**Version**: 1.4.0 | **Ratified**: 2026-11-23 | **Last Amended**: 2026-12-14
