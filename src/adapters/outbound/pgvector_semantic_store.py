"""Adaptador pgvector de búsqueda semántica de incidentes."""

from __future__ import annotations

import os
import threading
from typing import Any, Protocol

import psycopg
from langchain_google_genai import GoogleGenerativeAIEmbeddings
from pgvector.psycopg import register_vector
from psycopg.rows import dict_row

from src.application.ports import PersistenceUnavailableError
from src.domain.models import IncidentStatus, SimilarIncidentMatch

_CONNECT_TIMEOUT_SECONDS = 3
_EMBEDDING_DIM = 768
_SNIPPET_MAX_LEN = 240
_OPEN_STATUSES = ("OPEN", "IN_PROGRESS", "ESCALATION_REQUIRED")
_UNAVAILABLE_MSG = "El almacén de datos no está disponible."


class _EmbeddingProvider(Protocol):
    def embed_query(self, text: str) -> list[float]: ...


def _default_embeddings() -> GoogleGenerativeAIEmbeddings:
    return GoogleGenerativeAIEmbeddings(
        model=os.environ.get("GEMINI_EMBEDDING_MODEL", "gemini-embedding-001"),
        google_api_key=os.environ.get("GEMINI_API_KEY"),
        output_dimensionality=_EMBEDDING_DIM,
    )


def _snippet_from_raw_text(raw_text: str) -> str:
    if len(raw_text) <= _SNIPPET_MAX_LEN:
        return raw_text
    return raw_text[:_SNIPPET_MAX_LEN] + "..."


class PgVectorIncidentSemanticStore:
    """Indexa y busca incidentes similares con embeddings + pgvector."""

    def __init__(
        self,
        dsn: str,
        embeddings: _EmbeddingProvider | None = None,
    ) -> None:
        self._dsn = dsn
        self._embeddings: _EmbeddingProvider = (
            embeddings if embeddings is not None else _default_embeddings()
        )
        self._connection: psycopg.Connection[Any] | None = None
        self._lock = threading.Lock()

    def index_incident(
        self,
        incident_id: str,
        title: str,
        raw_text: str,
        component: str,
        status: IncidentStatus,
    ) -> None:
        document = f"{title}\n{raw_text}".strip()
        embedding = self._embeddings.embed_query(document)
        with self._lock:
            try:
                conn = self._ensure_connection()
                conn.execute(
                    """
                    INSERT INTO incident_embeddings
                        (incident_id, title, raw_text, component, status, embedding)
                    VALUES (%s, %s, %s, %s, %s, %s)
                    ON CONFLICT (incident_id) DO UPDATE SET
                        title = EXCLUDED.title,
                        raw_text = EXCLUDED.raw_text,
                        component = EXCLUDED.component,
                        status = EXCLUDED.status,
                        embedding = EXCLUDED.embedding
                    """,
                    (incident_id, title, raw_text, component, status, embedding),
                )
                conn.commit()
            except psycopg.Error as exc:
                self._recover_after_error()
                raise PersistenceUnavailableError(_UNAVAILABLE_MSG) from exc

    def search_similar(
        self,
        query_text: str,
        limit: int = 5,
        only_open: bool = True,
        exclude_incident_id: str | None = None,
        min_similarity: float = 0.45,
    ) -> list[SimilarIncidentMatch]:
        query_embedding = self._embeddings.embed_query(query_text)
        filters: list[str] = [
            "1 - (embedding <=> %s::vector) >= %s",
        ]
        params: list[Any] = [query_embedding, query_embedding, min_similarity]

        if only_open:
            placeholders = ", ".join("%s" for _ in _OPEN_STATUSES)
            filters.append(f"status IN ({placeholders})")
            params.extend(_OPEN_STATUSES)

        if exclude_incident_id is not None:
            filters.append("incident_id <> %s")
            params.append(exclude_incident_id)

        params.extend([query_embedding, limit])
        where_clause = " AND ".join(filters)
        sql = f"""
            SELECT incident_id, title, component, status, raw_text,
                   1 - (embedding <=> %s::vector) AS similarity_score
            FROM incident_embeddings
            WHERE {where_clause}
            ORDER BY embedding <=> %s::vector
            LIMIT %s
        """

        with self._lock:
            try:
                conn = self._ensure_connection()
                rows = conn.execute(sql, params).fetchall()
                return [
                    SimilarIncidentMatch(
                        incident_id=row["incident_id"],
                        title=row["title"],
                        component=row["component"],
                        status=row["status"],
                        similarity_score=float(row["similarity_score"]),
                        snippet=_snippet_from_raw_text(row["raw_text"] or ""),
                    )
                    for row in rows
                ]
            except psycopg.Error as exc:
                self._recover_after_error()
                raise PersistenceUnavailableError(_UNAVAILABLE_MSG) from exc

    def _ensure_connection(self) -> psycopg.Connection[Any]:
        if self._connection is not None and not self._connection.closed:
            return self._connection
        self._connection = psycopg.connect(
            self._dsn,
            connect_timeout=_CONNECT_TIMEOUT_SECONDS,
            row_factory=dict_row,
        )
        self._init_schema(self._connection)
        return self._connection

    def _init_schema(self, conn: psycopg.Connection[Any]) -> None:
        conn.execute("CREATE EXTENSION IF NOT EXISTS vector")
        conn.commit()
        register_vector(conn)
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS incident_embeddings (
                incident_id TEXT PRIMARY KEY,
                title TEXT NOT NULL,
                raw_text TEXT NOT NULL,
                component TEXT NOT NULL,
                status TEXT NOT NULL,
                embedding vector(768) NOT NULL
            )
            """
        )
        conn.execute(
            """
            CREATE INDEX IF NOT EXISTS idx_incident_embeddings_hnsw
            ON incident_embeddings
            USING hnsw (embedding vector_cosine_ops)
            """
        )
        conn.commit()

    def _recover_after_error(self) -> None:
        if self._connection is None:
            return
        try:
            self._connection.rollback()
        except psycopg.Error:
            pass
        try:
            self._connection.close()
        except psycopg.Error:
            pass
        self._connection = None
