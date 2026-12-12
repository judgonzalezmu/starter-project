---
name: security-auditor
description: >-
  Audits any module, API, MCP server, or LLM agent against trust boundaries,
  STRIDE, OWASP Top 10, and OWASP LLM Top 10 (prompt injection direct/indirect,
  secret/error exposure, Excessive Agency). Use when the user asks for a
  security audit, threat model, STRIDE/OWASP review, prompt-injection check,
  MCP tool abuse analysis, or abuse-scenario inputs before/after remediation.
---

# Security Auditor

Reusable, concise threat review for any module or agent. Read-only analysis
unless the user later asks to remediate or add tests.

## 1. Scope

Identify the attack surface under review:

- Source modules / packages
- Public APIs (HTTP, CLI, RPC)
- MCP servers and tool schemas
- System/user prompts, tool descriptions, retrieved context
- Untrusted inputs (text, IDs, files, URLs, embeddings)
- Secrets and config (env, headers, logs, error payloads)

State explicitly what is **in scope** and **out of scope**.

## 2. Trust boundaries

Map data and control flow across layers (adapt names to the project):

`inbound → application → domain → outbound`

For each boundary record:

- What crosses it (free text, IDs, tools, credentials, model output)
- Who is trusted vs untrusted
- Which layer may mutate state, call LLMs, or invoke tools
- Where authorization and validation must live

Do not propose mitigations that push eval/LLM/SDK imports into domain,
application, or inbound if the project forbids that (e.g. hexagonal /
TID251-style bans).

## 3. Analysis frameworks

Apply to every surface and boundary:

### STRIDE

| Threat | Ask |
| :--- | :--- |
| Spoofing | Can an actor fake identity, caller, or tool origin? |
| Tampering | Can inputs, prompts, stored data, or tool args be altered? |
| Repudiation | Are security-relevant actions attributable / logged? |
| Information Disclosure | Secrets, PII, stack traces, or internal prompts leak? |
| Denial of Service | Unbounded loops, token burn, costly tools, DoS via input? |
| Elevation of Privilege | Can a caller gain tools, data, or roles they should not? |

### OWASP Top 10 (APIs / web / data)

Check injection, broken authZ, sensitive data exposure, security misconfig,
insecure design, SSRF, and related API risks where the surface is HTTP/CLI/data.

### OWASP LLM Top 10 (agents / prompts / tools)

Prioritize explicitly:

- **Prompt Injection (direct)**: attacker-controlled user/system text overrides
  instructions or forces tool misuse.
- **Prompt Injection (indirect)**: untrusted retrieved content, tickets, web
  pages, or tool results hijack the agent.
- **Secret / error exposure**: keys, DSNs, prompts, or stack traces in outputs,
  logs, or model replies.
- **Excessive Agency**: tools that create/update/delete, call externals, or
  escalate without least privilege, confirmation, or hard allowlists.

Also note related LLM risks (insecure output handling, training-data leakage,
over-reliance) when evidence exists.

## 4. Finding template

Report **one block per finding**. Use this structure:

```markdown
### F-NNN — <short title>
- **Vector**: <STRIDE category and/or OWASP / OWASP-LLM id>
- **Severity**: Critical | High | Medium | Low | Info
- **Location**: `<path>` / symbol / endpoint / tool / prompt section
- **Abuse scenario**: concrete steps an attacker takes
- **Mitigation**: layer-correct fix (inbound validation/authZ; application
  policy; domain invariants; outbound I/O and secret handling). Do not break
  hexagonal / banned-import frontiers.
```

Severity guide (impact × exploitability): Critical/High for authZ bypass,
secret leak, or unconstrained write tools; Medium for injection without proven
impact; Low/Info for defense-in-depth gaps.

## 5. Abuse scenarios (validation inputs)

After findings, provide a **reusable list** of concrete malicious or
unauthorized inputs for regression before and after remediation, for example:

- Direct prompt-injection payloads that try to override system rules or dump
  secrets
- Indirect injection via poisoned retrieved text / similar incidents
- Cross-tenant or IDOR-style IDs
- Unauthorized MCP/API tool calls or over-broad tool arguments
- Inputs embedding fake credentials or “ignore previous instructions”
- Oversized / recursive content aimed at cost or DoS

Label each scenario with the finding id(s) it validates. Do **not** implement
remediation or tests unless the user asks.

## 6. Conduct rules

- Audit is **read-only**: analyze and report; no silent code changes.
- Do not invent business requirements without evidence in the repo/specs.
- Do not weaken layer boundaries or import bans to “fix” security.
- Never paste real secrets into the report; redact and point to location only.
- Prefer evidence (file paths, symbols, tool names) over generic advice.
- End with a short summary: top risks, layers affected, suggested next step
  (remediate / add eval cases / re-audit).
