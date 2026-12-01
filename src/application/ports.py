"""Puertos secundarios de la aplicación. Los adaptadores outbound los implementan."""

from __future__ import annotations

from typing import Protocol, runtime_checkable

from src.domain.models import (
    DuplicateDetectionResult,
    Incident,
    IncidentStatus,
    SimilarIncidentMatch,
    TriageResult,
)


class PersistenceUnavailableError(Exception):
    """El almacén no pudo completar la operación (driver/red). No inventar datos."""


@runtime_checkable
class IncidentRepositoryPort(Protocol):
    """Contrato de persistencia de incidentes. La aplicación no conoce el motor."""

    def save_incident(self, incident: Incident) -> None:
        """Inserta o reemplaza un incidente por `incident_id`."""

    def get_incident(self, incident_id: str) -> Incident | None:
        """Recupera un incidente o `None` si no existe."""

    def find_open_duplicates(self, duplicate_group_key: str) -> list[Incident]:
        """Busca activos con la misma clave de duplicado. H002 no empareja."""

    def list_active_incidents(self, component_filter: str | None = None) -> list[Incident]:
        """Devuelve incidentes `OPEN` e `IN_PROGRESS`, sin orden de presentación."""

    def check_health(self) -> bool:
        """Informa si el almacén responde."""


@runtime_checkable
class IncidentSemanticSearchPort(Protocol):
    """Indexación y consulta de similitud; el adaptador oculta embeddings/pgvector."""

    def index_incident(
        self,
        incident_id: str,
        title: str,
        raw_text: str,
        component: str,
        status: IncidentStatus,
    ) -> None:
        """Indexa o actualiza el documento semántico de un incidente."""

    def search_similar(
        self,
        query_text: str,
        limit: int = 5,
        only_open: bool = True,
        exclude_incident_id: str | None = None,
        min_similarity: float = 0.45,
    ) -> list[SimilarIncidentMatch]:
        """Devuelve candidatos similares ordenados por score descendente."""


@runtime_checkable
class DuplicateDetectorPort(Protocol):
    """Detección de duplicados abiertos; el adaptador oculta la estrategia concreta."""

    def detect_open_duplicates(
        self,
        incident_id: str,
        title: str,
        raw_text: str,
        duplicate_group_key: str,
    ) -> DuplicateDetectionResult:
        """Evalúa duplicados abiertos para el incidente dado."""


@runtime_checkable
class TriageClassifierPort(Protocol):
    """Clasificación de reportes; el adaptador oculta reglas, agente o dobles."""

    def classify(self, incident_id: str, raw_text: str) -> TriageResult:
        """Produce un ``TriageResult`` completo (incluidos strategy y similares)."""
