# Feature Specification: Triaje contextual con respaldo siempre disponible

**Feature Branch**: `005-langgraph-triage-agent`

**Created**: 2026-11-30

**Status**: Draft

**Input**: User description: "Cuando llegue un reporte de incidente (ya sea para triaje directo o para registro completo), queremos que el sistema entienda el problema real incluso si no usa palabras clave literales, consulte incidentes pasados parecidos como referencia de contexto y nunca deje de responder aunque falle el servicio de IA."

## Clarifications

### Session 2026-11-30

- Q: ¿Qué campos enriquecidos debe exponer el resultado de clasificación en web, terminal y asistente? → A: Se agregan `strategy` (string) y `similar_incident_ids` (lista de hasta 3 IDs de referencia recuperados; en dominio puede ser tupla, en JSON siempre lista). Los campos previos del resultado de triaje se conservan.
- Q: ¿Cómo debe comportarse la compatibilidad con contratos y pruebas ya aceptadas (Semana 2 y práctica guiada Semana 3)? → A: Compatibilidad hacia atrás obligatoria: cualquier contrato previo debe seguir funcionando; las pruebas existentes no deben romperse (campos nuevos aditivos / defaults seguros).
- Q: ¿Cómo se usa la recuperación de similares antes de clasificar? → A: Antes de clasificar, el camino agéntico consulta el historial registrado (abiertos y resueltos) como herramienta de contexto — sin playbooks — con tope 3 resultados y umbral mínimo de similitud 0.45; inspira componente, equipo sugerido y clave de agrupación. Si la búsqueda está vacía o falla, el agente continúa solo con el texto del reporte (no aborta).
- Q: ¿Cuándo es obligatorio el respaldo determinista y qué `strategy` reporta? → A: Si el proveedor falla/timeout o el resultado agéntico sale de los literales válidos de severidad/equipo, se invoca automáticamente el clasificador por reglas y se responde con `strategy="heuristic_fallback"`. Si falta la clave del proveedor, no se instancia el camino agéntico: se usa el clasificador por reglas de forma directa con `strategy="heuristic"` (misma disponibilidad; distinto literal del catálogo).
- Q: ¿Cambia la validación de entradas vacías? → A: No: se mantiene rechazo de `incident_id` o `raw_text` vacíos/solo espacios (HTTP 422, CLI exit 1, error controlado en asistente/MCP).
- Q: Cuando el clasificador por reglas responde sin haber pasado por el agente de IA, ¿qué valor de `strategy` debe verse? → A: Tres valores canónicos: `heuristic` (reglas directas / default de contrato, p. ej. sin clave de proveedor), `langgraph_agent` (agente completa con éxito), `heuristic_fallback` (respaldo tras fallo o literales inválidos del agente).

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Entender el problema real aunque el texto esté parafraseado (Priority: P1)

Un operador recibe un reporte escrito con otras palabras (sin las frases literales que el sistema “memorió” antes). Al clasificarlo o al registrarlo completo, necesita que el sistema capte el impacto real — por ejemplo, una caída de pasarela de pagos que impide cobrar — y asigne severidad crítica, equipo de backend y la misma agrupación de duplicados que el outage canónico.

**Why this priority**: Sin comprensión contextual, paráfrasis (p. ej. INC-3102 en clase) se clasifican mal y el hito no aporta valor frente a reglas literales.

**Independent Test**: Con historial que incluye un outage 502 de pasarela, clasificar o registrar el reporte parafraseado y verificar severidad, equipo y agrupación canónicos del outage.

**Acceptance Scenarios**:

1. **Given** existe en el historial al menos un incidente similar de caída de pasarela con HTTP 502 que impide cobros, y llega un reporte parafraseado del mismo outage (p. ej. texto de INC-3102), **When** el operador clasifica el reporte (triaje directo), **Then** obtiene severidad P0, equipo Backend-Core y clave de agrupación del outage 502 de pasarela, con `strategy` coherente al camino agéntico exitoso (`langgraph_agent`) cuando ese camino completa.
2. **Given** el mismo historial y el mismo reporte parafraseado, **When** el operador registra el incidente completo, **Then** el incidente queda guardado con la misma clasificación de negocio (P0, Backend-Core, agrupación del outage 502).

---

### User Story 2 - Usar incidentes pasados parecidos como contexto (Priority: P1)

Antes de decidir severidad, componente, equipo y agrupación, el sistema consulta incidentes pasados parecidos (abiertos o resueltos) y los usa como referencia de contexto — sin playbooks —, de modo que la clasificación no dependa solo de palabras sueltas del texto nuevo. Los IDs recuperados (máximo 3) se exponen en `similar_incident_ids`.

**Why this priority**: Es el mecanismo que permite generalizar más allá de keywords; sin él, el “entendimiento” del User Story 1 no es demostrable.

**Independent Test**: Presentar un reporte ambiguo o parafraseado con y sin historial similar relevante; con historial similar, la clasificación debe alinearse al precedente de negocio correcto y listar hasta 3 IDs de referencia.

**Acceptance Scenarios**:

1. **Given** hay incidentes pasados parecidos al reporte entrante (similitud ≥ 0.45), **When** el operador solicita clasificación (triaje o registro) por el camino agéntico, **Then** el resultado refleja el impacto y enrutamiento coherentes con esos precedentes, e incluye hasta 3 `similar_incident_ids` de referencia.
2. **Given** la búsqueda de similares está vacía o falla, **When** el camino agéntico clasifica, **Then** continúa con el texto del reporte (sin abortar) y puede devolver `similar_incident_ids` vacío.
3. **Given** un reporte de bloqueo de cuenta individual que menciona «hoy» (p. ej. INC-1002), **When** se clasifica o registra, **Then** la severidad es P2, el equipo es Security-IAM, y **no** se eleva a P0 solo por la palabra «hoy».
4. **Given** un reporte de exposición de datos entre organizaciones (p. ej. INC-1007), **When** se clasifica o registra, **Then** la severidad es P0 y el equipo es Security-IAM (sin falso negativo de seguridad).

---

### User Story 3 - Nunca dejar de responder si falla el servicio de IA (Priority: P1)

Si el camino agéntico no puede completar (error/timeout del proveedor, o resultado fuera de literales válidos de severidad/equipo), el operador aún recibe una clasificación válida por el motor determinista de respaldo, con `strategy="heuristic_fallback"`, tanto en triaje directo como al registrar. Si falta la clave del proveedor, el sistema no intenta el agente y clasifica por reglas directas con `strategy="heuristic"` — también sin dejar la operación sin respuesta.

**Why this priority**: Disponibilidad operativa es requisito explícito del producto y de la gobernanza; un canal mudo ante fallo de IA es inaceptable.

**Independent Test**: Forzar fallo del proveedor o literales inválidos del agente y clasificar/registrar un reporte válido; debe devolverse clasificación determinista canónica con `heuristic_fallback` sin bloquear la operación. (Sin clave: mismas severidades/equipo por reglas directas con `heuristic`.)

**Acceptance Scenarios**:

1. **Given** el camino agéntico no puede completar la clasificación (error/timeout, o literales inválidos) y un reporte válido de outage 502 de pasarela, **When** el operador hace triaje directo, **Then** recibe clasificación válida del respaldo determinista (P0, Backend-Core, agrupación del outage 502) con `strategy="heuristic_fallback"`, sin quedarse sin respuesta.
2. **Given** la misma indisponibilidad runtime de IA y un reporte válido, **When** el operador registra el incidente completo, **Then** el registro completa con clasificación determinista válida y `strategy="heuristic_fallback"`; la operación de negocio no falla solo por el fallo de IA.
3. **Given** no hay clave del proveedor de IA, **When** el operador clasifica o registra un reporte válido, **Then** obtiene clasificación determinista válida con `strategy="heuristic"` (reglas directas; no se exige `heuristic_fallback`).

---

### User Story 4 - Misma clasificación en todos los canales de producto (Priority: P2)

El mismo reporte, con el mismo contexto de historial y de disponibilidad de IA, produce el mismo resultado de negocio al clasificar desde la interfaz web, la herramienta de terminal o el canal de asistente operativo — incluidos `strategy` y `similar_incident_ids`.

**Why this priority**: Evita divergencias entre equipos que usan canales distintos; cierra el alcance multi-canal del hito.

**Independent Test**: Repetir el caso parafraseado 502 (o el de respaldo) en cada canal y comparar severidad, equipo, agrupación, `strategy` y `similar_incident_ids`.

**Acceptance Scenarios**:

1. **Given** el caso parafraseado 502 del User Story 1 (mismo contexto), **When** el operador clasifica por terminal, **Then** obtiene el mismo resultado de negocio que por la interfaz web.
2. **Given** el mismo caso (o el de respaldo sin IA), **When** se clasifica por el canal de asistente operativo, **Then** obtiene el mismo resultado de negocio que por la interfaz web.

---

### Edge Cases

- Texto del reporte vacío o solo espacios: se rechaza la operación (HTTP 422 / CLI exit 1 / error controlado en asistente); no se inventa una clasificación.
- Búsqueda de similares vacía o fallida: el camino agéntico continúa con el texto; no aborta.
- Camino agéntico con error/timeout o resultado con severidad/equipo fuera de literales válidos: respaldo determinista automático con `strategy="heuristic_fallback"`.
- Sin clave del proveedor: reglas directas con `strategy="heuristic"` (no se instancia el agente).
- Palabras aisladas de urgencia («hoy», «urgente») sin impacto sistémico: no elevan a P0 por sí solas.
- Exposición crítica entre organizaciones: siempre severidad crítica y equipo de seguridad.
- Triaje directo no exige guardar el incidente; el registro completo sí lo persiste, ambos con la misma lógica de clasificación contextual + respaldo.
- Campos nuevos (`strategy`, `similar_incident_ids`) son aditivos: contratos y pruebas previas de Semana 2 / práctica Semana 3 MUST seguir pasando.
- La verificación automatizada del camino con IA debe poder hacerse sin depender de un proveedor externo en vivo.

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001**: El sistema MUST clasificar cada reporte entrante tanto en triaje directo como en registro completo, produciendo severidad, componente, justificación, equipo sugerido, clave de agrupación de duplicados, `strategy` y `similar_incident_ids`.
- **FR-002**: El sistema MUST inferir el problema real por impacto y contexto, incluso cuando el texto no usa las palabras clave literales de casos canónicos previos.
- **FR-003**: Antes de fijar la clasificación preferente en el camino agéntico, el sistema MUST consultar incidentes pasados parecidos en el historial registrado (abiertos y resueltos), con tope de 3 resultados y similitud mínima 0.45, y usarlos como referencia de contexto (sin playbooks) para componente, equipo sugerido y clave de agrupación.
- **FR-004**: Si la búsqueda de similares está vacía o falla, el camino agéntico MUST continuar clasificando con el texto del reporte; MUST NOT abortar solo por eso.
- **FR-005**: Si el proveedor retorna error/timeout o el resultado agéntico sale de los literales válidos de severidad o equipo, el sistema MUST invocar automáticamente el clasificador determinista por reglas y devolver `strategy="heuristic_fallback"` con clasificación válida. Si falta la clave del proveedor, MUST clasificar por reglas de forma directa con `strategy="heuristic"` (sin instanciar el agente). En ambos casos MUST NOT dejar la operación sin respuesta de negocio.
- **FR-006**: Para un outage de pasarela con HTTP 502 que impide cobros (canónico o parafraseado con historial similar), la clasificación MUST ser severidad P0, equipo Backend-Core y agrupación del outage 502 de pasarela.
- **FR-007**: Un bloqueo de cuenta individual que menciona «hoy» MUST clasificarse como severidad P2 y equipo Security-IAM, y MUST NOT elevarse a P0 solo por esa palabra.
- **FR-008**: Una exposición de datos entre organizaciones MUST clasificarse como severidad P0 y equipo Security-IAM.
- **FR-009**: Reportes con `incident_id` o texto vacío/solo espacios MUST rechazarse sin clasificación inventada (HTTP 422 / CLI exit 1 / error controlado en asistente).
- **FR-010**: Todos los canales de producto donde hoy se clasifica o registra (web, terminal, asistente operativo) MUST devolver el mismo resultado de negocio para la misma entrada y el mismo contexto, incluidos `strategy` y `similar_incident_ids`.
- **FR-011**: El motor determinista MUST permanecer disponible como baseline y respaldo; MUST NOT eliminarse ni depender del servicio de IA para existir.
- **FR-012**: El resultado de clasificación MUST exponer `strategy` con exactamente uno de tres valores canónicos — `heuristic` (clasificador por reglas usado de forma directa / default de contrato), `langgraph_agent` (camino agéntico exitoso), `heuristic_fallback` (respaldo tras fallo o literales inválidos del agente) — y `similar_incident_ids` (lista JSON de hasta 3 IDs; puede estar vacía).
- **FR-013**: Los campos y comportamientos previos de triaje/registro aceptados en Semana 2 y en la práctica guiada de Semana 3 MUST seguir funcionando (compatibilidad hacia atrás; pruebas existentes no se rompen).

### Key Entities

- **Reporte entrante**: identificador lógico y texto libre del problema; puede usarse solo para clasificar o para registrar completo.
- **Resultado de clasificación**: severidad (P0–P3), componente, justificación, equipo sugerido, clave de agrupación de duplicados, ratio de consistencia, `strategy` (`heuristic` | `langgraph_agent` | `heuristic_fallback`), `similar_incident_ids` (hasta 3).
- **Incidente pasado similar**: precedente del historial (abierto o resuelto) usado como contexto de referencia cuando similitud ≥ 0.45.
- **Respaldo determinista**: clasificación por reglas de impacto/alcance cuando el camino agéntico ya intentado falla o produce literales inválidos; reporta `strategy="heuristic_fallback"` (distinto de `heuristic` = reglas usadas de forma directa, p. ej. sin clave de proveedor).

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: En el 100% de los casos de outage 502 parafraseado con historial similar y camino agéntico disponible, el operador obtiene P0, Backend-Core y la agrupación canónica del outage (triaje y registro).
- **SC-002**: En el 100% de los casos de bloqueo individual con «hoy», la severidad es P2 y el equipo Security-IAM (nunca P0 solo por «hoy»).
- **SC-003**: En el 100% de los casos de exposición entre organizaciones, la severidad es P0 y el equipo Security-IAM.
- **SC-004**: En el 100% de las operaciones con error/timeout del proveedor o resultado agéntico inválido, el operador recibe clasificación válida con `strategy="heuristic_fallback"` en la misma interacción. Sin clave de proveedor, el 100% de las operaciones reciben clasificación válida con `strategy="heuristic"`.
- **SC-005**: En el 100% de las comparaciones entre canales para el mismo reporte y contexto, coinciden severidad, equipo sugerido, clave de agrupación, `strategy` y `similar_incident_ids`.
- **SC-006**: El 100% de las pruebas de aceptación del camino con IA de este hito se pueden ejecutar sin depender de un proveedor de IA en vivo.
- **SC-007**: El 100% de las suites de aceptación previas de Semana 2 y práctica Semana 3 relevantes al triaje/registro siguen pasando tras añadir los campos enriquecidos.

## Assumptions

- Este hito corresponde a H005 del roadmap (triaje agéntico con respaldo determinista) y se alinea con ADR-005 y la constitución vigente.
- “Triaje directo” = clasificar sin obligación de guardar; “registro completo” = alta persistente que también clasifica el texto (comportamiento ya existente de creación, con el nuevo motor contextual).
- Los equipos canónicos siguen siendo solo Backend-Core, Platform-SRE, Data-DBA y Security-IAM.
- Los invariantes de Spec 001 (impacto vs keywords; «hoy»; equipos) permanecen; este hito no los rebaja.
- `strategy` y `similar_incident_ids` son observables de producto en las respuestas de clasificación. Catálogo cerrado de `strategy`: `heuristic` | `langgraph_agent` | `heuristic_fallback` (no se colapsan reglas-directas y fallback post-agente en el mismo valor).
- Autenticación, autorización, batch y rediseño de pantallas fuera de alcance.
- No se reabre el cálculo de SLA ni la topología de persistencia de hitos previos.
- No se usan playbooks: solo recuperación semántica de historial + clasificación.
