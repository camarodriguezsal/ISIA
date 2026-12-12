"""Pruebas automatizadas 100% offline para MCP y LangGraphDuplicateDetector (Semana 3)."""

from collections import Counter
import math
import re

import pytest

from src.adapters.inbound import mcp_server
from src.adapters.outbound.langgraph_duplicate_detector import (
    DuplicateVerificationOutput,
    HeuristicDuplicateDetector,
    LangGraphDuplicateDetector,
)
from src.adapters.outbound.sqlite_repository import SQLiteIncidentRepository
from src.application.ports import DuplicateDetectorPort, IncidentSemanticSearchPort
from src.application.services import IncidentService
from src.domain.models import IncidentStatus, SimilarIncidentMatch


SYNONYM_GROUPS: dict[str, str] = {
    "pago": "payment_checkout",
    "pagos": "payment_checkout",
    "pasarela": "payment_checkout",
    "gateway": "payment_checkout",
    "tarjeta": "payment_checkout",
    "cobros": "payment_checkout",
    "cobro": "payment_checkout",
    "compra": "payment_checkout",
    "compras": "payment_checkout",
    "checkout": "payment_checkout",
    "carrito": "payment_checkout",
    "error": "outage",
    "502": "outage",
    "bad": "outage",
    "fallo": "outage",
    "fallando": "outage",
    "caida": "outage",
    "caido": "outage",
    "redis": "redis",
    "timeout": "timeout",
    "pool": "pool",
    "conexiones": "connection",
    "memoria": "memory",
    "tokens": "jwt",
    "jwt": "jwt",
    "sesion": "session",
    "sesiones": "session",
}

STOPWORDS: set[str] = {
    "el", "la", "los", "las", "de", "del", "en", "con", "al", "que",
    "no", "se", "por", "para", "un", "una", "y", "es", "esta", "está",
    "son", "sin", "desde", "hace", "devuelve", "reportan", "pueden",
    "completar", "finalizar", "clientes", "tienda", "web", "urgente",
    "http", "durante", "minutos", "quedo", "quedó", "rechazando",
}


def _vectorize(text: str) -> Counter[str]:
    tokens = re.findall(r"[a-z0-9áéíóúñ]+", text.lower())
    normalized = [
        SYNONYM_GROUPS.get(tok, tok)
        for tok in tokens
        if tok not in STOPWORDS
    ]
    return Counter(normalized)


def _cosine_similarity(vec_a: Counter[str], vec_b: Counter[str]) -> float:
    common = set(vec_a) & set(vec_b)
    dot = sum(vec_a[k] * vec_b[k] for k in common)
    norm_a = math.sqrt(sum(v * v for v in vec_a.values()))
    norm_b = math.sqrt(sum(v * v for v in vec_b.values()))
    if norm_a == 0.0 or norm_b == 0.0:
        return 0.0
    return dot / (norm_a * norm_b)


class InMemorySemanticStore:
    """Doble en memoria de IncidentSemanticSearchPort usando similitud coseno en Python."""

    def __init__(self) -> None:
        self._records: dict[str, dict[str, object]] = {}

    def index_incident(
        self,
        incident_id: str,
        title: str,
        raw_text: str,
        component: str,
        status: IncidentStatus,
    ) -> None:
        self._records[incident_id] = {
            "incident_id": incident_id,
            "title": title,
            "raw_text": raw_text,
            "component": component,
            "status": status,
            "vector": _vectorize(f"{title}\n{raw_text}"),
        }

    def search_similar(
        self,
        query_text: str,
        limit: int = 5,
        only_open: bool = True,
        exclude_incident_id: str | None = None,
        min_similarity: float = 0.45,
    ) -> list[SimilarIncidentMatch]:
        query_vec = _vectorize(query_text)
        open_statuses = {"OPEN", "IN_PROGRESS", "ESCALATION_REQUIRED"}
        scored: list[SimilarIncidentMatch] = []

        for rec in self._records.values():
            inc_id = str(rec["incident_id"])
            status = str(rec["status"])
            if exclude_incident_id is not None and inc_id == exclude_incident_id:
                continue
            if only_open and status not in open_statuses:
                continue

            score = _cosine_similarity(query_vec, rec["vector"])  # type: ignore[arg-type]
            if score >= min_similarity:
                scored.append(
                    SimilarIncidentMatch(
                        incident_id=inc_id,
                        title=str(rec["title"]),
                        component=str(rec["component"]),
                        status=rec["status"],  # type: ignore[arg-type]
                        similarity_score=round(score, 4),
                        snippet=str(rec["raw_text"])[:200],
                    )
                )

        scored.sort(key=lambda item: item.similarity_score, reverse=True)
        return scored[:limit]


class DeterministicFakeVerifierLLM:
    """LLM falso determinista para probar LangGraphDuplicateDetector 100% offline."""

    def __init__(
        self,
        response: DuplicateVerificationOutput | None = None,
        should_fail: bool = False,
    ) -> None:
        self._response = response
        self._should_fail = should_fail
        self.calls: int = 0

    def invoke(self, prompt: str) -> DuplicateVerificationOutput:
        self.calls += 1
        if self._should_fail:
            raise RuntimeError("Simulated Gemini API timeout")
        assert self._response is not None
        return self._response


@pytest.fixture()
def in_memory_mcp_service():
    """Configura mcp_server con un IncidentService respaldado por SQLite en memoria."""
    repo = SQLiteIncidentRepository(db_path=":memory:")
    service = IncidentService(repository=repo)
    mcp_server.configure_service(service)
    yield service
    mcp_server.configure_service(None)


def test_ports_runtime_protocol_compliance():
    store = InMemorySemanticStore()
    repo = SQLiteIncidentRepository(db_path=":memory:")
    heuristic = HeuristicDuplicateDetector(repo)
    agent = LangGraphDuplicateDetector(
        semantic_store=store,
        fallback_detector=heuristic,
        llm=DeterministicFakeVerifierLLM(
            DuplicateVerificationOutput(
                is_duplicate=False, duplicate_of=[], rationale="No match"
            )
        ),
    )
    assert isinstance(store, IncidentSemanticSearchPort)
    assert isinstance(heuristic, DuplicateDetectorPort)
    assert isinstance(agent, DuplicateDetectorPort)


def test_mcp_check_health_triage_and_lifecycle(in_memory_mcp_service):
    assert mcp_server.check_health() == {"status": "ok", "database": "connected"}

    triage = mcp_server.triage_incident(
        incident_id="INC-3001",
        raw_text="URGENTE: HTTP 502 Bad Gateway en pasarela de pagos con tarjeta.",
    )
    assert triage["severity"] == "P0"
    assert triage["component"] == "payments-gateway"

    with pytest.raises(ValueError):
        mcp_server.triage_incident(incident_id="   ", raw_text="Error cualquiera")

    created = mcp_server.create_incident(
        incident_id="INC-3101",
        title="Error 502 en pasarela de pagos",
        raw_text="URGENTE: El gateway de pagos devuelve HTTP 502 Bad Gateway en cobros con tarjeta.",
        created_at="2026-04-01T10:00:00",
    )
    assert created["incident_id"] == "INC-3101"
    assert created["is_duplicate"] is False

    summary = mcp_server.get_active_incidents_summary(
        component="payments-gateway",
        reference_time="2026-04-01T10:20:00",
    )
    assert summary["total_active"] == 1

    sla = mcp_server.evaluate_incident_sla(
        incident_id="INC-3101",
        reference_time="2026-04-01T10:20:00",
    )
    assert sla["elapsed_minutes"] == 20

    with pytest.raises(LookupError):
        mcp_server.evaluate_incident_sla(incident_id="INC-NO-EXISTE")


def test_langgraph_detects_paraphrased_duplicate_inc3101_vs_inc3102():
    repo = SQLiteIncidentRepository(db_path=":memory:")
    store = InMemorySemanticStore()
    fake_llm = DeterministicFakeVerifierLLM(
        DuplicateVerificationOutput(
            is_duplicate=True,
            duplicate_of=["INC-3101"],
            rationale="Ambos reportes describen la caída de cobros con tarjeta en checkout.",
        )
    )
    detector = LangGraphDuplicateDetector(
        semantic_store=store,
        fallback_detector=HeuristicDuplicateDetector(repo),
        llm=fake_llm,
        min_similarity=0.25,
    )
    service = IncidentService(
        repository=repo,
        semantic_store=store,
        duplicate_detector=detector,
    )
    mcp_server.configure_service(service)
    try:
        first = mcp_server.create_incident(
            incident_id="INC-3101",
            title="Error 502 en pasarela de pagos",
            raw_text="URGENTE: El gateway de pagos devuelve HTTP 502 Bad Gateway en cobros con tarjeta.",
        )
        assert first["is_duplicate"] is False
        assert fake_llm.calls == 0

        second = mcp_server.create_incident(
            incident_id="INC-3102",
            title="Fallo al finalizar compra en checkout",
            raw_text="Los clientes reportan que no pueden completar compras con tarjeta en checkout.",
        )
        assert second["is_duplicate"] is True
        assert second["duplicate_of"] == ["INC-3101"]
        assert fake_llm.calls == 1

        similar = mcp_server.search_similar_incidents(
            query="no pasan los pagos con tarjeta en checkout",
            limit=5,
            only_open=True,
        )
        returned_ids = {item["incident_id"] for item in similar}
        assert "INC-3101" in returned_ids or "INC-3102" in returned_ids
    finally:
        mcp_server.configure_service(None)


def test_langgraph_rejects_semantic_false_positive_same_component():
    repo = SQLiteIncidentRepository(db_path=":memory:")
    store = InMemorySemanticStore()
    store.index_incident(
        incident_id="INC-REDIS-1",
        title="Timeout en pool de conexiones de Redis",
        raw_text="Timeout en pool de conexiones de Redis durante el checkout.",
        component="cache-redis",
        status="OPEN",
    )
    fake_llm = DeterministicFakeVerifierLLM(
        DuplicateVerificationOutput(
            is_duplicate=False,
            duplicate_of=[],
            rationale="Causas raíz distintas: timeout de pool vs. saturación de memoria rechazando JWT.",
        )
    )
    detector = LangGraphDuplicateDetector(
        semantic_store=store,
        fallback_detector=HeuristicDuplicateDetector(repo),
        llm=fake_llm,
        min_similarity=0.10,
    )

    result = detector.detect_open_duplicates(
        incident_id="INC-REDIS-2",
        title="Redis sin memoria rechazando tokens JWT",
        raw_text="Redis quedó sin memoria y está rechazando tokens JWT de sesión.",
        duplicate_group_key="cache-redis:oom-jwt",
    )
    assert result.is_duplicate is False
    assert result.duplicate_of == []
    assert result.strategy == "langgraph_semantic_verify"
    assert "INC-REDIS-1" in result.candidate_ids
    assert fake_llm.calls == 1


def test_langgraph_short_circuits_without_calling_llm_when_no_candidates():
    repo = SQLiteIncidentRepository(db_path=":memory:")
    store = InMemorySemanticStore()
    fake_llm = DeterministicFakeVerifierLLM(should_fail=True)
    detector = LangGraphDuplicateDetector(
        semantic_store=store,
        fallback_detector=HeuristicDuplicateDetector(repo),
        llm=fake_llm,
        min_similarity=0.50,
    )

    result = detector.detect_open_duplicates(
        incident_id="INC-NEW-1",
        title="Error aislado en reportes PDF",
        raw_text="El generador de PDF tarda 2 segundos más de lo normal.",
        duplicate_group_key="reporting:pdf-slow",
    )
    assert result.is_duplicate is False
    assert result.duplicate_of == []
    assert result.strategy == "semantic_short_circuit"
    assert fake_llm.calls == 0


def test_langgraph_falls_back_to_heuristic_when_llm_fails():
    repo = SQLiteIncidentRepository(db_path=":memory:")
    store = InMemorySemanticStore()
    service_seed = IncidentService(repository=repo, semantic_store=store)
    seed = service_seed.create_incident(
        incident_id="INC-FB-1",
        title="Error 502 en pasarela de pagos",
        raw_text="URGENTE: HTTP 502 Bad Gateway en pasarela de pagos con tarjeta.",
    )

    failing_llm = DeterministicFakeVerifierLLM(should_fail=True)
    detector = LangGraphDuplicateDetector(
        semantic_store=store,
        fallback_detector=HeuristicDuplicateDetector(repo),
        llm=failing_llm,
        min_similarity=0.10,
    )

    result = detector.detect_open_duplicates(
        incident_id="INC-FB-2",
        title="Error 502 en pasarela de pagos",
        raw_text="Otro reporte de HTTP 502 Bad Gateway en pasarela de pagos.",
        duplicate_group_key=seed.duplicate_group_key,
    )
    assert result.strategy == "heuristic_fallback"
    assert result.is_duplicate is True
    assert result.duplicate_of == ["INC-FB-1"]
    assert failing_llm.calls == 1


def test_mcp_search_similar_validation_and_unconfigured_store(in_memory_mcp_service):
    with pytest.raises(ValueError):
        mcp_server.search_similar_incidents(query="   ", limit=5)

    with pytest.raises(ValueError):
        mcp_server.search_similar_incidents(query="pagos", limit=0)

    with pytest.raises(RuntimeError):
        mcp_server.search_similar_incidents(query="pagos", limit=5)
