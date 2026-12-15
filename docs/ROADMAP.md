# Roadmap — IncidentOps

Evolución del producto y de la operación. Los hitos son secuenciales: cada uno asume el valor del anterior.

## H001 — Triaje multi-interfaz

Exponer la clasificación y el enrutamiento determinista de reportes **sin persistencia**, para consumo inmediato desde **web** y **terminal**.

**Resultado:** un operador o sistema puede clasificar un reporte al momento y obtener severidad, componente, equipo sugerido y señal de agrupación de duplicados, sin guardar el incidente.

**Spec:** [`specs/001-triage-endpoint-manual.md`](../specs/001-triage-endpoint-manual.md)

## H002 — Resumen de incidentes activos

Permitir consultar incidentes **actualmente activos**, incumplimientos de SLA y filtrado por componente, desde **web** y **terminal**.

**Resultado:** visibilidad operativa del estado actual (qué está abierto, qué incumple SLA, qué afecta un componente) sin aún completar el ciclo de vida de registro.

## H003 — Ciclo de vida, duplicados y SLA

Registrar incidentes entrantes de forma **persistente**, alertar si ya existe otro equivalente abierto y auditar su SLA en cualquier instante de referencia.

**Resultado:** el sistema deja de ser solo lectura/clasificación puntual: guarda entradas, detecta posibles duplicados abiertos y permite evaluar el cumplimiento de SLA en el momento que se necesite.

## H004 — Persistencia relacional dedicada y runtime en contenedores

Preparar el servicio para ejecución **reproducible en contenedores**, con **base de datos relacional dedicada** y chequeo real de **conectividad operativa**.

**Resultado:** el entorno de despliegue y la persistencia dejan de ser ad hoc; el servicio arranca de forma consistente y puede verificar que la infraestructura crítica responde antes de operar.

## H005 — Triaje agéntico con respaldo determinista

Sustituir las reglas literales de clasificación (severidad, componente, equipo y clave de correlación) por un **agente inteligente** que use historial de incidentes similares como referencia, preservando el motor determinista como **respaldo automático** en todos los canales (REST, CLI y MCP).

**Resultado:** el triaje deja de depender solo de reglas fijas; el agente propone clasificación con contexto histórico y, si falla o no aplica, el motor determinista cubre el mismo contrato en REST, CLI y MCP.

## H006 — Evaluación sistemática de agentes (Graders & Evals)

Disponer de una **suite reproducible** que compare cuantitativamente los clasificadores deterministas heredados frente a los agentes LangGraph en métricas exactas y calidad de justificación (**LLM-as-a-Judge**), sobre una plataforma de evaluación **autohospedada en contenedores**.

**Resultado:** se puede medir y contrastar de forma repetible el rendimiento del triaje heurístico frente al agéntico (exactitud + calidad de justificación) sin depender de un servicio de evaluación externo.

## H007 — Endurecimiento de Seguridad en Adaptadores y Quality Gates

Ubicar la **defensa frente a los vectores V1–V4** en los **adaptadores** (inbound/outbound), acompañada de **quality gates** que verifiquen fronteras y cobertura, **sin comprometer la pureza del dominio**.

**Resultado:** las mitigaciones de seguridad y las puertas de calidad refuerzan la periferia y la verificación continua, mientras el núcleo de negocio permanece libre de esas responsabilidades de infraestructura.

---

### Notas de alcance

- Este roadmap describe **capacidades de producto y operación**, no diseño de API ni stack concreto.
- Decisiones de implementación (contratos, tecnologías, topología) se documentan en ADRs cuando se estabilicen.
