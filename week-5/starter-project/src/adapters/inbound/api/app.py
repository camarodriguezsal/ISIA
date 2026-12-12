"""Adaptador primario HTTP (FastAPI) y composition root de la API REST."""

from datetime import datetime
import hmac
import logging
import os
import sys
from typing import Optional

from fastapi import Depends, FastAPI, Header, HTTPException, Query, Request
from fastapi.responses import JSONResponse

from src.adapters.inbound.api.schemas import (
    ActiveIncidentsSummaryResponse,
    CreateIncidentRequest,
    HealthResponse,
    IncidentCreatedResponse,
    SLAEvaluationResponse,
    TriageRequest,
    TriageResponse,
)
from src.adapters.outbound.factory import create_incident_service
from src.application.services import (
    DuplicateIncidentIdError,
    IncidentNotFoundError,
    IncidentService,
    ValidationError,
)

logger = logging.getLogger("incidentops.api")


def _verify_optional_api_key(
    x_api_key: Optional[str] = Header(default=None, alias="X-API-Key"),
) -> None:
    """Exige X-API-Key válida en tiempo constante únicamente cuando INCIDENTOPS_API_KEY está configurada."""
    expected_key = os.getenv("INCIDENTOPS_API_KEY", "").strip()
    if not expected_key:
        return

    provided = (x_api_key or "").strip()
    if not provided or not hmac.compare_digest(provided, expected_key):
        raise HTTPException(
            status_code=401,
            detail="Credencial X-API-Key faltante o inválida.",
        )


def create_app(service: Optional[IncidentService] = None) -> FastAPI:
    """Construye la aplicación FastAPI inyectando el servicio de aplicación."""
    incident_service = service or create_incident_service()
    application = FastAPI(title="IncidentOps API", version="0.1.0")

    @application.exception_handler(Exception)
    async def unhandled_exception_handler(
        request: Request, exc: Exception
    ) -> JSONResponse:
        print(
            f"[IncidentOps API] Error interno no controlado en {request.url.path}: {type(exc).__name__}",
            file=sys.stderr,
        )
        logger.error("Unhandled error on %s: %s", request.url.path, type(exc).__name__)
        return JSONResponse(
            status_code=500,
            content={"detail": "Error interno inesperado al procesar la solicitud."},
        )

    @application.get(
        "/health",
        response_model=HealthResponse,
        responses={503: {"model": HealthResponse}},
    )
    def health_endpoint() -> JSONResponse:
        if incident_service.check_health():
            return JSONResponse(
                status_code=200,
                content={"status": "ok", "database": "connected"},
            )
        return JSONResponse(
            status_code=503,
            content={"status": "error", "database": "unavailable"},
        )

    @application.post(
        "/api/v1/incidents/triage",
        response_model=TriageResponse,
        dependencies=[Depends(_verify_optional_api_key)],
    )
    def triage_incident_endpoint(payload: TriageRequest) -> TriageResponse:
        try:
            result = incident_service.triage_incident(
                incident_id=payload.incident_id,
                raw_text=payload.raw_text,
            )
        except ValidationError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc

        return TriageResponse.from_domain(result)

    @application.get(
        "/api/v1/incidents/summary",
        response_model=ActiveIncidentsSummaryResponse,
        dependencies=[Depends(_verify_optional_api_key)],
    )
    def active_incidents_summary_endpoint(
        component: Optional[str] = Query(default=None, max_length=64),
        reference_time: Optional[datetime] = Query(default=None),
    ) -> ActiveIncidentsSummaryResponse:
        try:
            summary = incident_service.get_active_incidents_summary(
                component_filter=component,
                reference_time=reference_time,
            )
        except ValidationError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc

        return ActiveIncidentsSummaryResponse.from_summary(summary)

    @application.post(
        "/api/v1/incidents",
        status_code=201,
        response_model=IncidentCreatedResponse,
        dependencies=[Depends(_verify_optional_api_key)],
    )
    def create_incident_endpoint(
        payload: CreateIncidentRequest,
    ) -> IncidentCreatedResponse:
        try:
            result = incident_service.create_incident(
                title=payload.title,
                raw_text=payload.raw_text,
                incident_id=payload.incident_id,
                created_at=payload.created_at,
                status=payload.status,
            )
        except ValidationError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        except DuplicateIncidentIdError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc

        return IncidentCreatedResponse.from_result(result)

    @application.get(
        "/api/v1/incidents/{incident_id}/sla",
        response_model=SLAEvaluationResponse,
        dependencies=[Depends(_verify_optional_api_key)],
    )
    def evaluate_incident_sla_endpoint(
        incident_id: str,
        reference_time: Optional[datetime] = Query(default=None),
    ) -> SLAEvaluationResponse:
        try:
            evaluation = incident_service.evaluate_incident_sla(
                incident_id=incident_id,
                reference_time=reference_time,
            )
        except IncidentNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except ValidationError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc

        return SLAEvaluationResponse.from_domain(evaluation)

    return application


app = create_app()
