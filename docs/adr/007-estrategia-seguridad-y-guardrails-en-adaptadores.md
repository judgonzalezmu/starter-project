# ADR-007: Estrategia de seguridad y guardrails en adaptadores

- **Estado**: Propuesto
- **Fecha**: 2026-12-14
- **Autor(es)**: Juan David González Muñoz
- **Reemplaza a**: *(N/A — no sustituye un ADR previo; fija únicamente dónde viven
  guardrails y controles de frontera frente a agentes y canales, sin alterar
  ADR-003, ADR-005 ni ADR-006)*

---

## 1. Contexto y Problema

H007 exige endurecer la superficie agéntica y de canales (inyección de prompts,
envenenamiento de contexto recuperado, abuso de herramientas y exposición
indebida de contenido no confiable) sin reabrir el núcleo de negocio.

La decisión estructural es **dónde vive la estrategia de seguridad y
guardrails** relativa a agentes y fronteras de confianza. Colocarla en
adaptadores, acoplarla al dominio o externalizarla a un modelo/proxy guardia
cambia la dirección de dependencias, el cableado de REST/CLI/MCP y el contrato
de pureza del núcleo: revertirlo obliga a reubicar controles, dependencias y
pruebas de seguridad.

Restricciones vigentes:

- Fronteras hexagonales de ADR-003: `src/domain/` no importa frameworks, SDKs de
  modelo ni lógica de transporte; los adaptadores dependen del núcleo, no al
  revés.
- Triaje agéntico de ADR-005: el clasificador inteligente y el detector de
  duplicados viven detrás de puertos/adaptadores outbound; el motor
  determinista permanece en dominio como baseline/fallback.
- Plataforma de evaluación de ADR-006: la telemetría y el grading de agentes ya
  están aislados; este ADR **no** decide MLflow ni reabre esa frontera.
- La configuración operativa de CI y contenedores se documenta en la
  especificación de la feature 007; **no** es objeto de este registro.

---

## 2. Opciones Consideradas

1. **Opción A — Guardrails y controles de frontera en adaptadores**:
   - *Ventajas*: alinea ADR-003 (dominio offline, puro y testeable sin patrones
     de inyección); las mitigaciones quedan junto al I/O y al LLM (outbound:
     `agent_guardrails`; inbound: límites de escritura y marcado de contenido
     no confiable); no introduce un servicio de seguridad externo ni cuota
     adicional.
   - *Desventajas*: la lógica de seguridad se reparte entre inbound y outbound;
     los patrones de inyección/saneamiento se mantienen a mano; no sustituye a
     un clasificador de seguridad de propósito general.

2. **Opción B — Proxy o modelo guardia externo (p. ej. Llama Guard)**:
   - *Ventajas*: política de seguridad centralizada y actualizable fuera del
     producto; separación fuerte entre filtro y agentes; reutilizable entre
     varios flujos LLM.
   - *Desventajas*: dependencia de otro modelo o servicio (latencia, cuota,
     disponibilidad); cableado y topología de despliegue adicionales; el
     runtime gana un hop crítico difícil de revertir aunque el dominio siga
     hexagonal.

3. **Opción C — Validaciones de prompts acopladas en `src/domain/`**:
   - *Ventajas*: un solo punto “antes de clasificar”, visible junto a las
     reglas de negocio; menos indirection para quien lea solo el núcleo.
   - *Desventajas*: contamina el dominio con preocupaciones de LLM y
     transporte; contradice la pureza de ADR-003; acopla las pruebas del
     núcleo a patrones de inyección y a contenido recuperado (RAG).

---

## 3. Decisión Arquitectónica

Se elige la **Opción A**: la estrategia de seguridad y guardrails vive en
**adaptadores**.

- En **adaptadores secundarios (outbound)**: saneamiento, delimitación de
  contenido no confiable y bloqueo de directivas de inyección en
  `src/adapters/outbound/agent_guardrails.py`, consumido por agentes (p. ej.
  verificación de duplicados) antes de construir prompts hacia el modelo.
- En **adaptadores primarios (inbound)**: controles de frontera del canal
  (p. ej. modo solo lectura y marcado de payloads externos en MCP), sin
  empujar esa política al dominio.
- `src/domain/` permanece **100 % puro**: sin validaciones de prompt, sin SDKs
  de seguridad y sin conocimiento de inyección/RAG.

Se descarta la Opción B porque introduce un hop de infraestructura y
disponibilidad ajeno al laboratorio y al contrato offline-first del núcleo.
Se descarta la Opción C porque rompe la frontera hexagonal ya aceptada en
ADR-003 y mezcla invariantes de negocio con filtros de superficie LLM.

```mermaid
flowchart TB
  subgraph inbound["Adaptadores inbound"]
    REST["REST"]
    CLI["CLI"]
    MCP["MCP + controles de frontera"]
  end

  subgraph application["Application"]
    SVC["IncidentService / puertos"]
  end

  subgraph domain["Domain"]
    CORE["Modelos, triaje y SLA\n(100% puro)"]
  end

  subgraph outbound["Adaptadores outbound"]
    GUARD["agent_guardrails"]
    AGENTS["Agentes LLM / stores"]
  end

  REST --> SVC
  CLI --> SVC
  MCP --> SVC
  SVC --> CORE
  SVC --> AGENTS
  AGENTS --> GUARD
  AGENTS --> CORE
```

Regla: **inbound y outbound concentran la defensa de frontera**; el dominio no
importa guardrails ni canales.

---

## 4. Consecuencias y Trade-offs

- **Positivas**:
  - Pureza y portabilidad del núcleo: reglas de triaje/SLA siguen testeables
    sin harness de inyección ni proxies externos.
  - Mitigaciones sustituibles por adaptador (otro canal o otro agente) sin
    reabrir ADR-002 ni el consenso de clasificación.
  - Frontera de confianza explícita: el contenido no confiable se trata en el
    borde (entrada o salida hacia el LLM), no como invariante de dominio.
- **Negativas / Trade-offs**:
  - Disciplina continua para no “filtrar” validaciones de prompt hacia
    `src/domain/` o `src/application/` por comodidad.
  - Coste de mantener patrones y delimitadores alineados entre agentes
    outbound y controles inbound.
  - Cobertura de amenazas acotada al diseño local de guardrails; un modelo
    guardia externo seguiría siendo una evolución futura, no la línea base
    de este ADR.
