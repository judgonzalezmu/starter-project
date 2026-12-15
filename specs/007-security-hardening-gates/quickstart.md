# Quickstart: 007-security-hardening-gates

## Offline gates

```bash
uv run ruff check src/ evals/ tests/
uv run ruff check --select S src/
uv run pytest -v tests/test_week5_spec_007.py tests/test_week5_security_edd.py
uv run pytest -v --cov=src/domain --cov=src/application --cov-report=term-missing --cov-fail-under=80
docker compose --profile eval config -q
```

## Live EDD (optional)

```bash
docker compose --profile eval up -d db-eval mlflow
uv run --env-file .env python -m evals.run_triage_security_eval --run-name triage_vulnerable_before
# after harden:
uv run --env-file .env python -m evals.run_triage_security_eval --run-name triage_hardened_after
```

Compare runs/traces at http://localhost:5000 → experiment `incidentops-triage-security-edd`.
