"""Adaptador LangGraph de detección de duplicados abiertos."""

from __future__ import annotations

import os
from dataclasses import replace
from typing import Literal, TypedDict

from langchain_google_genai import ChatGoogleGenerativeAI
from langgraph.graph import END, START, StateGraph
from langgraph.types import Command
from pydantic import BaseModel, Field

from src.adapters.outbound.observability import configure_mlflow_tracing
from src.application.ports import (
    IncidentRepositoryPort,
    IncidentSemanticSearchPort,
    PersistenceUnavailableError,
)
from src.domain.models import (
    DuplicateDetectionResult,
    SimilarIncidentMatch,
)

_DEFAULT_CHAT_MODEL = "gemini-3.5-flash-lite"
_LLM_TIMEOUT_SECONDS = 30.0
_SEMANTIC_MIN_SIMILARITY = 0.50
_SEMANTIC_LIMIT = 5

_HEURISTIC_RATIONALE = (
    "Coincidencia exacta por duplicate_group_key en incidentes abiertos."
)
_SHORT_CIRCUIT_RATIONALE = (
    "Sin candidatos semánticos por encima del umbral; no se invocó el LLM."
)


class _LlmDuplicateVerdict(BaseModel):
    """Salida estructurada del LLM para verificación de duplicados."""

    is_duplicate: bool = Field(
        description="True si al menos un candidato es el mismo incidente o causa raíz."
    )
    duplicate_of: list[str] = Field(
        default_factory=list,
        description="Ids de candidatos que son duplicados reales del incidente nuevo.",
    )
    rationale: str = Field(
        description="Justificación breve de la decisión (misma falla vs falso positivo)."
    )


class _DuplicateGraphState(TypedDict, total=False):
    incident_id: str
    title: str
    raw_text: str
    duplicate_group_key: str
    candidates: list[SimilarIncidentMatch]
    retrieval_failed: bool
    result: DuplicateDetectionResult | None


class HeuristicDuplicateDetector:
    """Fallback determinista: duplicados abiertos por `duplicate_group_key`."""

    def __init__(self, repository: IncidentRepositoryPort) -> None:
        self._repository = repository

    def detect_open_duplicates(
        self,
        incident_id: str,
        title: str,
        raw_text: str,
        duplicate_group_key: str,
    ) -> DuplicateDetectionResult:
        del title, raw_text  # Contrato del puerto; la heurística solo usa la clave.
        open_matches = self._repository.find_open_duplicates(duplicate_group_key)
        ids = [
            incident.incident_id
            for incident in open_matches
            if incident.incident_id != incident_id
        ]
        return DuplicateDetectionResult(
            is_duplicate=bool(ids),
            duplicate_of=ids,
            strategy="heuristic",
            rationale=_HEURISTIC_RATIONALE,
            candidate_ids=list(ids),
        )


class LangGraphDuplicateDetector:
    """Detección semántica + LLM con fallback heurístico vía StateGraph."""

    def __init__(
        self,
        semantic_search: IncidentSemanticSearchPort,
        repository: IncidentRepositoryPort,
    ) -> None:
        configure_mlflow_tracing()
        self._semantic_search = semantic_search
        self._heuristic = HeuristicDuplicateDetector(repository)
        self._graph = self._build_graph()

    def detect_open_duplicates(
        self,
        incident_id: str,
        title: str,
        raw_text: str,
        duplicate_group_key: str,
    ) -> DuplicateDetectionResult:
        final_state = self._graph.invoke(
            {
                "incident_id": incident_id,
                "title": title,
                "raw_text": raw_text,
                "duplicate_group_key": duplicate_group_key,
                "candidates": [],
                "retrieval_failed": False,
                "result": None,
            }
        )
        result = final_state.get("result")
        if result is None:
            return self._run_heuristic_fallback(
                incident_id=incident_id,
                title=title,
                raw_text=raw_text,
                duplicate_group_key=duplicate_group_key,
            )
        return result

    def _build_graph(self):
        builder: StateGraph = StateGraph(_DuplicateGraphState)
        builder.add_node("retrieve_candidates", self._retrieve_candidates)
        builder.add_node("verify_duplicates", self._verify_duplicates)
        builder.add_node("fallback_heuristic", self._fallback_heuristic)
        builder.add_edge(START, "retrieve_candidates")
        builder.add_conditional_edges(
            "retrieve_candidates",
            self._route_after_retrieval,
            {
                "fallback_heuristic": "fallback_heuristic",
                "verify_duplicates": "verify_duplicates",
                END: END,
            },
        )
        builder.add_edge("verify_duplicates", END)
        builder.add_edge("fallback_heuristic", END)
        return builder.compile()

    def _retrieve_candidates(self, state: _DuplicateGraphState) -> dict:
        title = state["title"]
        raw_text = state["raw_text"]
        incident_id = state["incident_id"]
        query_text = f"{title}\n{raw_text}"
        try:
            candidates = self._semantic_search.search_similar(
                query_text,
                limit=_SEMANTIC_LIMIT,
                only_open=True,
                exclude_incident_id=incident_id,
                min_similarity=_SEMANTIC_MIN_SIMILARITY,
            )
        except (PersistenceUnavailableError, Exception):
            return {
                "candidates": [],
                "retrieval_failed": True,
                "result": None,
            }

        if not candidates:
            return {
                "candidates": [],
                "retrieval_failed": False,
                "result": DuplicateDetectionResult(
                    is_duplicate=False,
                    duplicate_of=[],
                    strategy="semantic_short_circuit",
                    rationale=_SHORT_CIRCUIT_RATIONALE,
                    candidate_ids=[],
                ),
            }

        return {
            "candidates": candidates,
            "retrieval_failed": False,
            "result": None,
        }

    def _route_after_retrieval(
        self, state: _DuplicateGraphState
    ) -> Literal["fallback_heuristic", "verify_duplicates"] | str:
        if state.get("retrieval_failed"):
            return "fallback_heuristic"
        candidates = state.get("candidates") or []
        if len(candidates) == 0:
            return END
        return "verify_duplicates"

    def _verify_duplicates(
        self, state: _DuplicateGraphState
    ) -> dict | Command:
        api_key = (os.environ.get("GEMINI_API_KEY") or "").strip()
        if not api_key:
            return Command(goto="fallback_heuristic")

        candidates = state.get("candidates") or []
        candidate_ids = [match.incident_id for match in candidates]
        try:
            llm = ChatGoogleGenerativeAI(
                model=os.environ.get("GEMINI_MODEL", _DEFAULT_CHAT_MODEL),
                google_api_key=api_key,
                timeout=_LLM_TIMEOUT_SECONDS,
            )
            structured = llm.with_structured_output(_LlmDuplicateVerdict)
            prompt = _build_verification_prompt(
                title=state["title"],
                raw_text=state["raw_text"],
                candidates=candidates,
            )
            verdict = structured.invoke(prompt)
            if not isinstance(verdict, _LlmDuplicateVerdict):
                return Command(goto="fallback_heuristic")

            allowed = set(candidate_ids)
            duplicate_of = [
                incident_id
                for incident_id in verdict.duplicate_of
                if incident_id in allowed
            ]
            is_duplicate = bool(duplicate_of) if verdict.is_duplicate else False
            if not verdict.is_duplicate:
                duplicate_of = []

            return {
                "result": DuplicateDetectionResult(
                    is_duplicate=is_duplicate,
                    duplicate_of=duplicate_of,
                    strategy="semantic_llm",
                    rationale=verdict.rationale.strip()
                    or "Verificación semántica con LLM.",
                    candidate_ids=list(candidate_ids),
                ),
            }
        except Exception:
            return Command(goto="fallback_heuristic")

    def _fallback_heuristic(self, state: _DuplicateGraphState) -> dict:
        result = self._run_heuristic_fallback(
            incident_id=state["incident_id"],
            title=state["title"],
            raw_text=state["raw_text"],
            duplicate_group_key=state["duplicate_group_key"],
        )
        return {"result": result}

    def _run_heuristic_fallback(
        self,
        incident_id: str,
        title: str,
        raw_text: str,
        duplicate_group_key: str,
    ) -> DuplicateDetectionResult:
        heuristic = self._heuristic.detect_open_duplicates(
            incident_id=incident_id,
            title=title,
            raw_text=raw_text,
            duplicate_group_key=duplicate_group_key,
        )
        return replace(heuristic, strategy="heuristic_fallback")


def _build_verification_prompt(
    title: str,
    raw_text: str,
    candidates: list[SimilarIncidentMatch],
) -> str:
    lines = [
        "Eres un analista de incidentes. Decide qué candidatos son duplicados reales",
        "del incidente nuevo (misma falla o causa raíz probable).",
        "Rechaza falsos positivos que solo compartan el mismo componente u otras",
        "coincidencias superficiales.",
        "",
        "Incidente nuevo:",
        f"- title: {title}",
        f"- raw_text: {raw_text}",
        "",
        "Candidatos recuperados por similitud semántica:",
    ]
    for match in candidates:
        lines.extend(
            [
                f"- id={match.incident_id}",
                f"  title={match.title}",
                f"  component={match.component}",
                f"  status={match.status}",
                f"  similarity_score={match.similarity_score:.4f}",
                f"  snippet={match.snippet}",
            ]
        )
    lines.extend(
        [
            "",
            "Devuelve is_duplicate, duplicate_of (solo ids de la lista de candidatos)",
            "y rationale breve.",
        ]
    )
    return "\n".join(lines)
