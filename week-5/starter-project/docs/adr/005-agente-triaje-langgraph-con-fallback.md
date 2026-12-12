# ADR-005: Agente de Triaje en LangGraph detrás de `TriageClassifierPort` con Respaldo Determinista

**Estado**: Aceptado
**Fecha**: 2026-12-01
**Autor(es)**: Equipo IncidentOps (ISIA — Semana 3)
**Reemplaza a**: Parcialmente la restricción de "motor de triaje exclusivamente determinista por reglas" de `docs/constitution.md` / `ADR-003` (el motor determinista pasa a ser *baseline* y mecanismo obligatorio de *fallback* detrás de un puerto hexagonal).

## 1. Contexto y Problema

El motor de triaje heredado en `src/domain/triage_rules.py` (`classify_incident_report`) opera mediante reglas léxicas literales (`if`/`elif` sobre palabras clave). En escenarios reales de operación de **IncidentOps** este enfoque presenta tres limitaciones estructurales:

1. **Reportes parafraseados (falsos negativos de severidad/componente)**: incidentes críticos sin palabras literales como `"502"` o `"urgente"` (por ejemplo, `"Los clientes reportan que no pueden completar compras con tarjeta en la tienda web"`, caso `INC-3102`) degradan su clasificación o generan claves de agrupación inconsistentes.
2. **Trampas léxicas por palabras aisladas (falsos positivos)**: reportes cotidianos con palabras como `"hoy"` (por ejemplo, bloqueo de una cuenta individual) pueden sobre-clasificarse si no se interpreta el impacto real del mensaje.
3. **Fallas de seguridad sin vocabulario fijo (falsos negativos críticos)**: vulnerabilidades multi-tenant como IDOR (`tenant_id` exponiendo documentos de otras empresas) carecen de palabras clave literales fijas y requieren comprensión semántica.

Al mismo tiempo, operar contra APIs externas de LLM (como el nivel gratuito de Gemini) introduce riesgos de latencia, límites de cuota, errores de red o ausencia de `GEMINI_API_KEY`. El sistema **no puede dejar de responder** ni romper la pureza del núcleo hexagonal (`src/domain/` sin SDKs externos) ni la capacidad de probarse 100% offline.

## 2. Opciones Consideradas

1. **Opción A — Reemplazar `src/domain/triage_rules.py` acoplando `langchain-google-genai` y `langgraph` directamente al dominio**:
   - *Ventajas*: Menor cantidad de archivos y clases; invocación directa del modelo sin capa de abstracción intermedia.
   - *Desventajas*: Rompe la Arquitectura Hexagonal (`ADR-003`) y las reglas de `src/domain/ruff.toml` al introducir SDKs externos y I/O de red en `src/domain/`. Impide pruebas unitarias puras sin mocks invasivos y dificulta reemplazar el proveedor LLM o garantizar degradación determinista limpia.

2. **Opción B — Introducir `TriageClassifierPort` en `src/application/ports.py`, conservar `src/domain/triage_rules.py` como respaldo determinista e implementar `LangGraphTriageAgent` en `src/adapters/outbound/`**:
   - *Ventajas*: Mantiene `src/domain/` 100% puro, determinista y libre de dependencias externas (`classify_incident_report` se preserva intacto y se expone mediante `RuleBasedTriageClassifier`). Permite que `LangGraphTriageAgent` resida en `src/adapters/outbound/`, reutilice `IncidentSemanticSearchPort` para enriquecer el contexto con incidentes históricos similares y ejecute *fallback* determinista automático ante cualquier fallo o ausencia de credenciales. Facilita pruebas BDD 100% offline inyectando dobles de prueba detrás de los puertos.
   - *Desventajas*: Agrega un puerto adicional (`TriageClassifierPort`), un adaptador secundario (`langgraph_triage_agent.py`) y composición explícita en `src/adapters/outbound/factory.py`.

## 3. Decisión Arquitectónica

Se elige la **Opción B**: desacoplar la clasificación de incidentes detrás del puerto `TriageClassifierPort` en `src/application/ports.py`, mantener `src/domain/triage_rules.py` intacto como *baseline* determinista y alojar la implementación agéntica (`LangGraphTriageAgent`) junto con el adaptador determinista (`RuleBasedTriageClassifier`) en `src/adapters/outbound/langgraph_triage_agent.py`.

- `IncidentService` recibe opcionalmente `triage_classifier: Optional[TriageClassifierPort] = None` (delegando a `classify_incident_report` si es `None` para preservar compatibilidad total con Semanas 1 y 2).
- `src/adapters/outbound/factory.py` actúa como único *composition root*, inyectando `LangGraphTriageAgent` cuando existe `GEMINI_API_KEY` y `RuleBasedTriageClassifier` en caso contrario.
- Los tres adaptadores primarios (**HTTP REST**, **CLI** y **MCP**) consumen `IncidentService` de forma uniforme y exponen los metadatos de trazabilidad (`strategy` y `similar_incident_ids`).

```mermaid
flowchart LR
    subgraph Inbound["src/adapters/inbound/"]
        API["FastAPI REST"]
        CLI["Typer CLI"]
        MCP["MCPServer (stdio)"]
    end

    subgraph Application["src/application/"]
        SVC["IncidentService"]
        TP["TriageClassifierPort"]
        SP["IncidentSemanticSearchPort"]
    end

    subgraph Domain["src/domain/ (100% stdlib)"]
        MOD["TriageResult / Models"]
        RULES["triage_rules.py (Determinista)"]
    end

    subgraph Outbound["src/adapters/outbound/"]
        FACT["factory.py (Composition Root)"]
        AGENT["LangGraphTriageAgent"]
        FALLBACK["RuleBasedTriageClassifier"]
        PGV["PgVectorIncidentSemanticStore"]
    end

    API --> SVC
    CLI --> SVC
    MCP --> SVC
    SVC --> TP
    SVC --> SP
    SVC --> MOD
    FACT --> SVC
    FACT --> AGENT
    FACT --> FALLBACK
    FACT --> PGV
    AGENT -. implementa .-> TP
    AGENT --> SP
    AGENT --> FALLBACK
    FALLBACK -. implementa .-> TP
    FALLBACK --> RULES
    PGV -. implementa .-> SP
```

## 4. Consecuencias y Trade-offs

**Positivas**:
- Preserva la integridad de `src/domain/` y `src/application/` verificable estáticamente con `uv run ruff check src/` (cero imports de `langgraph`, `langchain_*`, `pgvector` o `mcp`).
- Garantiza alta disponibilidad del triaje en todos los canales (REST, CLI, MCP) incluso sin conexión, sin cuota o sin `GEMINI_API_KEY`.
- Reutiliza `IncidentSemanticSearchPort` para enriquecer la clasificación con historial real de incidentes sin introducir playbooks externos.
- Permite pruebas BDD rápidas, deterministas y 100% offline mediante dobles de prueba.

**Negativas / Trade-offs**:
- Incrementa la superficie de contratos entre capas (`TriageResult` incorpora `strategy` y `similar_incident_ids` con valores por defecto).
- Las clasificaciones generadas por LLM pueden variar ligeramente ante prompts ambiguos, lo que requiere salida estructurada estricta y validación contra literales de dominio (`SeverityLevel`, `TeamName`) con *fallback* inmediato si el modelo produce un valor inválido.
