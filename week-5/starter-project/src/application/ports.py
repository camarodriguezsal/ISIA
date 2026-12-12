"""Puertos secundarios (Protocol) de la capa de aplicación de IncidentOps."""

from typing import Optional, Protocol, runtime_checkable

from src.domain.models import (
    DuplicateDetectionResult,
    Incident,
    IncidentStatus,
    SimilarIncidentMatch,
    TriageResult,
)


@runtime_checkable
class IncidentRepositoryPort(Protocol):
    """Contrato estructural para repositorios de persistencia de incidentes."""

    def save_incident(self, incident: Incident) -> None:
        """Persiste o actualiza un incidente."""
        ...

    def get_incident(self, incident_id: str) -> Optional[Incident]:
        """Recupera un incidente por su identificador o None si no existe."""
        ...

    def find_open_duplicates(
        self,
        duplicate_group_key: str,
        exclude_incident_id: Optional[str] = None,
    ) -> list[Incident]:
        """Busca incidentes abiertos con la misma clave de duplicado, excluyendo opcionalmente un ID."""
        ...

    def list_active_incidents(
        self, component_filter: Optional[str] = None
    ) -> list[Incident]:
        """Lista incidentes activos (OPEN e IN_PROGRESS), opcionalmente filtrados por componente."""
        ...

    def check_health(self) -> bool:
        """Verifica la disponibilidad del almacenamiento subyacente."""
        ...


@runtime_checkable
class IncidentSemanticSearchPort(Protocol):
    """Contrato estructural para indexación y búsqueda semántica de incidentes."""

    def index_incident(
        self,
        incident_id: str,
        title: str,
        raw_text: str,
        component: str,
        status: IncidentStatus,
    ) -> None:
        """Indexa el contenido textual de un incidente en el almacenamiento vectorial."""
        ...

    def search_similar(
        self,
        query_text: str,
        limit: int = 5,
        only_open: bool = True,
        exclude_incident_id: str | None = None,
        min_similarity: float = 0.45,
    ) -> list[SimilarIncidentMatch]:
        """Busca incidentes semánticamente similares ordenados por similitud coseno."""
        ...


@runtime_checkable
class DuplicateDetectorPort(Protocol):
    """Contrato estructural para detección de incidentes abiertos duplicados."""

    def detect_open_duplicates(
        self,
        incident_id: str,
        title: str,
        raw_text: str,
        duplicate_group_key: str,
    ) -> DuplicateDetectionResult:
        """Determina si el incidente coincide con incidentes abiertos existentes."""
        ...


@runtime_checkable
class TriageClassifierPort(Protocol):
    """Contrato estructural para clasificadores de triaje (reglas deterministas o agente LLM)."""

    def classify(self, incident_id: str, raw_text: str) -> TriageResult:
        """Clasifica severidad, componente, equipo y clave de correlación de un reporte."""
        ...
