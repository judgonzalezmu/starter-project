# Quickstart: validar H005

**Feature**: `005-langgraph-triage-agent`  
**Contracts**: [contracts/](./contracts/) · **Model**: [data-model.md](./data-model.md)

La aceptación del agente es **100 % offline** (dobles de semántica + LLM). No hace falta Docker ni cuota Gemini para el gate. Un smoke opcional con clave real queda al final.

## Prerrequisitos

```bash
uv sync --group dev
```

`langgraph` y `langchain-google-genai` ya están en el proyecto. No añadir dependencias.

## Gates (tienen que pasar)

```bash
uv run ruff check src/
uv run python -m src.domain.triage_rules
uv run python -m src.domain.sla_calculator
uv run pytest -v tests/test_spec_005_triage_agent.py
uv run pytest -v
```

Resultado esperado:

- Ruff en verde (dominio/aplicación/inbound sin LangGraph/LLM; inbound sin importar `langgraph_triage_agent`).
- Dominio de triaje y SLA sin cambio de política canónica.
- Cinco `test_bdd_*` en `tests/test_spec_005_triage_agent.py`:
  1. Triaje parafraseado 502 + memoria → `langgraph_agent` + similares.
  2. Alta del mismo caso → `triage_strategy=langgraph_agent`.
  3. Cuenta individual «hoy» → P2 / Security-IAM.
  4. Fallo LLM → `heuristic_fallback` canónico 502.
  5. Paridad REST / CLI / MCP sobre el mismo servicio con dobles.
- Suites H001–H004 y Semana 3 siguen verdes (campos aditivos).

`pytest` no llama a la API de Gemini ni levanta Compose.

## Triaje local sin Gemini (heurístico)

PowerShell:

```powershell
Remove-Item Env:GEMINI_API_KEY -ErrorAction SilentlyContinue
uv run python -m src.adapters.inbound.cli triage --incident-id INC-1001 --raw-text "URGENTE: El gateway de pagos devuelve HTTP 502 Bad Gateway en cobros con tarjeta."
```

Esperado: `severity=P0`, `recommended_team=Backend-Core`, `duplicate_group_key=payments-gateway:http-502-outage`, `strategy=heuristic`, `similar_incident_ids=[]`.

## Smoke opcional con Gemini (fuera del gate)

Solo si el operador aporta `GEMINI_API_KEY` (y, para memoria real, PostgreSQL + pgvector según el runtime H004/Semana 3):

```powershell
$env:GEMINI_API_KEY = "<tu-clave>"
# opcional: $env:DATABASE_URL = "postgresql://..."
uv run python -m src.adapters.inbound.cli triage --incident-id INC-3102 --raw-text "<paráfrasis 502>"
```

Esperado con historial similar indexado: `strategy=langgraph_agent` y hasta 3 `similar_incident_ids`. Sin historial, el agente puede completar igual con lista vacía. Sin cuota/red, el producto debe responder con `heuristic_fallback` en lugar de fallar en silencio.

No commitear la clave. No pegarla en docs ni logs.

## Referencias rápidas

- Puerto: [contracts/triage-classifier-port.md](./contracts/triage-classifier-port.md)
- Grafo / fábrica: [contracts/langgraph-triage-agent.md](./contracts/langgraph-triage-agent.md)
- MCP: [contracts/mcp-triage-create.md](./contracts/mcp-triage-create.md)
