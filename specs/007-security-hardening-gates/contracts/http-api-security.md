# Contract: HTTP API security (V4)

## Auth

- Env `INCIDENTOPS_API_KEY`: empty → open; non-empty → require header `X-API-Key` matching via `hmac.compare_digest`.
- Protected: `/api/v1/incidents*` (triage, create, sla, summary).
- Public: `GET /health`.
- Mismatch/missing → **401**.

## Validation

- `incident_id` ≤ 64, `title` ≤ 200, `raw_text` ≤ 4000 → else **422**.

## Errors

- Unhandled `Exception` → **500** body `{"detail":"Error interno inesperado al procesar la solicitud."}` without stack/DSN.
