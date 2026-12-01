# ADR-005: Triaje agéntico detrás de puerto con respaldo determinista

- **Estado**: Propuesto
- **Fecha**: 2026-11-30
- **Autor(es)**: Juan David González Muñoz
- **Reemplaza a**: *(Parcialmente la restricción de «motor de triaje exclusivamente determinista por reglas» de `docs/constitution.md` / ADR-003: el clasificador por reglas pasa a ser baseline y mecanismo de fallback tras un puerto de aplicación. No sustituye las fronteras hexagonales de ADR-003, ni ADR-002, ni ADR-004.)*

---

## 1. Contexto y Problema

El clasificador literal en dominio (`triage_rules`) ya fija severidad, componente,
equipo y clave de correlación con contratos estables. En la práctica falla ante
reportes parafraseados (p. ej. INC-3102 en clase), dispara falsos positivos por
palabras aisladas («hoy») y deja falsos negativos de seguridad (p. ej. IDOR) que
un operador humano reconocería con historial.

H005 pide un agente que use incidentes similares como referencia. A la vez, el
sistema debe seguir clasificando cuando no hay red, cuota LLM o modelo disponible:
el motor por reglas no puede desaparecer.

La decisión estructural es **dónde vive el clasificador inteligente y cómo se
relaciona con el motor determinista y con la búsqueda semántica ya portada**.
Acoplar el SDK del LLM al núcleo o introducir un puerto de clasificación son
cortes difíciles de revertir: cambian la dirección de dependencias, el cableado
de REST/CLI/MCP y el contrato de disponibilidad del triaje.

Restricciones vigentes:

- Dirección hexagonal de ADR-003: el dominio no importa frameworks ni SDKs de
  modelo; los canales inbound no reimplementan clasificación.
- Contratos de dominio (severidades, equipos, `duplicate_group_key`) siguen
  siendo los del núcleo.
- Debe existir camino determinista sin conexión ni cuota LLM.
- No reabrir el cálculo de SLA (ADR-002) ni la topología de persistencia
  (ADR-004).

---

## 2. Opciones Consideradas

1. **Opción A — Sustituir `triage_rules` en `src/domain/` acoplando
   `langchain-google-genai` al dominio**:
   - *Ventajas*: un solo punto de clasificación; el agente y el historial viven
     junto a los tipos de triaje; menos indirection entre caso de uso y modelo;
     llegada rápida si se acepta que el dominio «es» el agente.
   - *Desventajas*: el núcleo importa un stack LLM y deja de ser puro y
     offline-first; sin red o sin cuota el canal entero falla salvo que se
     reintroduzca un segundo camino dentro del mismo módulo; contradice ADR-003
     (dependencias hacia el núcleo) y obliga a mockear el proveedor en toda
     prueba de dominio; revertir implica extraer de nuevo el acoplamiento del
     dominio.

2. **Opción B — `TriageClassifierPort` en `src/application/ports.py`,
   `RuleBasedTriageClassifier` en `src/domain/` como fallback determinista e
   implementación `LangGraphTriageAgent` en `src/adapters/outbound/`
   reutilizando `IncidentSemanticSearchPort`**:
   - *Ventajas*: el dominio conserva el clasificador por reglas como política
     pura y baseline; el agente es un adaptador outbound sustituible; la
     búsqueda semántica ya portada alimenta el agente sin duplicar el puerto;
     REST, CLI y MCP siguen el mismo caso de uso; sin LLM se compone el
     fallback sin tocar inbound; alinea H005 con ADR-003.
   - *Desventajas*: más superficie (puerto, composición, dos implementaciones);
     hay que decidir en aplicación/composición cuándo invocar el agente y cuándo
     el fallback; el adaptador LangGraph añade dependencia y coste operativo
     (modelo, latencia, fallos de proveedor) fuera del dominio.

---

## 3. Decisión Arquitectónica

Se elige la **Opción B — puerto de clasificación con agente outbound y
respaldo determinista en dominio**.

Motivo: H005 exige inteligencia contextual **y** disponibilidad sin LLM. El
puerto fija la frontera: aplicación orquesta; dominio aporta el clasificador por
reglas como baseline/fallback; outbound concentra LangGraph y el proveedor.
Reutilizar `IncidentSemanticSearchPort` evita un segundo canal de similitud y
mantiene un solo contrato de recuperación histórica. La restricción constitucional
/ ADR-003 de «triaje solo por reglas en el núcleo como único motor» queda
restringida: las reglas siguen siendo la fuente determinista y el respaldo; ya
no son el único clasificador efectivo detrás de los canales.

El diagrama siguiente solo muestra **capas y dirección de dependencias** (hacia
el núcleo), no el algoritmo de cuándo hacer fallback.

```mermaid
flowchart TB
  subgraph inbound["Adaptadores inbound"]
    REST["REST"]
    CLI["CLI"]
    MCP["MCP"]
  end

  subgraph application["Aplicación"]
    SVC["IncidentService / casos de uso"]
    TCP["TriageClassifierPort"]
    SSP["IncidentSemanticSearchPort"]
  end

  subgraph domain["Dominio"]
    RULES["RuleBasedTriageClassifier"]
    MODELS["Modelos de triaje"]
  end

  subgraph outbound["Adaptadores outbound"]
    AGENT["LangGraphTriageAgent"]
    SEM["Adaptador búsqueda semántica"]
  end

  REST --> SVC
  CLI --> SVC
  MCP --> SVC
  SVC --> TCP
  SVC --> SSP
  TCP -.-> RULES
  AGENT -.->|implementa| TCP
  AGENT --> SSP
  SEM -.->|implementa| SSP
  RULES --> MODELS
  AGENT --> MODELS
```

---

## 4. Consecuencias y Trade-offs

- **Positivas**: el dominio permanece libre de SDKs LLM; el fallback determinista
  garantiza el mismo contrato de triaje offline o sin cuota; REST, CLI y MCP
  comparten un único puerto; el agente y la búsqueda semántica son
  intercambiables sin reescribir el núcleo; se alinea H005 con la hexagonalidad
  de ADR-003.
- **Negativas / Trade-offs**: composición y cableado más densos; dos caminos de
  clasificación que deben preservar el mismo contrato de salida; dependencia
  operativa del proveedor LLM en el camino agéntico; disciplina para no filtrar
  prompts, SDKs o detalles de LangGraph hacia dominio o inbound.
