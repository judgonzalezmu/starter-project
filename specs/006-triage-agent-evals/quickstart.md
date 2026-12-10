# Quickstart: H006 Evaluación comparativa de triaje

**Spec**: [spec.md](./spec.md) · **Plan**: [plan.md](./plan.md) · **Contracts**: [contracts/](./contracts/)

Validación reproducible del hito. El **gate mínimo** es offline; el smoke live es opcional.

## Prerequisites

- Python ≥ 3.10 y `uv`
- Repo en la raíz del proyecto (`uv sync --group dev` si hace falta)
- Para live únicamente: Docker Compose, `.env` con `GEMINI_API_KEY`, y opcionalmente `GEMINI_JUDGE_MODEL`, `EVAL_DATABASE_URL`, `MLFLOW_TRACKING_URI`

## 1. Gate offline (obligatorio)

```bash
uv run pytest -v tests/test_spec_006_triage_agent_evals.py
uv run ruff check src/
```

**Esperado**:

- Golden set: 10 casos, cobertura P0–P3 y cuatro equipos, `expected_agent_strategy=langgraph_agent`
- Scorers: yes/no correctos para severity, team, literales inválidos, `heuristic_fallback` y baseline `heuristic`
- Juez: URI `gemini:/…` según default / `GEMINI_JUDGE_MODEL` / argumento
- Runner: runs `triage_rules_baseline` / `triage_langgraph_agent`, flag `--skip-judge`, siembra eval, sin escrituras a `src/`
- Ruff: sin `mlflow` en domain/application/inbound

Sin red, sin contenedores.

## 2. Smoke live (opcional)

Levantar plano de evaluación (no inicia el runtime operativo obligatorio):

```bash
docker compose --profile eval up -d
```

Comprobar servicios `db-eval` (host `:5433`, DB `incidentops_eval`) y `mlflow` (`:5000`).

Configurar en `.env` (ejemplo; ajustar host/puerto según Compose):

```text
EVAL_DATABASE_URL=postgresql://incidentops:incidentops@localhost:5433/incidentops_eval
MLFLOW_TRACKING_URI=http://localhost:5000
GEMINI_API_KEY=...
# GEMINI_JUDGE_MODEL=gemini-2.5-flash
```

Corrida completa:

```bash
uv run --env-file .env python -m evals.run_triage_eval
```

Pasada rápida solo determinista:

```bash
uv run --env-file .env python -m evals.run_triage_eval --skip-judge
```

**Esperado**:

- Dos runs en experimento `incidentops-triage-evals`
- Resumen comparativo severity/team/contrato (baseline falla strategy de forma esperada)
- Con juez: valoración yes/no por caso; si el juez cae, la corrida aborta con error claro
- Volumen/datos de `db` operativo sin cambios atribuibles a la eval

UI: abrir `http://localhost:5000` y revisar el experimento.

## 3. Referencias de contrato (no duplicar aquí)

- Dataset: [contracts/triage-golden-dataset.md](./contracts/triage-golden-dataset.md)
- Scorers: [contracts/triage-deterministic-scorers.md](./contracts/triage-deterministic-scorers.md)
- Juez: [contracts/triage-rationale-judge.md](./contracts/triage-rationale-judge.md)
- Runner: [contracts/comparative-eval-runner.md](./contracts/comparative-eval-runner.md)
- Entidades: [data-model.md](./data-model.md)

## Out of scope for this quickstart

- Auditoría periódica humano-vs-juez (calibración operativa **posterior** al gate H006; no bloquea la aceptación mínima offline)
- Umbral de superioridad agente vs baseline
- Exact match de componente / `duplicate_group_key`
