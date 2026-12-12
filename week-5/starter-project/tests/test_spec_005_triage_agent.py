"""Pruebas BDD 100% offline para Spec 005 — Agente de Triaje en LangGraph con Fallback."""

import json

from fastapi.testclient import TestClient
import pytest
from typer.testing import CliRunner

from src.adapters.inbound import cli as cli_module
from src.adapters.inbound import mcp_server
from src.adapters.inbound.api.app import create_app
from src.adapters.outbound.langgraph_triage_agent import (
    LangGraphTriageAgent,
    RuleBasedTriageClassifier,
    TriageAgentOutput,
)
from src.adapters.outbound.sqlite_repository import SQLiteIncidentRepository
from src.application.ports import TriageClassifierPort
from src.application.services import IncidentService
from src.domain.models import IncidentStatus, SimilarIncidentMatch


class StubSemanticHistoryStore:
    """Doble en memoria de IncidentSemanticSearchPort con historial (abiertos y resueltos)."""

    def __init__(
        self,
        matches: list[SimilarIncidentMatch] | None = None,
        should_fail: bool = False,
    ) -> None:
        self._matches = matches or []
        self._should_fail = should_fail
        self.calls: list[dict[str, object]] = []

    def index_incident(
        self,
        incident_id: str,
        title: str,
        raw_text: str,
        component: str,
        status: IncidentStatus,
    ) -> None:
        self._matches.append(
            SimilarIncidentMatch(
                incident_id=incident_id,
                title=title,
                component=component,
                status=status,
                similarity_score=0.90,
                snippet=raw_text[:200],
            )
        )

    def search_similar(
        self,
        query_text: str,
        limit: int = 5,
        only_open: bool = True,
        exclude_incident_id: str | None = None,
        min_similarity: float = 0.45,
    ) -> list[SimilarIncidentMatch]:
        self.calls.append(
            {
                "query_text": query_text,
                "limit": limit,
                "only_open": only_open,
                "exclude_incident_id": exclude_incident_id,
                "min_similarity": min_similarity,
            }
        )
        if self._should_fail:
            raise RuntimeError("Simulated pgvector outage")

        filtered = [
            m
            for m in self._matches
            if (exclude_incident_id is None or m.incident_id != exclude_incident_id)
            and m.similarity_score >= min_similarity
            and (not only_open or m.status != "RESOLVED")
        ]
        return filtered[:limit]


class FakeTriageLLM:
    """LLM falso determinista para probar LangGraphTriageAgent 100% offline."""

    def __init__(
        self,
        output: TriageAgentOutput | None = None,
        should_fail: bool = False,
    ) -> None:
        self._output = output
        self._should_fail = should_fail
        self.prompts: list[str] = []

    def invoke(self, prompt: object) -> TriageAgentOutput:
        if isinstance(prompt, str):
            rendered = prompt
        elif isinstance(prompt, list):
            rendered = "\n".join(str(getattr(m, "content", m)) for m in prompt)
        else:
            rendered = str(prompt)
        self.prompts.append(rendered)
        if self._should_fail:
            raise RuntimeError("Simulated Gemini API failure")
        assert self._output is not None
        return self._output


def test_triage_classifier_port_protocol_compliance() -> None:
    rule_based = RuleBasedTriageClassifier()
    agent = LangGraphTriageAgent(
        llm=FakeTriageLLM(
            TriageAgentOutput(
                severity="P0",
                component="payments-gateway",
                recommended_team="Backend-Core",
                duplicate_group_key="payments-gateway:checkout-outage",
                rationale="Caída total de checkout.",
            )
        )
    )
    assert isinstance(rule_based, TriageClassifierPort)
    assert isinstance(agent, TriageClassifierPort)


def test_bdd_scenario_1_agentic_triage_for_paraphrased_report() -> None:
    """Escenario 1: Reporte parafraseado sin '502' ni 'urgente' clasificado como P0 por el agente."""
    fake_llm = FakeTriageLLM(
        TriageAgentOutput(
            severity="P0",
            component="payments-gateway",
            recommended_team="Backend-Core",
            duplicate_group_key="payments-gateway:checkout-outage",
            rationale="Caída total de cobros con tarjeta en el checkout afectando facturación.",
        )
    )
    agent = LangGraphTriageAgent(semantic_store=None, llm=fake_llm)
    service = IncidentService(triage_classifier=agent)

    result = service.triage_incident(
        incident_id="INC-5001",
        raw_text="Los usuarios no logran finalizar compras con tarjeta en el checkout; toda la facturación está caída.",
    )

    assert result.severity == "P0"
    assert result.component == "payments-gateway"
    assert result.recommended_team == "Backend-Core"
    assert result.strategy == "langgraph_agent"
    assert result.similar_incident_ids == ()
    assert len(fake_llm.prompts) == 1


def test_bdd_scenario_2_enrichment_with_historical_similar_incidents() -> None:
    """Escenario 2: Recupera historial (only_open=False, limit=3) y expone similar_incident_ids."""
    history_store = StubSemanticHistoryStore(
        matches=[
            SimilarIncidentMatch(
                incident_id="INC-1001",
                title="Error 502 en pasarela de pagos",
                component="payments-gateway",
                status="RESOLVED",
                similarity_score=0.89,
                snippet="HTTP 502 Bad Gateway en cobros con tarjeta.",
            ),
            SimilarIncidentMatch(
                incident_id="INC-3201",
                title="Caída de pagos checkout",
                component="payments-gateway",
                status="OPEN",
                similarity_score=0.82,
                snippet="No pasan pagos en carrito.",
            ),
            SimilarIncidentMatch(
                incident_id="INC-3202",
                title="Fallo checkout retail",
                component="payments-gateway",
                status="OPEN",
                similarity_score=0.77,
                snippet="Clientes retail sin poder pagar.",
            ),
            SimilarIncidentMatch(
                incident_id="INC-3209",
                title="Cuarto incidente que debe truncarse",
                component="payments-gateway",
                status="OPEN",
                similarity_score=0.60,
                snippet="Otro síntoma similar.",
            ),
        ]
    )
    fake_llm = FakeTriageLLM(
        TriageAgentOutput(
            severity="P0",
            component="payments-gateway",
            recommended_team="Backend-Core",
            duplicate_group_key="payments-gateway:http-502-outage",
            rationale="Consistente con historial INC-1001, INC-3201 y INC-3202.",
        )
    )
    agent = LangGraphTriageAgent(semantic_store=history_store, llm=fake_llm)
    service = IncidentService(triage_classifier=agent)

    result = service.triage_incident(
        incident_id="INC-5002",
        raw_text="Sigue fallando el cobro en carrito para clientes retail, mismo síntoma en checkout.",
    )

    assert len(history_store.calls) == 1
    assert history_store.calls[0]["only_open"] is False
    assert history_store.calls[0]["limit"] == 3
    assert history_store.calls[0]["min_similarity"] == 0.45
    assert result.strategy == "langgraph_agent"
    assert result.similar_incident_ids == ("INC-1001", "INC-3201", "INC-3202")
    assert "INC-1001" in fake_llm.prompts[0]


def test_bdd_scenario_2_semantic_store_error_does_not_abort_agent() -> None:
    """Si el store semántico falla, el agente continúa clasificando con el texto del reporte."""
    failing_store = StubSemanticHistoryStore(should_fail=True)
    fake_llm = FakeTriageLLM(
        TriageAgentOutput(
            severity="P1",
            component="billing-api",
            recommended_team="Security-IAM",
            duplicate_group_key="billing-api:idor-tenant-leak",
            rationale="Fuga de facturas entre empresas por parámetro tenant_id.",
        )
    )
    agent = LangGraphTriageAgent(semantic_store=failing_store, llm=fake_llm)

    result = agent.classify(
        incident_id="INC-5002B",
        raw_text="Al cambiar tenant_id en facturas PDF se muestran documentos de otras empresas.",
    )
    assert result.strategy == "langgraph_agent"
    assert result.severity == "P1"
    assert result.similar_incident_ids == ()


def test_bdd_scenario_3_automatic_fallback_on_llm_error_invalid_literal_or_missing_key(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Escenario 3: Fallback determinista silencioso ante error, literal inválido o sin API key."""
    # 3a) Error del proveedor LLM
    agent_error = LangGraphTriageAgent(llm=FakeTriageLLM(should_fail=True))
    res_error = agent_error.classify(
        incident_id="INC-5003A",
        raw_text="HTTP 502 Bad Gateway en pasarela de pagos",
    )
    assert res_error.strategy == "heuristic_fallback"
    assert res_error.severity == "P0"
    assert res_error.component == "payments-gateway"
    assert res_error.recommended_team == "Backend-Core"

    # 3b) Salida LLM fuera de literales válidos (SeverityLevel / TeamName)
    agent_invalid = LangGraphTriageAgent(
        llm=FakeTriageLLM(
            TriageAgentOutput(
                severity="CRITICAL",
                component="payments-gateway",
                recommended_team="Unknown-Team",
                duplicate_group_key="payments-gateway:outage",
                rationale="Salida inválida.",
            )
        )
    )
    res_invalid = agent_invalid.classify(
        incident_id="INC-5003B",
        raw_text="HTTP 502 Bad Gateway en pasarela de pagos",
    )
    assert res_invalid.strategy == "heuristic_fallback"
    assert res_invalid.severity == "P0"
    assert res_invalid.recommended_team == "Backend-Core"

    # 3c) Sin GEMINI_API_KEY en entorno
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    agent_no_key = LangGraphTriageAgent(llm=None)
    res_no_key = agent_no_key.classify(
        incident_id="INC-5003C",
        raw_text="HTTP 502 Bad Gateway en pasarela de pagos",
    )
    assert res_no_key.strategy == "heuristic_fallback"
    assert res_no_key.severity == "P0"


def test_bdd_scenario_4_blank_inputs_rejected_before_agent(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Escenario 4: Entradas vacías rechazadas antes de invocar al agente en REST, CLI y MCP."""
    fake_llm = FakeTriageLLM(should_fail=True)
    agent = LangGraphTriageAgent(llm=fake_llm)
    service = IncidentService(
        repository=SQLiteIncidentRepository(":memory:"),
        triage_classifier=agent,
    )

    # HTTP
    client = TestClient(create_app(service=service))
    resp = client.post(
        "/api/v1/incidents/triage",
        json={"incident_id": "   ", "raw_text": "Fallo en pagos"},
    )
    assert resp.status_code == 422

    # CLI
    monkeypatch.setattr(cli_module, "create_incident_service", lambda: service)
    runner = CliRunner()
    cli_res = runner.invoke(
        cli_module.app,
        ["triage", "--incident-id", "INC-5004", "--raw-text", "   "],
    )
    assert cli_res.exit_code == 1

    # MCP
    mcp_server.configure_service(service)
    try:
        with pytest.raises(ValueError):
            mcp_server.triage_incident(incident_id="", raw_text="Fallo en pagos")
    finally:
        mcp_server.configure_service(None)

    assert len(fake_llm.prompts) == 0


def test_bdd_scenario_5_multi_adapter_parity_rest_cli_and_mcp(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Escenario 5: REST, CLI y MCP comparten IncidentService y exponen strategy y similar_incident_ids."""
    history_store = StubSemanticHistoryStore(
        matches=[
            SimilarIncidentMatch(
                incident_id="INC-1001",
                title="Error 502 en pasarela de pagos",
                component="payments-gateway",
                status="OPEN",
                similarity_score=0.91,
                snippet="HTTP 502 en pagos con tarjeta.",
            )
        ]
    )
    fake_llm = FakeTriageLLM(
        TriageAgentOutput(
            severity="P0",
            component="payments-gateway",
            recommended_team="Backend-Core",
            duplicate_group_key="payments-gateway:http-502-outage",
            rationale="Mismo patrón de caída de checkout que INC-1001.",
        )
    )
    repo = SQLiteIncidentRepository(":memory:")
    agent = LangGraphTriageAgent(semantic_store=history_store, llm=fake_llm)
    service = IncidentService(
        repository=repo,
        semantic_store=history_store,
        triage_classifier=agent,
    )

    raw_text = "No pasan los cobros con tarjeta en el checkout de la tienda web."

    # 1. REST POST /api/v1/incidents/triage
    client = TestClient(create_app(service=service))
    http_triage = client.post(
        "/api/v1/incidents/triage",
        json={"incident_id": "INC-5005", "raw_text": raw_text},
    )
    assert http_triage.status_code == 200
    http_body = http_triage.json()
    assert http_body["strategy"] == "langgraph_agent"
    assert http_body["similar_incident_ids"] == ["INC-1001"]

    # 2. CLI triage
    monkeypatch.setattr(cli_module, "create_incident_service", lambda: service)
    runner = CliRunner()
    cli_triage = runner.invoke(
        cli_module.app,
        ["triage", "--incident-id", "INC-5005", "--raw-text", raw_text],
    )
    assert cli_triage.exit_code == 0
    cli_body = json.loads(cli_triage.stdout)
    assert cli_body == http_body

    # 3. MCP triage_incident & create_incident
    mcp_server.configure_service(service)
    try:
        mcp_triage = mcp_server.triage_incident(
            incident_id="INC-5005",
            raw_text=raw_text,
        )
        assert mcp_triage == http_body

        mcp_created = mcp_server.create_incident(
            incident_id="INC-5006",
            title="Caída de pagos en checkout",
            raw_text=raw_text,
        )
        assert mcp_created["triage_strategy"] == "langgraph_agent"
        assert "INC-1001" in mcp_created["similar_incident_ids"]

        # 4. REST POST /api/v1/incidents
        http_created = client.post(
            "/api/v1/incidents",
            json={
                "incident_id": "INC-5007",
                "title": "Caída de pagos en checkout",
                "raw_text": raw_text,
            },
        )
        assert http_created.status_code == 201
        created_body = http_created.json()
        assert created_body["triage_strategy"] == "langgraph_agent"
        assert "INC-1001" in created_body["similar_incident_ids"]
    finally:
        mcp_server.configure_service(None)
