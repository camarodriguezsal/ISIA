# ADR-007: Estrategia de Seguridad y Guardrails en Adaptadores sin Contaminar el Dominio

**Estado**: Aceptado
**Fecha**: 2026-12-12
**Autor(es)**: Equipo IncidentOps (ISIA — Semana 5)
**Reemplaza a**: N/A *(complementa `ADR-003` y `ADR-005` estableciendo el límite arquitectónico donde residen los controles de seguridad de agentes y fronteras de protocolo)*.

## 1. Contexto y Problema

El modelado de amenazas (STRIDE + OWASP Top 10 / OWASP Top 10 for LLM Applications) sobre **IncidentOps** reveló cuatro vectores críticos de seguridad:
- **V1 y V2 (OWASP LLM01 — Prompt Injection directo e Indirect RAG Poisoning)**: `LangGraphTriageAgent` y `LangGraphDuplicateDetector` interpolan directamente texto externo (`title`, `raw_text`) y documentos recuperados desde `pgvector` en los *prompts* sin saneamiento, sin delimitadores XML ni pisos de seguridad deterministas, permitiendo degradar incidentes `P0` (IDOR o caída global de pagos) hacia `P3` o forzar falsos `is_duplicate=true` para silenciar fallas nuevas.
- **V3 (OWASP LLM06 — Excessive Agency / Confused Deputy)**: `src/adapters/inbound/mcp_server.py` expone escritura (`create_incident`) sin opción de mínimo privilegio (*read-only*) y retorna textos externos sin advertencia de contenido no confiable.
- **V4 (OWASP API Security)**: `src/adapters/inbound/api/` carece de autenticación opcional en tiempo constante (`X-API-Key`), límites de tamaño de *payload* y manejo de excepciones sin fuga de detalles internos.

Se requiere decidir **dónde y cómo** implementar los *guardrails* de seguridad de agentes y controles de frontera sin romper la pureza del núcleo hexagonal (`src/domain/` 100% `stdlib`, agnóstico a LLMs y protocolos) ni introducir dependencias operativas pesadas.

## 2. Opciones Consideradas

1. **Opción A — Acoplar el saneamiento de *prompts*, delimitadores XML y validaciones de seguridad dentro de `src/domain/`**:
   - *Ventajas*: Centraliza toda la validación en un único paquete junto con las reglas de negocio.
   - *Desventajas*: Viola `ADR-003` y la Constitución al introducir conceptos específicos de LLMs (*Prompt Injection*, etiquetas XML de *prompting*, RAG) y protocolos de transporte (cabeceras HTTP, flags MCP) dentro del dominio puro, dificultando reutilizar el dominio fuera de arquitecturas con LLM.

2. **Opción B — Delegar la seguridad a un proxy o modelo guardia externo dedicado (p. ej. Llama Guard / NeMo Guardrails server)**:
   - *Ventajas*: Ofrece clasificación semántica especializada de ataques y políticas centralizadas fuera del proceso Python.
   - *Desventajas*: Añade infraestructura adicional pesada (GPU o servicio externo de inferencia), incrementa la latencia por cada llamada, duplica consumo de cuota/recursos en desarrollo local y dificulta pruebas deterministas **100% offline** en CI.

3. **Opción C — Defensa en profundidad localizada en adaptadores (`src/adapters/outbound/agent_guardrails.py` + controles de frontera en `src/adapters/inbound/`) manteniendo `src/domain/` 100% puro**:
   - *Ventajas*: Preserva intacta la pureza de `src/domain/` y `src/application/` (verificable con Ruff `TID251`). Combina saneamiento y delimitación XML (`<untrusted_...>`) en `src/adapters/outbound/agent_guardrails.py` con invariantes deterministas post-LLM (`enforce_dedup_security_guard` y `enforce_triage_security_floor`), trazabilidad *opt-in* (`observability.py`) y controles de mínimo privilegio/OWASP en los adaptadores primarios (`mcp_server.py` y `api/`). Funciona con latencia despreciable, cero infraestructura extra y es verificable 100% *offline* mediante pruebas negativas.
   - *Desventajas*: Los patrones de detección léxica en `agent_guardrails.py` requieren mantenimiento evolutivo frente a nuevas técnicas de ofuscación, por lo que deben combinarse siempre con delimitación estructural XML, `SystemMessage` endurecido y pisos deterministas de invariantes críticos.

## 3. Decisión Arquitectónica

Se elige la **Opción C**: implementar la estrategia de seguridad y *guardrails* exclusivamente en la capa de adaptadores, conservando `src/domain/` 100% puro y agnóstico a LLMs y protocolos:

- **Adaptadores secundarios (`src/adapters/outbound/agent_guardrails.py` y `observability.py`)**: concentran el saneamiento de texto externo, la delimitación XML (`<untrusted_incident_title>`, `<untrusted_incident_report>`, `<untrusted_similar_incident>`), las funciones de defensa en profundidad (`enforce_dedup_security_guard` y `enforce_triage_security_floor`) y el registro *opt-in* de atributos `guardrail.*` en trazas MLflow.
- **Adaptadores primarios (`src/adapters/inbound/mcp_server.py` y `src/adapters/inbound/api/`)**: aplican controles específicos del canal —modo solo lectura (`INCIDENTOPS_MCP_READONLY`) y advertencia `untrusted_content_warning` en MCP; autenticación opcional `X-API-Key` con `hmac.compare_digest`, límites Pydantic y manejador global de errores opaco `500` en HTTP REST.

```mermaid
flowchart LR
    subgraph Inbound["src/adapters/inbound/ (Controles de Frontera)"]
        API["FastAPI (X-API-Key, Límites Pydantic, Error 500 Opaco)"]
        MCP["MCPServer (INCIDENTOPS_MCP_READONLY, untrusted_content_warning)"]
        CLI["Typer CLI"]
    end

    subgraph Core["Núcleo Hexagonal Puro (Sin Guardrails LLM ni Protocolos)"]
        APP["src/application/ (IncidentService, Ports)"]
        DOM["src/domain/ (100% stdlib, Reglas y SLA)"]
    end

    subgraph Outbound["src/adapters/outbound/ (Guardrails y Observabilidad)"]
        GRD["agent_guardrails.py (XML, Sanitize, Security Floor)"]
        OBS["observability.py (MLflow Tracing Opt-In)"]
        AGT1["LangGraphTriageAgent (V1)"]
        AGT2["LangGraphDuplicateDetector (V2)"]
        PGV["PgVectorIncidentSemanticStore (SQL Estático)"]
    end

    API --> APP
    MCP --> APP
    CLI --> APP
    APP --> DOM
    AGT1 --> GRD
    AGT1 --> OBS
    AGT1 --> PGV
    AGT2 --> GRD
    AGT2 --> OBS
    AGT2 --> PGV
```

## 4. Consecuencias y Trade-offs

**Positivas**:
- `src/domain/` y `src/application/` permanecen 100% libres de lógica de *prompting*, guardrails LLM, MLflow y detalles de transporte.
- Mitiga de forma determinista y auditable los cuatro vectores críticos (V1–V4) sin añadir contenedores ni servicios de inferencia adicionales.
- Permite pruebas negativas *offline* reproducibles en CI y validación *Eval-Driven Development* (Antes vs. Después) en MLflow.

**Negativas / Trade-offs**:
- Exige disciplina para que cualquier nuevo agente LLM o herramienta MCP reutilice `agent_guardrails.py` y los controles de mínimo privilegio de su adaptador.
- Las reglas heurísticas de detección de inyección deben calibrarse cuidadosamente con controles benignos en los *evals* para evitar *over-blocking*.
