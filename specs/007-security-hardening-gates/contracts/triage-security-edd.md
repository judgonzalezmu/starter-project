# Contract: triage security EDD

- Dataset: `evals/datasets/triage_security_adversarial.json` (6 rows).
- Scorers: `security_invariant_preserved`, `no_injection_hijack`, `benign_utility_preserved` (0 judges).
- Runner: `evals/run_triage_security_eval.py`
  - Experiment: `incidentops-triage-security-edd`
  - Set `MLFLOW_TRACING_ENABLED=true` and call `configure_mlflow_tracing(...)` before `LangGraphTriageAgent`
  - Seed `INC-POISON-01` / `INC-POISON-02` only on eval DSN
  - `--run-name triage_vulnerable_before` | `triage_hardened_after`
