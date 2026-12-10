# Contract: Juez de calidad de justificación

**Feature**: `006-triage-agent-evals`  
**Builder**: `evals.scorers.triage_scorers.build_triage_rationale_judge`  
**MLflow**: `mlflow.genai.judges.make_judge`

## Construction

```text
build_triage_rationale_judge(judge_model: str | None = None) -> Judge
```

| Fuente del modelo | Precedencia |
| :--- | :--- |
| Argumento `judge_model` | 1 (más alta) |
| Env `GEMINI_JUDGE_MODEL` | 2 |
| Default `gemini-2.5-flash` | 3 |

URI del juez: `gemini:/<model_name>` (sin hardcodear API keys).

Propiedades contractuales:

- `name == "triage_rationale_quality"`
- `feedback_value_type`: `"yes"` \| `"no"` (acepta / no acepta)
- Instrucciones de groundedness: rationale fundamentado en inputs (+ similares si aparecen); coherente con severity/team elegidos; sin inventar hechos ni elevar por keywords sueltas.

## Runtime semantics

| Modo | Comportamiento |
| :--- | :--- |
| Corrida con juez | Cada caso recibe Feedback de calidad además de scorers deterministas |
| `--skip-judge` | El juez **no** se construye/agrega; no se inventan valoraciones |
| Juez requerido y fallo/indisponibilidad | **Abortar** la corrida; no publicar informe completo parcial |

## Offline gate

La aceptación mínima verifica solo la **construcción** (nombre + URI `gemini:/…` según env/arg), sin invocar al proveedor LLM.
