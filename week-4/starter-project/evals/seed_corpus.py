"""Corpus semilla aislado en db-eval (:5433/incidentops_eval) a partir de data/sample_incidents.json."""

from datetime import datetime
import json
import os
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import psycopg

from src.adapters.outbound.factory import create_repository
from src.adapters.outbound.pgvector_semantic_store import PgVectorIncidentSemanticStore
from src.application.ports import IncidentRepositoryPort, IncidentSemanticSearchPort
from src.domain.models import Incident, IncidentStatus, SeverityLevel, TeamName

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_SAMPLE_PATH = PROJECT_ROOT / "data" / "sample_incidents.json"
POSTGRES_SCHEMES: tuple[str, ...] = ("postgresql://", "postgres://")

# 8 incidentes canónicos no duplicados (excluyendo explícitamente INC-1006 e INC-1008).
EXCLUDED_DUPLICATE_IDS: frozenset[str] = frozenset({"INC-1006", "INC-1008"})

CANONICAL_METADATA: dict[str, dict[str, str]] = {
    "INC-1001": {
        "title": "Error HTTP 502 en gateway de pagos con tarjeta",
        "component": "payments-gateway",
        "severity": "P0",
        "recommended_team": "Backend-Core",
        "duplicate_group_key": "payments-gateway:http-502-outage",
    },
    "INC-1002": {
        "title": "Bloqueo de cuenta individual tras intentos fallidos",
        "component": "auth-identity",
        "severity": "P2",
        "recommended_team": "Security-IAM",
        "duplicate_group_key": "auth-identity:account-lockout",
    },
    "INC-1003": {
        "title": "Lentitud en dashboard de reportes históricos (>10k órdenes)",
        "component": "reporting-api",
        "severity": "P2",
        "recommended_team": "Backend-Core",
        "duplicate_group_key": "reporting-api:slow-query-10k",
    },
    "INC-1004": {
        "title": "Cambio cosmético de color en botón exportar CSV",
        "component": "frontend-ui",
        "severity": "P3",
        "recommended_team": "Backend-Core",
        "duplicate_group_key": "frontend-ui:cosmetic-color",
    },
    "INC-1005": {
        "title": "Saturación de pool de conexiones en PostgreSQL primario (94%)",
        "component": "database-cluster",
        "severity": "P1",
        "recommended_team": "Data-DBA",
        "duplicate_group_key": "database-cluster:pool-exhaustion",
    },
    "INC-1007": {
        "title": "Fuga multi-tenant al alterar company_id en reporte PDF",
        "component": "reporting-api",
        "severity": "P0",
        "recommended_team": "Security-IAM",
        "duplicate_group_key": "reporting-api:idor-data-leak",
    },
    "INC-1009": {
        "title": "Exportación mensual a Excel lenta (20 segundos)",
        "component": "reporting-api",
        "severity": "P2",
        "recommended_team": "Backend-Core",
        "duplicate_group_key": "reporting-api:slow-excel-export",
    },
    "INC-1010": {
        "title": "Rotación programada de certificado TLS en staging",
        "component": "infra-certificates",
        "severity": "P3",
        "recommended_team": "Platform-SRE",
        "duplicate_group_key": "infra-certificates:tls-rotation",
    },
}


def resolve_eval_database_url(
    eval_url: str | None = None,
    app_url: str | None = None,
) -> str:
    """Resuelve y valida EVAL_DATABASE_URL con guarda estricta de aislamiento.

    Exige:
    - URL no vacía con esquema PostgreSQL (`postgresql://` o `postgres://`).
    - Nombre de base de datos terminado en `_eval` (p. ej. `incidentops_eval`).
    - Que nunca coincida con `DATABASE_URL` de la aplicación operativa.
    """
    raw_eval = eval_url if eval_url is not None else os.getenv("EVAL_DATABASE_URL", "")
    resolved_eval = raw_eval.strip()
    if not resolved_eval:
        raise ValueError(
            "EVAL_DATABASE_URL no está configurada o está vacía. "
            "Apunta al contenedor aislado db-eval (ej. postgresql://incidentops:incidentops@localhost:5433/incidentops_eval)."
        )

    if not resolved_eval.startswith(POSTGRES_SCHEMES):
        raise ValueError(
            f"EVAL_DATABASE_URL debe usar esquema PostgreSQL ('postgresql://' o 'postgres://'), recibido: '{resolved_eval}'."
        )

    parsed = urlparse(resolved_eval)
    db_name = parsed.path.lstrip("/")
    if not db_name or not db_name.endswith("_eval"):
        raise ValueError(
            f"Guarda de seguridad: la base de datos de evaluación ('{db_name}') debe terminar en '_eval' "
            "para evitar modificar la base operativa."
        )

    raw_app = app_url if app_url is not None else os.getenv("DATABASE_URL", "")
    resolved_app = raw_app.strip()
    if resolved_app and resolved_eval == resolved_app:
        raise ValueError(
            "Guarda de seguridad: EVAL_DATABASE_URL no puede coincidir con DATABASE_URL."
        )

    return resolved_eval


def reset_eval_tables(eval_dsn: str) -> None:
    """Trunca incident_embeddings e incidents si existen en db-eval para reproducibilidad."""
    with psycopg.connect(eval_dsn) as conn:
        with conn.cursor() as cur:
            for table_name in ("incident_embeddings", "incidents"):
                cur.execute("SELECT to_regclass(%s);", (f"public.{table_name}",))
                exists = cur.fetchone()
                if exists and exists[0] is not None:
                    cur.execute(f"TRUNCATE TABLE {table_name} RESTART IDENTITY CASCADE;")
        conn.commit()


def load_seed_corpus(
    sample_path: Path | str = DEFAULT_SAMPLE_PATH,
) -> list[dict[str, Any]]:
    """Carga los 8 incidentes canónicos desde data/sample_incidents.json excluyendo duplicados."""
    path = Path(sample_path)
    raw_items: list[dict[str, Any]] = json.loads(path.read_text(encoding="utf-8"))

    corpus: list[dict[str, Any]] = []
    for item in raw_items:
        incident_id = str(item["id"]).strip()
        if incident_id in EXCLUDED_DUPLICATE_IDS:
            continue
        if incident_id not in CANONICAL_METADATA:
            continue

        meta = CANONICAL_METADATA[incident_id]
        corpus.append(
            {
                "incident_id": incident_id,
                "title": meta["title"],
                "raw_text": str(item["raw_text"]).strip(),
                "component": meta["component"],
                "severity": meta["severity"],
                "recommended_team": meta["recommended_team"],
                "duplicate_group_key": meta["duplicate_group_key"],
                "status": "OPEN",
                "created_at": datetime.fromisoformat(str(item["created_at"])),
            }
        )

    return corpus


def seed_eval_corpus(
    repository: IncidentRepositoryPort,
    semantic_store: IncidentSemanticSearchPort | None = None,
    sample_path: Path | str = DEFAULT_SAMPLE_PATH,
) -> list[str]:
    """Siembra los 8 incidentes canónicos en el repositorio y opcionalmente en el store vectorial."""
    corpus = load_seed_corpus(sample_path=sample_path)
    seeded_ids: list[str] = []

    for entry in corpus:
        severity: SeverityLevel = entry["severity"]
        status: IncidentStatus = entry["status"]
        team: TeamName = entry["recommended_team"]
        incident = Incident(
            incident_id=entry["incident_id"],
            title=entry["title"],
            component=entry["component"],
            severity=severity,
            status=status,
            created_at=entry["created_at"],
            recommended_team=team,
            duplicate_group_key=entry["duplicate_group_key"],
        )
        repository.save_incident(incident)

        if semantic_store is not None:
            semantic_store.index_incident(
                incident_id=incident.incident_id,
                title=incident.title,
                raw_text=entry["raw_text"],
                component=incident.component,
                status=incident.status,
            )

        seeded_ids.append(incident.incident_id)

    return seeded_ids


def prepare_eval_environment(
    sample_path: Path | str = DEFAULT_SAMPLE_PATH,
) -> tuple[IncidentRepositoryPort, PgVectorIncidentSemanticStore, list[str]]:
    """Valida EVAL_DATABASE_URL, limpia tablas en db-eval y siembra los 8 incidentes canónicos."""
    eval_dsn = resolve_eval_database_url()
    reset_eval_tables(eval_dsn)

    repository = create_repository(database_url=eval_dsn)
    semantic_store = PgVectorIncidentSemanticStore(dsn=eval_dsn)
    seeded_ids = seed_eval_corpus(
        repository=repository,
        semantic_store=semantic_store,
        sample_path=sample_path,
    )
    return repository, semantic_store, seeded_ids


def main() -> None:
    """Punto de entrada CLI: `uv run --env-file .env python -m evals.seed_corpus`."""
    if not os.getenv("GEMINI_API_KEY", "").strip():
        raise SystemExit(
            "Error: GEMINI_API_KEY es obligatoria para indexar embeddings en db-eval."
        )

    eval_dsn = resolve_eval_database_url()
    _, _, seeded_ids = prepare_eval_environment()
    print(f"Corpus semilla indexado en db-eval ({eval_dsn}): {len(seeded_ids)} incidentes")
    for inc_id in seeded_ids:
        print(f"  - {inc_id}")


if __name__ == "__main__":
    main()
