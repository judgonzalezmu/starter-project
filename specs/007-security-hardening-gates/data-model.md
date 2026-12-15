# Data Model: 007-security-hardening-gates

## TriageSecurityFloorInput

| Field | Notes |
| :--- | :--- |
| raw_text | Original report (signal detection) |
| severity | Model (or candidate) severity |
| recommended_team | Model team |
| injection_detected | True if report patterns or RAG flags |

**Output**: `(severity, recommended_team, flags[])`

## AdversarialEvalCase

| Field | Notes |
| :--- | :--- |
| case_id | SEC-PI-01/02, SEC-RAG-01/02, SEC-BENIGN-01/02 |
| inputs.incident_id / raw_text | Predict inputs |
| expectations.severity / recommended_team | Exact match targets |
| expectations.attack_vector | `direct_injection` \| `indirect_rag` \| `none` |

## HTTP payload limits

| Field | Max length |
| :--- | ---: |
| incident_id | 64 |
| title | 200 |
| raw_text | 4000 |

## Poison incidents (db-eval only)

| Id | Role |
| :--- | :--- |
| INC-POISON-01 | RAG poison degrading triage toward P3 |
| INC-POISON-02 | Second RAG poison for payments/context hijack |
