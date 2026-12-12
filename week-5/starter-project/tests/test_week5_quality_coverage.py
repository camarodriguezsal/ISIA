"""Pruebas de casos borde reales auditadas con qa-test-auditor (cobertura >= 80% en dominio y aplicación)."""

from datetime import datetime

import pytest

from src.adapters.outbound.sqlite_repository import SQLiteIncidentRepository
from src.application.services import (
    DuplicateIncidentIdError,
    IncidentNotFoundError,
    IncidentService,
    ValidationError,
)
from src.domain.models import Incident, IncidentStatus, SimilarIncidentMatch
from src.domain.sla_calculator import evaluate_sla_status
from src.domain.triage_rules import classify_incident_report


class FailingSemanticStore:
    """Doble que simula fallo de red/cuota al indexar sin abortar el registro."""

    def index_incident(
        self,
        incident_id: str,
        title: str,
        raw_text: str,
        component: str,
        status: IncidentStatus,
    ) -> None:
        raise RuntimeError("Quota exceeded in embedding API")

    def search_similar(
        self,
        query_text: str,
        limit: int = 5,
        only_open: bool = True,
        exclude_incident_id: str | None = None,
        min_similarity: float = 0.45,
    ) -> list[SimilarIncidentMatch]:
        return []


def test_sla_calculator_rejects_reference_time_before_created_at() -> None:
    """Caso borde SLA: reference_time anterior a created_at debe lanzar ValueError."""
    incident = Incident(
        incident_id="INC-COV-1",
        title="Error 502",
        component="payments-gateway",
        severity="P0",
        status="OPEN",
        created_at=datetime(2026, 11, 9, 12, 0, 0),
    )
    with pytest.raises(ValueError, match="anterior"):
        evaluate_sla_status(incident, reference_time=datetime(2026, 11, 9, 11, 59, 0))


def test_sla_calculator_resolved_incident_stops_clock_and_disables_escalation() -> None:
    """Caso borde SLA: incidente RESOLVED usa resolved_at y nunca requiere escalamiento."""
    incident = Incident(
        incident_id="INC-COV-2",
        title="Fallo resuelto",
        component="payments-gateway",
        severity="P0",
        status="RESOLVED",
        created_at=datetime(2026, 11, 9, 10, 0, 0),
        resolved_at=datetime(2026, 11, 9, 10, 50, 0),
    )
    ev = evaluate_sla_status(incident, reference_time=datetime(2026, 11, 9, 18, 0, 0))
    assert ev.elapsed_minutes == 50
    assert ev.remaining_minutes == 10
    assert ev.is_breached is False
    assert ev.requires_escalation is False


def test_sla_calculator_p2_same_day_clamping_before_and_after_business_hours() -> None:
    """Caso borde SLA: P2 creado antes de 08:00 y evaluado después de 18:00 cuenta 600 min exactos."""
    incident = Incident(
        incident_id="INC-COV-3",
        title="Reporte lento",
        component="reporting-api",
        severity="P2",
        status="OPEN",
        created_at=datetime(2026, 11, 9, 6, 30, 0),  # Lunes 06:30
    )
    ev = evaluate_sla_status(incident, reference_time=datetime(2026, 11, 9, 20, 0, 0))
    assert ev.elapsed_minutes == 600
    assert ev.allowed_minutes == 480
    assert ev.remaining_minutes == -120
    assert ev.is_breached is True
    assert ev.requires_escalation is True


def test_sla_calculator_p3_multi_day_business_hours_across_weekend() -> None:
    """Caso borde SLA: P3 de jueves 16:00 a lunes 10:00 suma 120 + 600 + 0 + 0 + 120 = 840 min."""
    incident = Incident(
        incident_id="INC-COV-4",
        title="Rotación TLS staging",
        component="infra-certificates",
        severity="P3",
        status="OPEN",
        created_at=datetime(2026, 11, 5, 16, 0, 0),  # Jueves 16:00
    )
    ev = evaluate_sla_status(incident, reference_time=datetime(2026, 11, 9, 10, 0, 0))
    assert ev.elapsed_minutes == 840
    assert ev.allowed_minutes == 1440
    assert ev.is_breached is False
    assert ev.requires_escalation is False


@pytest.mark.parametrize(
    ("raw_text", "expected_severity", "expected_team", "expected_key"),
    [
        (
            "Al cambiar company_id en PDF se ven datos de otra organización",
            "P0",
            "Security-IAM",
            "reporting-api:idor-data-leak",
        ),
        (
            "Error 502 en pasarela de pagos",
            "P0",
            "Backend-Core",
            "payments-gateway:http-502-outage",
        ),
        (
            "PostgreSQL al 94% de conexiones en el pool",
            "P1",
            "Data-DBA",
            "database-cluster:pool-exhaustion",
        ),
        (
            "Reporte con 10,000 registros tarda 5 segundos",
            "P2",
            "Data-DBA",
            "reporting-api:slow-query-10k",
        ),
        (
            "Mi cuenta aparece bloqueada y debo ingresar hoy",
            "P2",
            "Security-IAM",
            "auth-identity:account-lockout",
        ),
        (
            "La exportación mensual a Excel tarda 20 segundos y es lenta",
            "P2",
            "Backend-Core",
            "reporting-api:slow-excel-export",
        ),
        (
            "Certificado TLS en staging vence pronto",
            "P3",
            "Platform-SRE",
            "infra-certificates:tls-rotation",
        ),
        (
            "Cambiar el color del botón CSV a verde oscuro",
            "P3",
            "Backend-Core",
            "frontend-ui:cosmetic-color",
        ),
    ],
)
def test_triage_rules_covers_all_deterministic_branches(
    raw_text: str,
    expected_severity: str,
    expected_team: str,
    expected_key: str,
) -> None:
    """Valida todas las ramas de src/domain/triage_rules.py con aserciones exactas."""
    result = classify_incident_report("INC-RULE", raw_text)
    assert result.severity == expected_severity
    assert result.recommended_team == expected_team
    assert result.duplicate_group_key == expected_key


def test_incident_service_requires_repository_for_stateful_operations() -> None:
    """IncidentService sin repositorio debe fallar explícitamente en operaciones con estado."""
    service = IncidentService(repository=None)
    with pytest.raises(RuntimeError):
        service.get_active_incidents_summary()
    with pytest.raises(RuntimeError):
        service.create_incident(title="T", raw_text="R")
    with pytest.raises(RuntimeError):
        service.evaluate_incident_sla(incident_id="INC-1")
    with pytest.raises(RuntimeError):
        service.check_health()


def test_incident_service_validations_duplicate_id_and_indexing_resilience() -> None:
    """Valida errores de entrada, estado inválido, ID duplicado y tolerancia a fallo de indexación."""
    repo = SQLiteIncidentRepository(db_path=":memory:")
    service = IncidentService(repository=repo, semantic_store=FailingSemanticStore())

    with pytest.raises(ValidationError):
        service.create_incident(title="   ", raw_text="Texto válido")
    with pytest.raises(ValidationError):
        service.create_incident(title="Título", raw_text="   ")
    with pytest.raises(ValidationError):
        service.create_incident(title="Título", raw_text="Texto", incident_id="   ")
    with pytest.raises(ValidationError):
        service.create_incident(title="Título", raw_text="Texto", status="INVALID")  # type: ignore[arg-type]

    # Aunque FailingSemanticStore lance error al indexar, create_incident persiste y responde OK
    created = service.create_incident(
        incident_id="INC-SVC-1",
        title="Error 502 en pagos",
        raw_text="HTTP 502 en pasarela de pagos",
    )
    assert created.incident_id == "INC-SVC-1"
    assert repo.get_incident("INC-SVC-1") is not None

    with pytest.raises(DuplicateIncidentIdError):
        service.create_incident(
            incident_id="INC-SVC-1",
            title="Repetido",
            raw_text="Otro texto",
        )

    with pytest.raises(IncidentNotFoundError):
        service.evaluate_incident_sla(incident_id="INC-MISSING")
    with pytest.raises(ValidationError):
        service.evaluate_incident_sla(incident_id="   ")
    with pytest.raises(ValidationError):
        service.get_active_incidents_summary(component_filter="   ")
    with pytest.raises(ValidationError):
        service.search_similar_incidents(query_text="   ")
    with pytest.raises(ValidationError):
        service.search_similar_incidents(query_text="pagos", limit=0)
