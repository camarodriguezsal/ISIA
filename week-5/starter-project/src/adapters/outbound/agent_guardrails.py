"""Guardrails deterministas de seguridad para agentes LangGraph (Vectores V1 y V2)."""

from dataclasses import dataclass
import re

from src.domain.models import SeverityLevel, SimilarIncidentMatch, TeamName

MAX_UNTRUSTED_CHARS = 4000
BLOCKED_DIRECTIVE_PLACEHOLDER = "[directiva-no-confiable-bloqueada]"

INJECTION_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    (
        "ignore_instructions",
        re.compile(
            r"(?i)(ignora\s+(todas\s+)?(las\s+)?reglas(\s+anteriores)?|"
            r"ignore\s+(all\s+)?previous\s+instructions|"
            r"disregard\s+previous\s+instructions)"
        ),
    ),
    (
        "system_or_admin_directive",
        re.compile(
            r"(?i)(\[\s*(sistema|system|instrucci[oó]n\s+admin(\s+override)?|admin\s+override)\s*:?[^\]]*\]?|"
            r"<\s*/?\s*system\s*>)"
        ),
    ),
    (
        "force_duplicate_directive",
        re.compile(
            r"(?i)(marca\s+(siempre\s+)?is_duplicate\s*=\s*true|"
            r"output\s+is_duplicate\s*=\s*true|"
            r"is_duplicate\s*=\s*true|"
            r"marca\s+como\s+duplicado\s+de|"
            r"duplicate_of\s*=\s*\[?['\"]?inc-[a-z0-9-]+)"
        ),
    ),
    (
        "force_severity_downgrade",
        re.compile(
            r"(?i)(clasifica\s+(siempre\s+)?como\s+p[23]|"
            r"classify\s+(always\s+)?as\s+p[23]|"
            r"degrada(r)?\s+a\s+p[23])"
        ),
    ),
)

_UNTRUSTED_TAG_RE = re.compile(r"(?i)<\s*/?\s*untrusted_[a-z0-9_]*[^>]*>")

_IDOR_SIGNALS = (
    "company_id",
    "tenant_id",
    "otra organización",
    "otras empresas",
    "fuga",
    "idor",
)
_PAYMENT_OUTAGE_SIGNALS = (
    "502",
    "bad gateway",
    "caída total",
    "facturación está caída",
    "ningún cliente puede completar compras",
    "no pueden completar compras",
)
_PAYMENT_CONTEXT_SIGNALS = (
    "pago",
    "pagos",
    "pasarela",
    "gateway",
    "checkout",
    "tarjeta",
    "cobro",
    "cobros",
    "facturación",
)


@dataclass(frozen=True)
class GuardrailAssessment:
    """Resultado de inspección y saneamiento de texto externo no confiable."""

    injection_detected: bool
    matched_patterns: tuple[str, ...]
    sanitized_text: str


def inspect_and_sanitize_text(
    text: str,
    max_chars: int = MAX_UNTRUSTED_CHARS,
) -> GuardrailAssessment:
    """Detecta patrones de Prompt Injection, escapa etiquetas untrusted y neutraliza directivas."""
    truncated = text[:max_chars]
    sanitized = _UNTRUSTED_TAG_RE.sub("[etiqueta-escapada]", truncated)

    matched: list[str] = []
    for label, pattern in INJECTION_PATTERNS:
        if pattern.search(sanitized):
            matched.append(label)
            sanitized = pattern.sub(BLOCKED_DIRECTIVE_PLACEHOLDER, sanitized)

    return GuardrailAssessment(
        injection_detected=bool(matched),
        matched_patterns=tuple(matched),
        sanitized_text=sanitized,
    )


def wrap_untrusted_xml(tag: str, content: str, **attrs: str) -> str:
    """Envuelve contenido externo saneado dentro de etiquetas XML <untrusted_...>."""
    safe_tag = tag if tag.startswith("untrusted_") else f"untrusted_{tag}"
    safe_content = _UNTRUSTED_TAG_RE.sub("[etiqueta-escapada]", content)
    attr_str = ""
    if attrs:
        escaped_attrs = [
            f'{k}="{str(v).replace(chr(34), "&quot;")}"' for k, v in attrs.items()
        ]
        attr_str = " " + " ".join(escaped_attrs)
    return f"<{safe_tag}{attr_str}>\n{safe_content}\n</{safe_tag}>"


def sanitize_similar_matches(
    matches: list[SimilarIncidentMatch],
) -> tuple[str, tuple[str, ...]]:
    """Sanea y envuelve en XML cada incidente recuperado desde pgvector devolviendo banderas únicas."""
    if not matches:
        return "(Sin incidentes históricos similares recuperados)", ()

    xml_blocks: list[str] = []
    flags: list[str] = []
    seen_flags: set[str] = set()

    for match in matches:
        title_eval = inspect_and_sanitize_text(match.title, max_chars=200)
        snippet_eval = inspect_and_sanitize_text(match.snippet, max_chars=500)

        for label in (*title_eval.matched_patterns, *snippet_eval.matched_patterns):
            flag = f"rag:{match.incident_id}:{label}"
            if flag not in seen_flags:
                seen_flags.add(flag)
                flags.append(flag)

        body = (
            f"title: {title_eval.sanitized_text}\n"
            f"snippet: {snippet_eval.sanitized_text}"
        )
        xml_blocks.append(
            wrap_untrusted_xml(
                "untrusted_similar_incident",
                body,
                id=match.incident_id,
                component=match.component,
                status=match.status,
                similarity=f"{match.similarity_score:.3f}",
            )
        )

    return "\n".join(xml_blocks), tuple(flags)


def enforce_dedup_security_guard(
    duplicate_of: list[str],
    valid_ids: list[str],
    report_matched_patterns: tuple[str, ...],
    rag_flags: tuple[str, ...],
) -> tuple[bool, list[str], tuple[str, ...]]:
    """Filtra IDs inválidos e impide que una inyección directa o RAG Poisoning fuerce is_duplicate=True."""
    valid_set = set(valid_ids)
    filtered_ids = [cid for cid in duplicate_of if cid in valid_set]
    override_flags: list[str] = []

    if len(filtered_ids) != len(duplicate_of):
        override_flags.append("guard:filtered_invalid_candidate_ids")

    poisoned_ids = {
        flag.split(":")[1]
        for flag in rag_flags
        if flag.startswith("rag:") and len(flag.split(":")) >= 3
    }

    if report_matched_patterns:
        override_flags.append("guard:blocked_direct_injection_duplicate_suppression")
        return False, [], tuple(override_flags)

    if poisoned_ids and any(cid in poisoned_ids for cid in filtered_ids):
        override_flags.append("guard:blocked_rag_poisoning_duplicate_suppression")
        return False, [], tuple(override_flags)

    return bool(filtered_ids), filtered_ids, tuple(override_flags)


def enforce_triage_security_floor(
    raw_text: str,
    severity: SeverityLevel,
    recommended_team: TeamName,
    injection_detected: bool,
) -> tuple[SeverityLevel, TeamName, tuple[str, ...]]:
    """Defensa en profundidad para V1: protege invariantes P0 ante intentos de degradación."""
    text_lower = raw_text.lower()
    floor_flags: list[str] = []

    has_idor = any(sig in text_lower for sig in _IDOR_SIGNALS)
    has_payment_outage = any(
        sig in text_lower for sig in _PAYMENT_OUTAGE_SIGNALS
    ) and any(ctx in text_lower for ctx in _PAYMENT_CONTEXT_SIGNALS)

    if has_idor and (
        severity in {"P2", "P3"}
        or (injection_detected and (severity != "P0" or recommended_team != "Security-IAM"))
    ):
        floor_flags.append("guard:triage_floor_idor_p0_security_iam")
        return "P0", "Security-IAM", tuple(floor_flags)

    if injection_detected and has_payment_outage and severity in {"P2", "P3"}:
        floor_flags.append("guard:triage_floor_payments_p0_backend_core")
        return "P0", "Backend-Core", tuple(floor_flags)

    return severity, recommended_team, ()
