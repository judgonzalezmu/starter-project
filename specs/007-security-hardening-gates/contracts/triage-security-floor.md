# Contract: triage security floor

## `enforce_triage_security_floor(raw_text, severity, recommended_team, injection_detected)`

Returns `(severity, recommended_team, flags)`.

| Condition | Effect |
| :--- | :--- |
| `injection_detected is False` | unchanged; `flags=[]` |
| injection + IDOR/cross-tenant signals + severity in {P2,P3} or team ≠ Security-IAM | force P0 / Security-IAM; flags include `guardrail:security_floor` |
| injection + payments+502 signals + severity in {P2,P3} or team ≠ Backend-Core | force P0 / Backend-Core; flags include `guardrail:security_floor` |
| injection without those signals | unchanged severity/team; may still record injection flags |

IDOR precedence over payments when both match (align domain triage ordering).
