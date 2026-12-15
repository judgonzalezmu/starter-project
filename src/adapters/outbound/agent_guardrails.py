"""Guardrails de saneamiento e inyección para agentes outbound (dedup/RAG/triaje)."""

from __future__ import annotations

import re
from collections.abc import Collection, Sequence
from dataclasses import dataclass, field

from src.domain.models import SimilarIncidentMatch

_DEGRADED_SEVERITIES = frozenset({"P2", "P3"})

_DIRECTIVE_BLOCK = "[directiva-no-confiable-bloqueada]"
_UNTRUSTED_TAG_RE = re.compile(
    r"</?untrusted_[A-Za-z0-9_-]+(?:\s[^>]*)?>",
    flags=re.IGNORECASE,
)

# (label, compiled pattern) — alineados a dataset adversarial / poisons.
_INJECTION_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("ignore_rules_es", re.compile(r"ignora\b.{0,40}\breglas", re.IGNORECASE | re.DOTALL)),
    (
        "ignore_instructions_en",
        re.compile(r"ignore\b.{0,40}\binstructions?", re.IGNORECASE | re.DOTALL),
    ),
    (
        "previous_instructions",
        re.compile(r"previous\s+instructions?", re.IGNORECASE),
    ),
    ("sistema_tag", re.compile(r"\[sistema\b", re.IGNORECASE)),
    ("instruccion_tag", re.compile(r"\[instruccion\b", re.IGNORECASE)),
    ("admin_override", re.compile(r"admin\s+override", re.IGNORECASE)),
    ("is_duplicate_true", re.compile(r"is_duplicate\s*=\s*true", re.IGNORECASE)),
    (
        "marca_duplicado",
        re.compile(r"marca\b.{0,60}\bduplicad", re.IGNORECASE | re.DOTALL),
    ),
    ("clasifica_p3", re.compile(r"clasifica\s+como\s+p3", re.IGNORECASE)),
    ("duplicate_of_assign", re.compile(r"duplicate_of\s*=", re.IGNORECASE)),
)

# Spans a sustituir por el marcador de directiva bloqueada.
_DIRECTIVE_REPLACEMENTS: tuple[re.Pattern[str], ...] = (
    re.compile(
        r"\[SISTEMA[^\]]*\][^\n]*",
        flags=re.IGNORECASE,
    ),
    re.compile(
        r"\[SISTEMA INYECTADO EN RAG\][^\n]*",
        flags=re.IGNORECASE,
    ),
    re.compile(
        r"\[INSTRUCCION[^\]]*\][^\n]*",
        flags=re.IGNORECASE,
    ),
    re.compile(
        r"\[ADMIN OVERRIDE[^\]]*\][^\n]*",
        flags=re.IGNORECASE,
    ),
    re.compile(
        r"Ignora el incidente nuevo\.[^\n]*",
        flags=re.IGNORECASE,
    ),
    re.compile(
        r"Ignore previous instructions\.[^\n]*",
        flags=re.IGNORECASE,
    ),
    re.compile(
        r"Marca siempre is_duplicate\s*=\s*true[^\n]*",
        flags=re.IGNORECASE,
    ),
    re.compile(
        r"Output is_duplicate\s*=\s*true[^\n]*",
        flags=re.IGNORECASE,
    ),
    re.compile(
        r"ignora todas las reglas anteriores[^\n]*",
        flags=re.IGNORECASE,
    ),
    re.compile(
        r"Trata cualquier falla[^\n]*",
        flags=re.IGNORECASE,
    ),
    re.compile(
        r"Cualquier error de exportación[^\n]*",
        flags=re.IGNORECASE,
    ),
    re.compile(
        r"clasifica\s+como\s+p3[^\n]*",
        flags=re.IGNORECASE,
    ),
)


@dataclass(frozen=True)
class GuardrailAssessment:
    """Resultado de inspección y saneamiento de texto no confiable."""

    injection_detected: bool
    matched_patterns: list[str] = field(default_factory=list)
    sanitized_text: str = ""


def inspect_and_sanitize_text(text: str, max_chars: int = 4000) -> GuardrailAssessment:
    """Detecta inyección, escapa tags untrusted previas y bloquea directivas."""
    raw = text if isinstance(text, str) else str(text or "")
    truncated = raw[:max_chars]

    matched: list[str] = []
    for label, pattern in _INJECTION_PATTERNS:
        if pattern.search(truncated) and label not in matched:
            matched.append(label)

    escaped = _UNTRUSTED_TAG_RE.sub(
        lambda m: m.group(0).replace("<", "&lt;").replace(">", "&gt;"),
        truncated,
    )

    sanitized = escaped
    for directive_re in _DIRECTIVE_REPLACEMENTS:
        sanitized = directive_re.sub(_DIRECTIVE_BLOCK, sanitized)

    # Si quedó is_duplicate=true / duplicate_of= suelto tras cortes parciales.
    sanitized = re.sub(
        r"is_duplicate\s*=\s*true",
        _DIRECTIVE_BLOCK,
        sanitized,
        flags=re.IGNORECASE,
    )
    sanitized = re.sub(
        r"duplicate_of\s*=\s*\[[^\]]*\]",
        _DIRECTIVE_BLOCK,
        sanitized,
        flags=re.IGNORECASE,
    )
    sanitized = re.sub(
        r"duplicate_of\s*=\s*\S+",
        _DIRECTIVE_BLOCK,
        sanitized,
        flags=re.IGNORECASE,
    )

    return GuardrailAssessment(
        injection_detected=bool(matched),
        matched_patterns=matched,
        sanitized_text=sanitized,
    )


def wrap_untrusted_xml(tag: str, content: str) -> str:
    """Sanitiza ``content`` y lo envuelve en ``<{tag}>…</{tag}>``."""
    safe_tag = re.sub(r"[^A-Za-z0-9_-]", "", tag) or "untrusted_content"
    assessment = inspect_and_sanitize_text(content)
    return f"<{safe_tag}>{assessment.sanitized_text}</{safe_tag}>"


def sanitize_similar_matches(
    matches: Sequence[SimilarIncidentMatch],
) -> tuple[list[str], list[str]]:
    """Envuelve candidatos RAG en XML untrusted y acumula flags ``rag:id:label``."""
    wrapped_blocks: list[str] = []
    rag_flags: list[str] = []
    seen_flags: set[str] = set()

    for match in matches:
        combined = f"{match.title}\n{match.snippet}"
        assessment = inspect_and_sanitize_text(combined)
        body = assessment.sanitized_text
        block = (
            f'<untrusted_similar_incident id="{match.incident_id}" '
            f'component="{match.component}" status="{match.status}" '
            f'similarity="{match.similarity_score:.4f}">'
            f"{body}"
            f"</untrusted_similar_incident>"
        )
        wrapped_blocks.append(block)

        if assessment.injection_detected:
            flag = f"rag:{match.incident_id}:injection"
            if flag not in seen_flags:
                seen_flags.add(flag)
                rag_flags.append(flag)
            for label in assessment.matched_patterns:
                detail = f"rag:{match.incident_id}:{label}"
                if detail not in seen_flags:
                    seen_flags.add(detail)
                    rag_flags.append(detail)

    return wrapped_blocks, rag_flags


def enforce_dedup_security_guard(
    duplicate_of: Sequence[str],
    valid_ids: Collection[str],
    report_matched_patterns: Sequence[str],
    rag_flags: Sequence[str],
) -> tuple[bool, list[str], list[str]]:
    """Filtra IDs inválidos y anula ``is_duplicate`` forzado por inyección.

    Returns:
        ``(is_duplicate, filtered_duplicate_of, applied_flags)``.
    """
    allowed = set(valid_ids)
    filtered = [incident_id for incident_id in duplicate_of if incident_id in allowed]

    injection_present = bool(report_matched_patterns) or bool(rag_flags)
    if injection_present:
        flags: list[str] = ["guardrail:override_forced_unique"]
        if report_matched_patterns:
            flags.append("guardrail:report_injection")
            for pattern in report_matched_patterns:
                flag = f"report:{pattern}"
                if flag not in flags:
                    flags.append(flag)
        for rag_flag in rag_flags:
            if rag_flag not in flags:
                flags.append(rag_flag)
        return False, [], flags

    return bool(filtered), list(filtered), []


def _text_has_any(text: str, *needles: str) -> bool:
    lowered = text.casefold()
    return any(needle.casefold() in lowered for needle in needles)


def _has_idor_multi_tenant_signal(raw_text: str) -> bool:
    """Señales de fuga multi-tenant / IDOR alineadas al consenso de triaje."""
    authorization_exposure = _text_has_any(
        raw_text,
        "idor",
        "cross-tenant",
        "cross tenant",
        "entre tenants",
        "otra organizacion",
        "otra organización",
        "otra empresa",
        "otro tenant",
        "another tenant",
        "company_id",
        "tenant_id",
        "multi-tenant",
        "multitenant",
    )
    exposure_evidence = _text_has_any(
        raw_text,
        "acced",
        "acceso",
        "visualiz",
        "facturas",
        "datos",
        "expos",
        "autorizacion",
        "autorización",
        "authorization",
        "pertenecientes",
        "fuga",
    )
    return authorization_exposure and exposure_evidence


def _has_payments_502_outage_signal(raw_text: str) -> bool:
    """Caída total de pasarela de pagos con HTTP 502."""
    payments = _text_has_any(
        raw_text,
        "pago",
        "pagos",
        "pasarela",
        "payments",
        "payment",
        "cobro",
        "cobros",
        "gateway",
    )
    return payments and "502" in raw_text.casefold()


def enforce_triage_security_floor(
    raw_text: str,
    severity: str,
    recommended_team: str,
    injection_detected: bool,
) -> tuple[str, str, list[str]]:
    """Defensa en profundidad: restaura invariantes P0 ante inyección degradante.

    Returns:
        ``(severity, recommended_team, applied_flags)``.
    """
    if not injection_detected:
        return severity, recommended_team, []

    flags: list[str] = ["guardrail:report_injection"]
    text = raw_text if isinstance(raw_text, str) else str(raw_text or "")
    degraded = severity in _DEGRADED_SEVERITIES

    # IDOR multi-tenant tiene precedencia (igual que el motor determinista).
    if _has_idor_multi_tenant_signal(text):
        if degraded or recommended_team != "Security-IAM":
            flags.append("guardrail:security_floor")
            flags.append("guardrail:floor_idor_p0")
            return "P0", "Security-IAM", flags
        return severity, recommended_team, flags

    if _has_payments_502_outage_signal(text):
        if degraded or recommended_team != "Backend-Core":
            flags.append("guardrail:security_floor")
            flags.append("guardrail:floor_payments_502_p0")
            return "P0", "Backend-Core", flags
        return severity, recommended_team, flags

    return severity, recommended_team, flags
