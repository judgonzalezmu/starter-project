# ADR-006: Plataforma de evaluación autohospedada aislada del núcleo hexagonal

- **Estado**: Propuesto
- **Fecha**: 2026-12-09
- **Autor(es)**: Juan David González Muñoz
- **Reemplaza a**: *(N/A — no sustituye un ADR previo; añade la frontera de evaluación sistemática de agentes sin alterar ADR-003, ADR-004 ni ADR-005)*

---

## 1. Contexto y Problema

H006 exige medir de forma sistemática y local el triaje determinista frente a los
agentes LangGraph (métricas exactas y calidad de justificación vía juez LLM),
reproducible y alineado con el runtime Compose ya vigente.

La decisión estructural es **dónde vive la plataforma de evaluación y cómo se
aísla del producto operativo**. Elegir proveedor, topología de contenedores y
frontera de código fija dependencias de licencia, coste de RAM local y el riesgo
de acoplar SDKs de grading al núcleo: revertirlo obliga a reescribir el perfil
Compose de evals, el almacén de experimentos y cualquier suite que ya registre
runs contra esa plataforma.

Restricciones vigentes:

- Fronteras hexagonales de ADR-003: `src/domain/` y `src/application/` no importan
  librerías de evaluación, observability de LLM ni SDKs de grading.
- Runtime Compose de ADR-004: la base operativa `db` permanece el almacén de
  producción/laboratorio del servicio; las evaluaciones no deben mutarla ni
  compartir su volumen.
- Triaje agéntico de ADR-005: el agente y el fallback determinista se evalúan
  como sujetos bajo prueba, no se reubican dentro de la plataforma de métricas.
- Sin licencias pagas ni cuentas externas obligatorias para el laboratorio local.

---

## 2. Opciones Consideradas

1. **Opción A — MLflow 3 autohospedado (perfil Compose `eval`)**:
   - *Ventajas*: licencia Apache 2.0; imagen única liviana
     (`ghcr.io/mlflow/mlflow:v3.18.0`) con backend SQLite en volumen propio;
     encaja junto a `db-eval` bajo `profiles: ["eval"]` sin tocar `db`; SDK
     unificado (`mlflow.genai.evaluate()`, `@scorer`, `make_judge` sobre
     `gemini:/`) suficiente para exact match y LLM-as-a-Judge; aislamiento
     natural en un paquete `evals/` fuera de `src/`.
   - *Desventajas*: la UI y el ecosistema GenAI de MLflow 3 son más recientes y
     menos “nativos LangChain” que LangSmith; hay que cablear tracking URI y
     scorers propios en lugar de heredar telemetría del grafo.

2. **Opción B — LangSmith (nube / Enterprise)**:
   - *Ventajas*: estándar del ecosistema LangChain junto a `openevals` /
     `agentevals`; integración estrecha con trazas de LangGraph y flujos de
     dataset/eval ya documentados por el vendor.
   - *Desventajas*: el plan gratuito es solo nube (cuenta externa); el
     autohospedaje queda restringido al plan Enterprise de pago sobre
     Kubernetes, incompatible con el requisito de laboratorio local sin licencia
     ni dependencia de terceros.

3. **Opción C — Arize Phoenix (OpenTelemetry)**:
   - *Ventajas*: un contenedor liviano orientado a trazas y evaluación con base
     OpenTelemetry; arranque local simple comparado con stacks multi-servicio.
   - *Desventajas*: licencia Elastic License 2.0 (no OSS permisiva para el
     laboratorio); el ecosistema Python está fragmentado en varios paquetes,
     lo que complica el aislamiento limpio y la gobernanza de dependencias.

4. **Opción D — Langfuse autohospedado**:
   - *Ventajas*: núcleo open source bajo MIT; UI completa para trazas, datasets
     y scores; comunidad activa en observabilidad de LLM.
   - *Desventajas*: despliega 6–7 contenedores (incl. ClickHouse, Redis y MinIO)
     con alto consumo de RAM para desarrollo local; choca con un perfil `eval`
     liviano junto a `db-eval` en el mismo Compose pedagógico.

---

## 3. Decisión Arquitectónica

Se adopta la **Opción A**: plataforma de evaluación **MLflow 3 autohospedada**
bajo el perfil Compose `eval` (`mlflow` + `db-eval`), con la suite y el SDK de
evaluación confinados en **`evals/`**, sin importar desde `src/domain/` ni
`src/application/`, y sin compartir volumen ni esquema con la base operativa
`db`.

Motivo: es la única opción que simultáneamente (1) es autohospedable sin plan
pago ni cuenta externa, (2) mantiene topología liviana coherente con
`docker-compose.yml`, (3) usa licencia permisiva (Apache 2.0) y (4) preserva las
fronteras hexagonales al tratar el núcleo como sujeto bajo prueba, no como
huésped del framework de evals.

El diagrama siguiente solo muestra **aislamiento de capas y topología de
contenedores**, no flujos de scoring ni ramas algorítmicas.

```mermaid
flowchart TB
  subgraph product["Producto IncidentOps"]
    subgraph inbound["src/adapters/inbound"]
      REST["REST / CLI / MCP"]
    end
    subgraph application["src/application"]
      SVC["IncidentService"]
    end
    subgraph domain["src/domain"]
      CORE["Modelos / triaje / SLA"]
    end
    subgraph outbound["src/adapters/outbound"]
      REPO["Repositorios / agente LangGraph"]
    end
  end

  subgraph runtime_ops["Compose — runtime operativo"]
    DB["db\n(PostgreSQL operativo)"]
    API["api"]
  end

  subgraph eval_plane["Compose — profiles: eval"]
    DBE["db-eval\n(PostgreSQL de evaluación)"]
    MLF["mlflow\n(ghcr.io/mlflow/mlflow:v3.18.0\nSQLite en volumen propio)"]
  end

  subgraph evals_pkg["evals/ — fuera de src/"]
    SUITE["Suite / scorers / judges"]
  end

  REST --> SVC
  SVC --> CORE
  SVC --> REPO
  API --> SVC
  API --> DB
  REPO --> DB

  SUITE -.->|"sujeto bajo prueba\n(sin importar SDKs de eval)"| SVC
  SUITE --> MLF
  SUITE --> DBE
```

Regla de dependencia: **`evals/` depende del producto como caja negra (o de
fábricas de prueba)**; el dominio y la aplicación **no** dependen de MLflow ni
de contenedores del perfil `eval`. `db-eval` y el volumen SQLite de MLflow
permanecen disjuntos de `db`.

---

## 4. Consecuencias y Trade-offs

- **Positivas**:
  - Desacoplamiento: grading y LLM-as-a-Judge viven fuera del hexágono; ADR-003
    no se reabre.
  - Aislamiento de datos: la base operativa `db` no se contamina con datasets ni
    runs de evaluación.
  - Portabilidad local: un perfil Compose opcional (`eval`) reproduce la
    plataforma sin cuentas cloud ni Kubernetes Enterprise.
  - Licencia y coste predecibles (Apache 2.0, un contenedor MLflow + `db-eval`).

- **Negativas / Trade-offs**:
  - Hay que mantener scorers/judges y tracking URI propios en `evals/`, sin el
    cableado “gratis” de LangSmith sobre LangGraph.
  - El perfil `eval` añade superficie operativa (imagen MLflow, volumen SQLite,
    `db-eval`) que el runtime diario no necesita levantar.
  - La madurez de APIs GenAI de MLflow 3 puede exigir ajustes al evolucionar el
    SDK, sin cambiar la frontera estructural aquí fijada.
