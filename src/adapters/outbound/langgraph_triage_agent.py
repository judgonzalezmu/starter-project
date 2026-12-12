"""Adaptador outbound de triaje: reglas directas y agente LangGraph con fallback."""

from __future__ import annotations

import os
from dataclasses import replace
from typing import Any, Literal, TypedDict

from langchain_google_genai import ChatGoogleGenerativeAI
from langgraph.graph import END, START, StateGraph
from pydantic import BaseModel, Field

from src.adapters.outbound.observability import configure_mlflow_tracing
from src.application.ports import IncidentSemanticSearchPort
from src.domain.models import SimilarIncidentMatch, TeamName, TriageResult
from src.domain.triage_rules import classify_incident_report

_DEFAULT_CHAT_MODEL = "gemini-3.5-flash-lite"
_LLM_TIMEOUT_SECONDS = 30.0
_SEMANTIC_MIN_SIMILARITY = 0.45
_SEMANTIC_LIMIT = 3
_VALID_TEAMS: frozenset[str] = frozenset(
    {"Backend-Core", "Platform-SRE", "Data-DBA", "Security-IAM"}
)
_VALID_SEVERITIES: frozenset[str] = frozenset({"P0", "P1", "P2", "P3"})


class _LlmTriageVerdict(BaseModel):
    """Salida estructurada del LLM para clasificación de triaje."""

    severity: Literal["P0", "P1", "P2", "P3"] = Field(
        description="Severidad por impacto/alcance, no por palabras sueltas."
    )
    component: str = Field(description="Componente afectado (p. ej. payments-gateway).")
    rationale: str = Field(description="Justificación breve de la clasificación.")
    recommended_team: Literal[
        "Backend-Core", "Platform-SRE", "Data-DBA", "Security-IAM"
    ] = Field(description="Equipo canónico IncidentOps.")
    duplicate_group_key: str = Field(
        description="Clave de agrupación de duplicados (canónica si aplica)."
    )


class _TriageGraphState(TypedDict, total=False):
    incident_id: str
    raw_text: str
    similar_matches: list[SimilarIncidentMatch]
    similar_ids: list[str]
    result: TriageResult | None
    needs_fallback: bool


class RuleBasedTriageClassifier:
    """Adapta ``classify_incident_report`` con ``strategy`` heurística o fallback."""

    def __init__(self, *, fallback: bool = False) -> None:
        self._fallback = fallback

    def classify(self, incident_id: str, raw_text: str) -> TriageResult:
        base = classify_incident_report(incident_id, raw_text)
        strategy = "heuristic_fallback" if self._fallback else "heuristic"
        return replace(base, strategy=strategy, similar_incident_ids=())


class LangGraphTriageAgent:
    """StateGraph: retrieve → reason → fallback condicional."""

    def __init__(
        self,
        semantic_store: IncidentSemanticSearchPort | None = None,
        *,
        chat_model: Any | None = None,
    ) -> None:
        configure_mlflow_tracing()
        self._semantic_store = semantic_store
        self._chat_model = chat_model
        self._fallback = RuleBasedTriageClassifier(fallback=True)
        self._graph = self._build_graph()

    def classify(self, incident_id: str, raw_text: str) -> TriageResult:
        final_state = self._graph.invoke(
            {
                "incident_id": incident_id,
                "raw_text": raw_text,
                "similar_matches": [],
                "similar_ids": [],
                "result": None,
                "needs_fallback": False,
            }
        )
        result = final_state.get("result")
        if result is None:
            return self._run_fallback(
                incident_id,
                raw_text,
                tuple(final_state.get("similar_ids") or ()),
            )
        return result

    def _build_graph(self):
        builder: StateGraph = StateGraph(_TriageGraphState)
        builder.add_node("retrieve_similar_incidents", self._retrieve_similar)
        builder.add_node("reason_triage", self._reason_triage)
        builder.add_node("fallback_rule_based", self._fallback_node)
        builder.add_edge(START, "retrieve_similar_incidents")
        builder.add_edge("retrieve_similar_incidents", "reason_triage")
        builder.add_conditional_edges(
            "reason_triage",
            self._route_after_reason,
            {
                "fallback_rule_based": "fallback_rule_based",
                END: END,
            },
        )
        builder.add_edge("fallback_rule_based", END)
        return builder.compile()

    def _retrieve_similar(self, state: _TriageGraphState) -> dict:
        raw_text = state["raw_text"]
        incident_id = state["incident_id"]
        if self._semantic_store is None:
            return {"similar_matches": [], "similar_ids": []}
        try:
            matches = self._semantic_store.search_similar(
                raw_text,
                limit=_SEMANTIC_LIMIT,
                only_open=False,
                exclude_incident_id=incident_id,
                min_similarity=_SEMANTIC_MIN_SIMILARITY,
            )
        except Exception:
            return {"similar_matches": [], "similar_ids": []}
        ids = [match.incident_id for match in matches[:_SEMANTIC_LIMIT]]
        return {"similar_matches": list(matches[:_SEMANTIC_LIMIT]), "similar_ids": ids}

    def _reason_triage(self, state: _TriageGraphState) -> dict:
        similar_ids = list(state.get("similar_ids") or [])
        similar_matches = list(state.get("similar_matches") or [])
        try:
            model = self._chat_model
            if model is None:
                api_key = (os.environ.get("GEMINI_API_KEY") or "").strip()
                if not api_key:
                    return {"needs_fallback": True, "result": None}
                model = ChatGoogleGenerativeAI(
                    model=os.environ.get("GEMINI_MODEL", _DEFAULT_CHAT_MODEL),
                    google_api_key=api_key,
                    timeout=_LLM_TIMEOUT_SECONDS,
                )
            structured = model.with_structured_output(_LlmTriageVerdict)
            prompt = _build_triage_prompt(
                incident_id=state["incident_id"],
                raw_text=state["raw_text"],
                similar_matches=similar_matches,
            )
            verdict = structured.invoke(prompt)
            if not isinstance(verdict, _LlmTriageVerdict):
                return {"needs_fallback": True, "result": None}
            if (
                verdict.severity not in _VALID_SEVERITIES
                or verdict.recommended_team not in _VALID_TEAMS
            ):
                return {"needs_fallback": True, "result": None}
            team: TeamName = verdict.recommended_team  # type: ignore[assignment]
            return {
                "needs_fallback": False,
                "result": TriageResult(
                    incident_id=state["incident_id"],
                    severity=verdict.severity,  # type: ignore[arg-type]
                    component=verdict.component.strip() or "unknown",
                    rationale=verdict.rationale.strip()
                    or "Clasificación agéntica con contexto histórico.",
                    recommended_team=team,
                    duplicate_group_key=verdict.duplicate_group_key.strip()
                    or f"ungrouped:{state['incident_id']}",
                    consistency_ratio=1.0,
                    strategy="langgraph_agent",
                    similar_incident_ids=tuple(similar_ids[:_SEMANTIC_LIMIT]),
                ),
            }
        except Exception:
            return {"needs_fallback": True, "result": None}

    def _route_after_reason(self, state: _TriageGraphState) -> str:
        if state.get("needs_fallback") or state.get("result") is None:
            return "fallback_rule_based"
        return END

    def _fallback_node(self, state: _TriageGraphState) -> dict:
        similar_ids = tuple(state.get("similar_ids") or ())
        return {
            "result": self._run_fallback(
                state["incident_id"],
                state["raw_text"],
                similar_ids,
            )
        }

    def _run_fallback(
        self,
        incident_id: str,
        raw_text: str,
        similar_ids: tuple[str, ...],
    ) -> TriageResult:
        base = self._fallback.classify(incident_id, raw_text)
        return replace(
            base,
            similar_incident_ids=similar_ids[:_SEMANTIC_LIMIT],
        )


def _build_triage_prompt(
    incident_id: str,
    raw_text: str,
    similar_matches: list[SimilarIncidentMatch],
) -> str:
    lines = [
        "Eres el clasificador de triaje de IncidentOps.",
        "Asigna severidad por impacto/alcance (no por palabras sueltas como «hoy» o «urgente»).",
        "Severidades: P0 (crítico sistémico), P1 (grave), P2 (moderado), P3 (bajo).",
        "Equipos válidos únicamente: Backend-Core, Platform-SRE, Data-DBA, Security-IAM.",
        "Outage de pasarela con HTTP 502 que impide cobros → P0, Backend-Core,",
        "duplicate_group_key=payments-gateway:http-502-outage, component=payments-gateway.",
        "Bloqueo de cuenta individual (aunque diga «hoy») → P2, Security-IAM (nunca P0 solo por «hoy»).",
        "Exposición de datos entre organizaciones/tenants → P0, Security-IAM.",
        f"Incidente a clasificar: {incident_id}",
        f"Texto del reporte:\n{raw_text}",
        "",
        "Incidentes similares de referencia (historial; no son playbooks):",
    ]
    if not similar_matches:
        lines.append("(ninguno recuperado; clasifica solo con el texto)")
    else:
        for match in similar_matches:
            lines.append(
                f"- {match.incident_id} [{match.status}] component={match.component} "
                f"score={match.similarity_score:.2f}: {match.title} | {match.snippet}"
            )
    lines.append(
        "Devuelve severity, component, rationale, recommended_team y duplicate_group_key."
    )
    return "\n".join(lines)
