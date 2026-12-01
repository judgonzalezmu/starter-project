"""Adaptador inbound MCP (stdio): paridad de casos de uso con REST y CLI."""

from __future__ import annotations

import sys
from dataclasses import asdict

from mcp.server import MCPServer

from src.adapters.inbound.api.schemas import (
    ActiveIncidentsSummaryResponse,
    IncidentCreatedResponse,
    SLAEvaluationResponse,
    TriageResponse,
)
from src.adapters.outbound.factory import create_incident_service
from src.application.services import (
    IncidentService,
    parse_optional_naive_datetime,
    parse_reference_time,
)

mcp = MCPServer(
    name="IncidentOps",
    instructions=(
        "Herramientas de triaje, alta, resumen de activos, auditoría SLA, "
        "búsqueda semántica de similares y salud operativa. Todas delegan en "
        "IncidentService; no reimplementan dominio."
    ),
)
_service: IncidentService = create_incident_service()


def configure_service(service: IncidentService) -> None:
    """Sustituye el servicio compartido (uso exclusivo de pruebas)."""
    global _service
    _service = service


def _log(message: str) -> None:
    """Escribe diagnóstico solo en stderr para no romper el transporte stdio."""
    print(message, file=sys.stderr)


@mcp.tool()
def triage_incident(incident_id: str, raw_text: str) -> dict:
    """Clasifica un reporte de incidente sin persistirlo en el almacén.

    Funcionamiento y efectos:
        Delega en ``IncidentService`` y el clasificador inyectado
        (``TriageClassifierPort``): con memoria semántica puede recuperar hasta
        3 incidentes similares (umbral 0.45, abiertos o resueltos) como
        contexto — sin playbooks —. Si el agente LLM completa, ``strategy`` es
        ``langgraph_agent``; si falla o produce literales inválidos, cae al
        motor determinista con ``strategy=heuristic_fallback``; sin clave de
        proveedor usa reglas directas con ``strategy=heuristic``.
        Operación de solo consulta: no crea ni modifica incidentes.

    Args:
        incident_id: Identificador lógico del reporte (p. ej. ``INC-1001``).
            Obligatorio; no puede quedar vacío tras eliminar espacios.
        raw_text: Texto libre del reporte a clasificar. Obligatorio; no puede
            quedar vacío tras eliminar espacios.

    Returns:
        Diccionario alineado con el JSON del CLI ``triage``: ``incident_id``,
        ``severity`` (P0–P3), ``component``, ``rationale``,
        ``recommended_team``, ``duplicate_group_key``, ``consistency_ratio``,
        ``strategy`` (``heuristic`` | ``langgraph_agent`` |
        ``heuristic_fallback``) y ``similar_incident_ids`` (lista ≤ 3).

    Errors / Raises:
        ValidationError: si ``incident_id`` o ``raw_text`` están vacíos tras
            ``.strip()``.
    """
    result = _service.triage_incident(incident_id, raw_text)
    return TriageResponse.model_validate(
        {
            **result.__dict__,
            "similar_incident_ids": list(result.similar_incident_ids),
        }
    ).model_dump(mode="json")


@mcp.tool()
def create_incident(
    title: str,
    raw_text: str,
    incident_id: str | None = None,
    created_at: str | None = None,
) -> dict:
    """Registra un incidente nuevo, lo clasifica y avisa de duplicados abiertos.

    Funcionamiento y efectos:
        Persiste el incidente en el almacén seleccionado por ``DATABASE_URL``,
        clasifica con el mismo ``TriageClassifierPort`` que ``triage_incident``
        (memoria semántica opcional, agente LangGraph o reglas) y consulta
        duplicados abiertos. Usa esta herramienta solo cuando debas crear un
        registro real; para clasificación sin escritura usa ``triage_incident``.
        Ante fallo del agente responde con clasificación determinista
        (``triage_strategy=heuristic_fallback``); sin clave de proveedor usa
        ``triage_strategy=heuristic``.

    Args:
        title: Título visible del incidente. Obligatorio; no vacío tras strip.
        raw_text: Cuerpo del reporte. Obligatorio; no vacío tras strip.
        incident_id: Id opcional. Si es ``None`` o solo espacios, el servicio
            genera un id ``INC-…``. Si se indica y ya existe, falla.
        created_at: Instante ISO-8601 naive opcional (p. ej.
            ``2026-11-09T09:00:00``). Si es ``None``, se usa la hora actual.
            Vacío, ilegible o con zona horaria → error de validación.

    Returns:
        Diccionario con la misma forma que el CLI ``create`` /
        ``IncidentCreatedResponse``: datos del incidente, clasificación
        (``severity``, ``component``, ``recommended_team``,
        ``duplicate_group_key``, ``triage_strategy``, ``similar_incident_ids``),
        ``is_duplicate`` y ``duplicate_of``.

    Errors / Raises:
        ValidationError: título/texto vacíos, ``created_at`` inválido u otras
            reglas de alta.
        IncidentAlreadyExistsError: el ``incident_id`` ya está registrado.
        PersistenceUnavailableError: el almacén no responde.
        ValueError: ``DATABASE_URL`` vacía o con esquema no soportado.
    """
    parsed_created = parse_optional_naive_datetime(
        created_at, field_name="created_at"
    )
    result = _service.create_incident(
        title,
        raw_text,
        incident_id=incident_id,
        created_at=parsed_created,
    )
    return IncidentCreatedResponse.model_validate(
        {
            **result.__dict__,
            "duplicate_of": list(result.duplicate_of),
            "similar_incident_ids": list(result.similar_incident_ids),
        }
    ).model_dump(mode="json")


@mcp.tool()
def get_active_incidents_summary(
    component: str | None = None,
    reference_time: str | None = None,
) -> dict:
    """Resume los incidentes activos (no resueltos) en un instante dado.

    Funcionamiento y efectos:
        Operación de solo lectura. Lista activos, evalúa SLA en el instante
        de referencia y agrega ``total_active`` y ``breached_count``. No
        modifica el almacén. Úsala para paneles o decisiones de escalamiento.

    Args:
        component: Filtro exacto de componente. Si es ``None``, vacío o solo
            espacios, se listan todos los componentes.
        reference_time: Instante ISO-8601 naive opcional. Si es ``None``, se
            usa el momento de la consulta. Vacío, ilegible o tz-aware → error.

    Returns:
        Diccionario con la misma forma que el CLI ``summary`` /
        ``ActiveIncidentsSummaryResponse``: ``total_active``,
        ``breached_count`` e ``incidents`` (cada ítem con ``incident_id``,
        ``title``, ``component``, ``severity``, ``status``,
        ``elapsed_minutes``, ``requires_escalation``).

    Errors / Raises:
        ValidationError: ``reference_time`` inválido.
        PersistenceUnavailableError: el almacén no responde.
        ValueError: configuración de base de datos inválida.
    """
    parsed = parse_reference_time(reference_time)
    result = _service.get_active_incidents_summary(
        component_filter=component,
        reference_time=parsed,
    )
    return ActiveIncidentsSummaryResponse.model_validate(result).model_dump()


@mcp.tool()
def evaluate_incident_sla(
    incident_id: str,
    reference_time: str | None = None,
) -> dict:
    """Audita el presupuesto SLA de un incidente ya persistido.

    Funcionamiento y efectos:
        Solo consulta: carga el incidente, aplica ADR-002 (24/7 para P0/P1;
        horario hábil para P2/P3) y devuelve minutos consumidos/restantes,
        breach y necesidad de escalamiento. No cambia el estado del incidente.

    Args:
        incident_id: Identificador del incidente almacenado.
        reference_time: Instante ISO-8601 naive opcional de evaluación. Si es
            ``None``, se usa la hora actual. No puede ser anterior a
            ``created_at`` del incidente. Vacío/tz-aware → error.

    Returns:
        Diccionario con la misma forma que el CLI ``sla`` /
        ``SLAEvaluationResponse``: ``incident_id``, ``elapsed_minutes``,
        ``allowed_minutes``, ``remaining_minutes``, ``is_breached``,
        ``requires_escalation``.

    Errors / Raises:
        ValidationError: ``reference_time`` inválido o anterior a
            ``created_at``.
        IncidentNotFoundError: equivalente a HTTP 404; el id no existe.
        PersistenceUnavailableError: el almacén no responde.
        ValueError: configuración de base de datos inválida.
    """
    parsed = parse_reference_time(reference_time)
    evaluation = _service.evaluate_incident_sla(incident_id, parsed)
    return SLAEvaluationResponse.model_validate(evaluation).model_dump()


@mcp.tool()
def search_similar_incidents(
    query: str,
    limit: int = 5,
    only_open: bool = True,
) -> list[dict]:
    """Busca incidentes similares por similitud coseno en el almacén vectorial.

    Funcionamiento y efectos:
        Opera sobre el índice semántico (embeddings + pgvector) cuando el
        runtime lo tiene configurado. Calcula similitud coseno entre el texto
        de consulta y los documentos indexados, y devuelve los mejores
        candidatos ordenados por ``similarity_score`` descendente. Es solo
        lectura: no crea ni modifica incidentes. Úsala para correlacionar
        reportes nuevos con fallas abiertas (o históricas) antes o después
        del alta.

    Args:
        query: Texto libre a comparar (p. ej. título + descripción del
            reporte). Obligatorio; no puede quedar vacío tras eliminar
            espacios.
        limit: Número máximo de resultados a devolver. Debe ser un entero
            mayor que 0. Por defecto ``5``.
        only_open: Si es ``True`` (default), restringe a estados abiertos
            (``OPEN``, ``IN_PROGRESS``, ``ESCALATION_REQUIRED``). Si es
            ``False``, incluye también incidentes resueltos indexados.

    Returns:
        Lista de diccionarios; cada elemento incluye:

        - ``incident_id``: identificador del candidato.
        - ``title``: título del incidente indexado.
        - ``component``: componente asociado.
        - ``status``: estado persistido del incidente.
        - ``similarity_score``: similitud coseno en ``[0, 1]`` (mayor =
          más parecido).
        - ``snippet``: extracto corto del ``raw_text`` indexado.

    Errors / Raises:
        ValidationError: si ``query`` queda vacío tras ``.strip()``, si
            ``limit <= 0``, o si el almacén vectorial no está configurado
            (p. ej. runtime SQLite o sin ``GEMINI_API_KEY``).
        PersistenceUnavailableError: si el store vectorial está configurado
            pero no responde (red, cuota de embeddings, PostgreSQL/pgvector).
        ValueError: ``DATABASE_URL`` vacía o con esquema no soportado al
            construir el servicio.
    """
    matches = _service.search_similar_incidents(
        query,
        limit=limit,
        only_open=only_open,
    )
    return [asdict(match) for match in matches]


@mcp.tool()
def check_health() -> dict:
    """Comprueba la conectividad real del almacén de incidentes.

    Funcionamiento y efectos:
        Ejecuta la sonda de salud del puerto de persistencia (p. ej.
        ``SELECT 1``). No modifica datos. Úsala para readiness operativo
        antes de altas o auditorías.

    Args:
        Ninguno.

    Returns:
        Diccionario ``{"status": "ok"|"error", "database":
        "connected"|"unavailable"}``, igual que el CLI ``health`` y
        ``GET /health``.

    Errors / Raises:
        ValueError: ``DATABASE_URL`` vacía o con esquema no soportado al
            construir el servicio/repositorio.
        PersistenceUnavailableError: si el adaptador propaga fallo al sondear
            (según implementación del repositorio).
    """
    result = _service.check_operational_health()
    return {"status": result.status, "database": result.database}


if __name__ == "__main__":
    _log("IncidentOps MCP escuchando en transporte stdio")
    mcp.run()
