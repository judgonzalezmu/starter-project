# Feature Specification: Evaluación comparativa de triaje

**Feature Branch**: `006-triage-agent-evals`

**Created**: 2026-12-09

**Status**: Draft

**Input**: User description: "Queremos evaluar cuantitativamente el desempeño del Agente de Triaje (LangGraphTriageAgent) frente al motor determinista por reglas (RuleBasedTriageClassifier) sobre los incidentes representativos del sistema, midiendo exactitud de severidad, exactitud de equipo, cumplimiento del contrato/estrategia y calidad de la justificación técnica con un juez LLM en nuestro servidor local de MLflow."

## Clarifications

### Session 2026-12-09

- Q: Cuando termina la evaluación comparativa, ¿qué se considera un resultado exitoso de la comparación agente frente a reglas? → A: Solo reporte: ambas corridas producen métricas comparables; sin umbral de superioridad ni de exactitud como puerta del hito (la aceptación mínima sigue siendo la validación offline de la suite).
- Q: En la corrida del motor por reglas (baseline), ¿cómo debe puntuarse la métrica de contrato/estrategia cuando el conjunto dorado espera el camino agéntico exitoso? → A: Misma expectativa agéntica en ambas corridas; el baseline falla estrategia a propósito; solo el agente exitoso la aprueba (también detecta degradación a respaldo heurístico).
- Q: ¿Qué campos del resultado de triaje deben medirse con coincidencia exacta frente a la etiqueta, además de severidad y equipo? → A: Exact match solo severidad y equipo; componente y clave de agrupación quedan fuera del puntaje de este hito.
- Q: Si el juez de justificación falla o no está disponible a mitad de una corrida live (sin haber omitido el juez), ¿qué debe ocurrir? → A: Abortar la corrida con error claro; el evaluador puede relanzar omitiendo el juez para métricas solo deterministas.
- Q: Para este hito, ¿la auditoría periódica contra juicio humano del juez de justificación forma parte de la aceptación mínima o queda como práctica operativa posterior? → A: Fuera del gate del hito: offline (+ live opcional); auditoría humana como calibración operativa posterior.

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Comparar agente frente a reglas sobre casos representativos (Priority: P1)

Un responsable de calidad o ingeniero de evaluación necesita medir, sobre un conjunto fijo de incidentes representativos ya etiquetados, si el agente de triaje contextual acierta mejor (o no) que el motor determinista por reglas en severidad y equipo sugerido.

**Why this priority**: Sin una comparación cuantitativa sobre los mismos casos, no se puede decidir con evidencia si el agente aporta valor frente al baseline.

**Independent Test**: Con el conjunto etiquetado disponible, ejecutar la evaluación comparativa de ambos clasificadores y obtener métricas de exactitud de severidad y de equipo por corrida.

**Acceptance Scenarios**:

1. **Given** un conjunto dorado de incidentes representativos con severidad y equipo esperados, **When** se evalúa el motor determinista por reglas, **Then** cada caso recibe una valoración de coincidencia exacta de severidad y de equipo frente a la etiqueta.
2. **Given** el mismo conjunto dorado, **When** se evalúa el agente de triaje contextual, **Then** cada caso recibe las mismas métricas de coincidencia exacta, comparables con la corrida del motor por reglas.
3. **Given** ambas corridas completadas sobre el mismo conjunto, **When** el evaluador revisa el resumen, **Then** puede contrastar lado a lado la exactitud de severidad y de equipo entre baseline y agente, sin que el éxito del hito exija que el agente supere al baseline ni un piso numérico de exactitud.

---

### User Story 2 - Verificar contrato de clasificación y estrategia observada (Priority: P1)

El evaluador necesita detectar cuando una salida viola los literales de negocio (severidades y equipos permitidos) o cuando el camino agéntico esperado se degrada al respaldo heurístico, para no confundir un acierto “por fallback” con un acierto del agente.

**Why this priority**: Exactitud sola no basta; una degradación silenciosa al motor de reglas invalidaría la comparación del agente.

**Independent Test**: Presentar salidas válidas, salidas con literales inválidos y salidas con estrategia de respaldo; el scorer de contrato/estrategia debe marcar fallo o acierto de forma explícita.

**Acceptance Scenarios**:

1. **Given** una clasificación con severidad y equipo dentro de los literales permitidos y estrategia agéntica exitosa, **When** se aplica el scorer de contrato/estrategia, **Then** la valoración es positiva.
2. **Given** una clasificación con severidad o equipo fuera de los literales de negocio, **When** se aplica el mismo scorer, **Then** la valoración es negativa.
3. **Given** una clasificación que reporta estrategia de respaldo heurístico en lugar del camino agéntico esperado, **When** se aplica el mismo scorer, **Then** la valoración es negativa y deja constancia de la degradación.
4. **Given** la corrida del motor por reglas (baseline) sobre el mismo conjunto dorado (expectativa agéntica), **When** se aplica el scorer de contrato/estrategia, **Then** la valoración de estrategia es negativa de forma esperada; no se interpreta como fallo del hito sino como contraste frente al agente.

---

### User Story 3 - Auditar calidad de la justificación técnica (Priority: P1)

Además del acierto de etiquetas, el evaluador necesita saber si la justificación escrita está fundamentada en el reporte (y en el historial similar recuperado cuando aplique), sin inventar hechos, y si sostiene de forma coherente la severidad y el equipo elegidos.

**Why this priority**: Un agente puede acertar la etiqueta con una explicación alucinada; la calidad de justificación es parte del valor operativo del triaje.

**Independent Test**: Construir y aplicar el juez de justificación sobre salidas de ejemplo (modo offline para la construcción; corrida completa cuando el entorno de evaluación esté disponible).

**Acceptance Scenarios**:

1. **Given** la configuración del modelo juez de evaluación, **When** se construye el juez de calidad de justificación, **Then** queda parametrizado de forma reproducible sin acoplarse al núcleo de negocio del producto.
2. **Given** una corrida de evaluación completa (sin omitir el juez), **When** se puntúa cada caso, **Then** cada justificación recibe una valoración de calidad (acepta / no acepta) además de las métricas exactas.
3. **Given** el evaluador necesita una pasada rápida solo de métricas exactas, **When** omite el juez, **Then** la comparación de severidad, equipo y contrato/estrategia sigue ejecutándose.
4. **Given** una corrida live con juez requerido y el juez falla o no está disponible, **When** se detecta el fallo, **Then** la corrida se aborta con error explícito (no se publica un informe “completo” a medias); el evaluador puede relanzar omitiendo el juez.

---

### User Story 4 - Ejecutar la comparación en un entorno aislado y reproducible (Priority: P2)

El evaluador debe poder lanzar la comparación en una plataforma de evaluación local autohospedada, sin alterar los datos operativos del servicio ni mezclar la suite de medición con el núcleo de producto.

**Why this priority**: Protege la base operativa y cumple la gobernanza de aislamiento de evaluaciones; habilita repetición del experimento.

**Independent Test**: Verificar que la evaluación usa el entorno dedicado de evaluación y que la suite de medición vive fuera del núcleo de negocio; las pruebas offline de la suite no requieren el servidor de evaluación en vivo.

**Acceptance Scenarios**:

1. **Given** el entorno de evaluación aislado disponible, **When** el evaluador lanza la comparación, **Then** se registran dos corridas nombradas (baseline de reglas y agente) en la plataforma local de seguimiento de experimentos.
2. **Given** la misma ejecución, **When** finaliza, **Then** los datos de la base operativa del producto permanecen sin cambios atribuibles a la evaluación.
3. **Given** solo se validan scorers, juez y estructura del conjunto dorado, **When** se ejecutan las pruebas offline de aceptación, **Then** completan sin red ni contenedores como requisito de puerta de calidad.

---

### Edge Cases

- Conjunto dorado incompleto o sin cobertura de todas las severidades/equipos canónicos: la validación estructural debe fallar antes de interpretar métricas.
- Omisión del juez: la corrida sigue siendo válida para métricas exactas y contrato; no inventa valoraciones de justificación.
- Degradación del agente al respaldo heurístico: se contabiliza como fallo de estrategia agéntica aunque severidad/equipo coincidan con la etiqueta.
- Literales de severidad o equipo fuera del catálogo de negocio: fallo de contrato aunque otras métricas parezcan correctas.
- Indisponibilidad del servidor local de seguimiento de experimentos o del almacén de evaluación: la corrida live no debe tocar la base operativa; las pruebas offline de la suite siguen siendo la puerta mínima.
- Fallo del juez en corrida con juez requerido: abortar con error explícito; no completar en silencio omitiendo valoraciones de justificación; relanzar con omisión del juez si solo se necesitan métricas exactas.
- Casos parafraseados o de borde (p. ej. sin palabras clave literales, Ingress en producción): permanecen en el conjunto representativo para exponer diferencias agente vs reglas.
- Componente y clave de agrupación: aunque el clasificador los emita, no se puntúan con exact match en este hito.

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001**: El sistema de evaluación MUST permitir comparar, sobre el mismo conjunto de incidentes representativos etiquetados, el agente de triaje contextual y el motor determinista por reglas, produciendo métricas reportables; MUST NOT condicionar el éxito del hito a que el agente supere al baseline ni a un umbral fijo de exactitud.
- **FR-001a**: La puerta mínima de aceptación del hito MUST ser la validación offline de la suite (estructura del conjunto dorado, scorers/juez y configuración de corridas), no un veredicto de superioridad del agente.
- **FR-002**: El sistema MUST medir exactitud de severidad (coincidencia exacta con la etiqueta) por caso y por corrida.
- **FR-003**: El sistema MUST medir exactitud de equipo sugerido (coincidencia exacta con la etiqueta) por caso y por corrida.
- **FR-003a**: El sistema MUST NOT exigir coincidencia exacta de componente ni de clave de agrupación de duplicados como métricas de este hito (pueden aparecer en la salida del clasificador, pero no se puntúan).
- **FR-004**: El sistema MUST medir cumplimiento del contrato de clasificación (literales de severidad y equipo permitidos) y de la estrategia agéntica esperada en **ambas** corridas (misma expectativa en el conjunto dorado), detectando degradaciones al respaldo heurístico; el fallo de estrategia en el baseline es esperado y MUST permanecer interpretable en el resumen comparativo.
- **FR-005**: El sistema MUST medir calidad de la justificación técnica mediante un juez automatizado basado en modelo de lenguaje, parametrizable y auditable.
- **FR-006**: El evaluador MUST poder omitir el juez en una pasada rápida que conserve solo las métricas deterministas.
- **FR-006a**: Si el juez está requerido y falla o no está disponible durante una corrida live, el sistema MUST abortar esa corrida con error explícito; MUST NOT completar publicando valoraciones de justificación parciales como si la corrida hubiera sido completa.
- **FR-007**: La evaluación live MUST ejecutarse contra un entorno de datos y seguimiento dedicado, sin modificar la base de datos operativa del producto.
- **FR-008**: El código y artefactos de evaluación MUST permanecer fuera del núcleo de negocio del producto (dominio, aplicación y canales de entrada).
- **FR-009**: MUST existir un conjunto dorado de al menos 10 incidentes representativos etiquetados que cubra las severidades P0–P3 y los cuatro equipos canónicos del producto.
- **FR-010**: MUST existir aceptación automatizada offline que valide estructura del conjunto dorado, comportamiento de scorers/juez y configuración de las dos corridas comparativas, sin depender de red ni del servidor de evaluación en vivo.

### Key Entities

- **Caso etiquetado de triaje**: incidente representativo con texto de reporte, severidad esperada, equipo esperado y estrategia agéntica esperada (sin etiquetas obligatorias de componente ni clave de agrupación para el puntaje).
- **Corrida de evaluación**: ejecución nombrada de un clasificador (baseline de reglas o agente) sobre el conjunto dorado, con métricas agregadas.
- **Valoración de métrica**: resultado por caso de exactitud de severidad, exactitud de equipo, contrato/estrategia o calidad de justificación.
- **Entorno de evaluación aislado**: almacén y plataforma de seguimiento usados solo para medición, disjuntos del runtime operativo.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: Un evaluador puede obtener, en una sola sesión de comparación, métricas de exactitud de severidad y de equipo para baseline y agente sobre el mismo conjunto de ≥10 casos etiquetados; el hito se considera cumplido al producir ese contraste reportable, sin exigir superioridad del agente ni un piso numérico de exactitud.
- **SC-002**: El 100% de los casos del conjunto dorado declara severidad y equipo esperados, y el conjunto cubre las cuatro severidades y los cuatro equipos canónicos.
- **SC-003**: Ante literales inválidos o degradación al respaldo heurístico, el scorer de contrato/estrategia marca fallo en el 100% de esos casos de prueba controlados; con la misma expectativa agéntica, el baseline falla estrategia de forma esperada y el agente exitoso la aprueba.
- **SC-004**: En una corrida completa, cada caso recibe además una valoración de calidad de justificación (acepta / no acepta); en pasada rápida sin juez, las métricas exactas siguen disponibles; si el juez requerido falla a mitad de corrida, la ejecución aborta con error claro en lugar de entregar un informe parcial presentado como completo.
- **SC-005**: Tras una evaluación live, la base operativa del producto no presenta cambios atribuibles a la corrida; la medición queda registrada en el entorno local de experimentos.
- **SC-006**: Las pruebas offline de aceptación de la suite completan en verde sin requerir red ni contenedores como puerta mínima de calidad; no se exige evidencia versionada de auditoría humano-vs-juez para cerrar el hito.

## Assumptions

- El hito corresponde a H006 del roadmap y se alinea con ADR-006 y la Constitución vigente (aislamiento de evaluaciones, scorers deterministas + juez LLM, pruebas offline).
- Los “incidentes representativos” reutilizan casos trabajados en Semanas 1–3 más al menos un caso de borde nuevo; el tamaño mínimo acordado es 10 casos.
- Severidades canónicas: P0–P3. Equipos canónicos: Backend-Core, Platform-SRE, Data-DBA, Security-IAM.
- La estrategia agéntica exitosa esperada en el conjunto dorado es la del camino de agente completado y se aplica a ambas corridas; el baseline falla esa métrica a propósito; el respaldo heurístico se trata como degradación para esa métrica.
- La plataforma local de seguimiento de experimentos y el almacén de evaluación ya están previstos en el runtime Compose bajo un perfil de evaluación opcional.
- La comparación no cambia las reglas de triaje ni el contrato de producto de H001–H005; evalúa clasificadores existentes como sujetos bajo prueba.
- Quedan fuera del alcance de métricas exactas de este hito: componente y clave de agrupación de duplicados.
- El gate de CI/aceptación prioriza pruebas offline; el smoke con servidor local de evaluación y almacén dedicado es operativo y opcional para la puerta mínima.
- La auditoría periódica humano-vs-juez exigida por gobernanza queda como práctica operativa de calibración **posterior** a este hito; no forma parte de la aceptación mínima ni del gate offline.
