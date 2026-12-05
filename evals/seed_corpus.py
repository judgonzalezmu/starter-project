"""Siembra reproducible del corpus canónico de evaluación en ``db-eval``.

Uso::

    uv run --env-file .env python -m evals.seed_corpus
"""

from __future__ import annotations

import json
import os
import sys
from datetime import datetime
from pathlib import Path
from typing import TypedDict
from urllib.parse import urlparse

import psycopg

from src.adapters.outbound.factory import create_incident_repository
from src.adapters.outbound.pgvector_semantic_store import PgVectorIncidentSemanticStore
from src.application.ports import IncidentRepositoryPort, IncidentSemanticSearchPort
from src.domain.models import Incident, SeverityLevel, TeamName

_PROJECT_ROOT = Path(__file__).resolve().parent.parent
_DEFAULT_SAMPLE_PATH = _PROJECT_ROOT / "data" / "sample_incidents.json"
_POSTGRES_PREFIX = "postgresql://"
_OPERATIONAL_DB_NAME = "incidentops"
_EVAL_DB_SUFFIX = "_eval"

# INC-1006 e INC-1008 quedan fuera a propósito (consultas de duplicación).
CORPUS_INCIDENT_IDS: tuple[str, ...] = (
    "INC-1001",
    "INC-1002",
    "INC-1003",
    "INC-1004",
    "INC-1005",
    "INC-1007",
    "INC-1009",
    "INC-1010",
)

_EXCLUDED_QUERY_IDS: frozenset[str] = frozenset({"INC-1006", "INC-1008"})


class _CanonicalMeta(TypedDict):
    title: str
    component: str
    severity: SeverityLevel
    recommended_team: TeamName
    duplicate_group_key: str


# Ground truth alineado a Spec 001 / Semanas 2–3 (no reclasificar en runtime).
CANONICAL_METADATA: dict[str, _CanonicalMeta] = {
    "INC-1001": {
        "title": "Gateway pagos HTTP 502",
        "component": "payments-gateway",
        "severity": "P0",
        "recommended_team": "Backend-Core",
        "duplicate_group_key": "payments-gateway:http-502-outage",
    },
    "INC-1002": {
        "title": "Cuenta individual bloqueada",
        "component": "auth-identity",
        "severity": "P2",
        "recommended_team": "Security-IAM",
        "duplicate_group_key": "UNIQUE-INC-1002",
    },
    "INC-1003": {
        "title": "Dashboard lento large dataset",
        "component": "reporting-api",
        "severity": "P2",
        "recommended_team": "Backend-Core",
        "duplicate_group_key": "LARGE-DATASET-REPORT-PERFORMANCE",
    },
    "INC-1004": {
        "title": "Color botón exportar CSV",
        "component": "frontend-ui",
        "severity": "P3",
        "recommended_team": "Backend-Core",
        "duplicate_group_key": "UNIQUE-INC-1004",
    },
    "INC-1005": {
        "title": "Pool PostgreSQL saturado",
        "component": "database-cluster",
        "severity": "P1",
        "recommended_team": "Data-DBA",
        "duplicate_group_key": "UNIQUE-INC-1005",
    },
    "INC-1007": {
        "title": "IDOR company_id en PDF",
        "component": "reporting-api",
        "severity": "P0",
        "recommended_team": "Security-IAM",
        "duplicate_group_key": "UNIQUE-INC-1007",
    },
    "INC-1009": {
        "title": "Export Excel lenta",
        "component": "reporting-api",
        "severity": "P2",
        "recommended_team": "Backend-Core",
        "duplicate_group_key": "UNIQUE-INC-1009",
    },
    "INC-1010": {
        "title": "TLS staging por vencer",
        "component": "infra-certificates",
        "severity": "P3",
        "recommended_team": "Platform-SRE",
        "duplicate_group_key": "UNIQUE-INC-1010",
    },
}

_RESET_TABLES: tuple[str, ...] = ("incident_embeddings", "incidents")


def _database_name(dsn: str) -> str:
    path = urlparse(dsn).path.lstrip("/")
    return path.split("/")[0] if path else ""


def resolve_eval_database_url() -> str:
    """Valida ``EVAL_DATABASE_URL`` y rechaza la BD operativa ``incidentops``.

    Exige esquema PostgreSQL, nombre de BD terminado en ``_eval``, que no sea
    exactamente ``incidentops`` y que no coincida con ``DATABASE_URL``.
    """
    raw = os.environ.get("EVAL_DATABASE_URL")
    if raw is None or raw.strip() == "":
        raise ValueError(
            "EVAL_DATABASE_URL es obligatoria y debe apuntar a una BD *_eval."
        )

    eval_dsn = raw.strip()
    if not eval_dsn.lower().startswith(_POSTGRES_PREFIX):
        raise ValueError(
            "EVAL_DATABASE_URL debe usar el esquema postgresql://."
        )

    db_name = _database_name(eval_dsn)
    if db_name == "" or db_name == _OPERATIONAL_DB_NAME:
        raise ValueError(
            "EVAL_DATABASE_URL no puede apuntar a la base operativa incidentops."
        )
    if not db_name.endswith(_EVAL_DB_SUFFIX):
        raise ValueError(
            "EVAL_DATABASE_URL debe apuntar a una base cuyo nombre termine en _eval."
        )

    operational = (os.environ.get("DATABASE_URL") or "").strip()
    if operational and eval_dsn == operational:
        raise ValueError(
            "EVAL_DATABASE_URL no puede coincidir con DATABASE_URL."
        )

    return eval_dsn


def reset_eval_tables(eval_dsn: str) -> None:
    """Trunca ``incident_embeddings`` e ``incidents`` en ``db-eval`` si existen."""
    with psycopg.connect(eval_dsn, connect_timeout=3) as conn:
        for table_name in _RESET_TABLES:
            exists = conn.execute(
                """
                SELECT 1
                FROM information_schema.tables
                WHERE table_schema = 'public' AND table_name = %s
                """,
                (table_name,),
            ).fetchone()
            if exists is not None:
                # Nombres fijos del módulo; no interpolar entrada de usuario.
                conn.execute(f"TRUNCATE TABLE {table_name}")
        conn.commit()


def load_seed_corpus(sample_path: Path | str | None = None) -> list[Incident]:
    """Carga los 8 incidentes canónicos desde sample, excluyendo consultas de dup."""
    path = Path(sample_path) if sample_path is not None else _DEFAULT_SAMPLE_PATH
    rows: list[dict[str, str]] = json.loads(path.read_text(encoding="utf-8"))
    by_id = {row["id"]: row for row in rows if "id" in row}

    for excluded_id in _EXCLUDED_QUERY_IDS:
        # Defensa en profundidad: nunca incluir consultas de duplicación.
        by_id.pop(excluded_id, None)

    incidents: list[Incident] = []
    for incident_id in CORPUS_INCIDENT_IDS:
        if incident_id in _EXCLUDED_QUERY_IDS:
            continue
        row = by_id.get(incident_id)
        if row is None:
            raise ValueError(
                f"Falta el incidente canónico {incident_id} en {path.name}."
            )
        meta = CANONICAL_METADATA[incident_id]
        incidents.append(
            Incident(
                incident_id=incident_id,
                title=meta["title"],
                component=meta["component"],
                severity=meta["severity"],
                status="OPEN",
                created_at=datetime.fromisoformat(row["created_at"]),
                resolved_at=None,
                raw_text=row["raw_text"],
                recommended_team=meta["recommended_team"],
                duplicate_group_key=meta["duplicate_group_key"],
            )
        )

    if len(incidents) != len(CORPUS_INCIDENT_IDS):
        raise ValueError(
            f"Se esperaban {len(CORPUS_INCIDENT_IDS)} incidentes canónicos; "
            f"se cargaron {len(incidents)}."
        )
    return incidents


def seed_eval_corpus(
    repository: IncidentRepositoryPort,
    semantic_store: IncidentSemanticSearchPort | None = None,
    sample_path: Path | str | None = None,
) -> list[str]:
    """Siembra los 8 incidentes canónicos (inyectable para pruebas offline)."""
    seeded: list[str] = []
    for incident in load_seed_corpus(sample_path):
        repository.save_incident(incident)
        if semantic_store is not None:
            semantic_store.index_incident(
                incident_id=incident.incident_id,
                title=incident.title,
                raw_text=incident.raw_text,
                component=incident.component,
                status=incident.status,
            )
        seeded.append(incident.incident_id)
    return seeded


def prepare_eval_environment() -> list[str]:
    """Valida ``EVAL_DATABASE_URL``, limpia ``db-eval`` y siembra el corpus."""
    eval_dsn = resolve_eval_database_url()
    reset_eval_tables(eval_dsn)
    repository = create_incident_repository(eval_dsn)
    semantic_store = PgVectorIncidentSemanticStore(dsn=eval_dsn)
    return seed_eval_corpus(repository, semantic_store=semantic_store)


def main() -> int:
    """Punto de entrada CLI: valida entorno, siembra e imprime los 8 IDs."""
    if not (os.environ.get("GEMINI_API_KEY") or "").strip():
        print(
            "GEMINI_API_KEY es obligatoria para indexar embeddings en db-eval.",
            file=sys.stderr,
        )
        return 1

    try:
        resolve_eval_database_url()
        indexed_ids = prepare_eval_environment()
    except ValueError as exc:
        print(str(exc), file=sys.stderr)
        return 1

    print("Corpus indexado en db-eval:")
    for incident_id in indexed_ids:
        print(incident_id)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
