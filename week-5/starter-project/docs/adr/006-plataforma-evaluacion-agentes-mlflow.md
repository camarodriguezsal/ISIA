# ADR-006: Adopción de MLflow 3 Autohospedado como Plataforma de Evaluación de Agentes

**Estado**: Aceptado
**Fecha**: 2026-12-09
**Autor(es)**: Equipo IncidentOps (ISIA — Semana 4)
**Reemplaza a**: N/A *(extiende `ADR-003`, `ADR-004` y `ADR-005` incorporando la infraestructura de evaluación offline sin modificar el núcleo de producción)*.

## 1. Contexto y Problema

Al finalizar la Semana 3, **IncidentOps** cuenta con dos agentes construidos con LangGraph (`LangGraphDuplicateDetector` y `LangGraphTriageAgent`) respaldados por `pgvector` y Gemini detrás de puertos hexagonales. Aunque ambos pasan sus pruebas unitarias *offline* con dobles de prueba en `pytest`, las pruebas unitarias solo validan el cableado estructural del grafo y **no miden la calidad real y no determinista** de la recuperación vectorial, los prompts y el modelo frente a casos de negocio representativos.

Se requiere adoptar una plataforma de evaluación sistemática (*Graders & Evals*) que cumpla cuatro restricciones estructurales:
1. Ejecutar localmente en coherencia con el archivo `docker-compose.yml` existente, sin requerir cuentas en la nube ni licencias comerciales.
2. Mantener **aislamiento total** respecto a `src/domain/`, `src/application/` y `src/adapters/inbound/` (cero imports de librerías de evaluación en el núcleo de negocio).
3. Ejercitar `pgvector` real sin alterar nunca los datos de la base operativa `db` (`:5432/incidentops`).
4. Combinar *scorers* deterministas sobre contratos estructurados con *LLM-as-a-Judge* usando `GEMINI_API_KEY` y modelos separables (`GEMINI_JUDGE_MODEL`).

## 2. Opciones Consideradas

1. **Opción A — MLflow 3 autohospedado (`ghcr.io/mlflow/mlflow:v3.18.0`)**:
   - *Ventajas*: Licencia **Apache 2.0** (100% *open-source* sin funciones bloqueadas para autohospedaje); despliega en **1 único contenedor liviano** con backend SQLite sobre volumen persistente bajo `profiles: ["eval"]` junto a `db-eval`; ofrece un SDK unificado (`mlflow.genai.evaluate()`, `@scorer`, `make_judge()`) con soporte nativo para `gemini:/<modelo>` mediante `GEMINI_API_KEY` y UI web local en `:5000`.
   - *Desventajas*: Menos especializado en gestión colaborativa de prompts en la nube que plataformas SaaS dedicadas; requiere definir convenciones explícitas para inspección por CLI cuando no hay acceso directo al puerto `5000`.

2. **Opción B — LangSmith (+ `openevals` / `agentevals`)**:
   - *Ventajas*: Plataforma canónica del ecosistema LangChain/LangGraph con integración nativa de trazas y librerías abiertas locales (`openevals`/`agentevals`) para evaluar trayectorias.
   - *Desventajas*: El plan gratuito (*Developer*, 5,000 trazas/mes) existe **solo en la nube**; el autohospedaje está restringido al plan **Enterprise pago** y exige Kubernetes/Helm, incumpliendo el requisito de ejecución local reproducible en Docker Compose sin cuentas externas ni licencias comerciales.

3. **Opción C — Arize Phoenix**:
   - *Ventajas*: Se despliega en 1 contenedor liviano (`arizephoenix/phoenix`) con evaluación y trazabilidad construidas sobre OpenTelemetry (*OpenInference*).
   - *Desventajas*: Utiliza **Elastic License 2.0** (*source-available*, no OSI *open-source* permisiva) y fragmenta el ecosistema Python en múltiples paquetes (`phoenix-client`, `phoenix-evals`, `openinference-*`), aumentando la complejidad de dependencias frente a un SDK unificado.

4. **Opción D — Langfuse autohospedado**:
   - *Ventajas*: Núcleo *open-source* bajo licencia MIT con interfaz web muy completa para datasets, experimentos y *LLM-as-a-Judge*.
   - *Desventajas*: Su despliegue local en Docker Compose levanta **6–7 contenedores** (`web`, `worker`, PostgreSQL, ClickHouse, Redis, MinIO) con alto consumo de RAM y CPU en equipos de desarrollo, además de reservar ciertas capacidades empresariales bajo licencia paga (`ee/`).

## 3. Decisión Arquitectónica

Se elige la **Opción A: MLflow 3 autohospedado (`ghcr.io/mlflow/mlflow:v3.18.0`)** activado únicamente bajo `profiles: ["eval"]` en `docker-compose.yml` junto con un contenedor PostgreSQL + `pgvector` dedicado (`db-eval` en `:5433/incidentops_eval`).

- Todo el código de evaluación (corpus semilla, *golden datasets*, *scorers* deterministas, jueces LLM, *runners* e inspector) reside exclusivamente en el directorio de primer nivel `evals/`, fuera de `src/`.
- `src/domain/ruff.toml`, `src/application/ruff.toml` y `src/adapters/inbound/ruff.toml` bloquean estáticamente `mlflow` (`TID251`) para impedir fugas hacia la arquitectura hexagonal.
- `evals/seed_corpus.py` impone una guarda de seguridad obligatoria sobre `EVAL_DATABASE_URL` (esquema PostgreSQL, nombre terminado en `_eval` y distinto de `DATABASE_URL`).

```mermaid
flowchart LR
    subgraph RuntimeApp["Entorno Operativo (docker compose up -d)"]
        subgraph HexSrc["src/ (Núcleo Hexagonal Protegido por Ruff TID251)"]
            INB["src/adapters/inbound/ (API, CLI, MCP)"]
            APP["src/application/ (IncidentService, Ports)"]
            DOM["src/domain/ (100% stdlib)"]
            OUT["src/adapters/outbound/ (Repos, pgvector, Agentes LangGraph)"]
        end
        DB_APP[("db (:5432/incidentops)")]
    end

    subgraph EvalEnv["Entorno de Evaluación Aislado (docker compose --profile eval up -d)"]
        EVALS["evals/ (seed_corpus, datasets, scorers, runners, inspect_eval)"]
        DB_EVAL[("db-eval (:5433/incidentops_eval)")]
        MLF["mlflow (:5000, SQLite + Artifacts)"]
    end

    INB --> APP --> DOM
    OUT --> APP
    OUT --> DB_APP

    EVALS --> OUT
    EVALS --> DB_EVAL
    EVALS --> MLF
```

## 4. Consecuencias y Trade-offs

**Positivas**:
- Evaluación 100% reproducible, local, gratuita y sin dependencias de cuentas externas ni licencias comerciales.
- Aislamiento físico total entre los datos operativos (`db` en `:5432`) y el corpus experimental (`db-eval` en `:5433`).
- Cero contaminación del código de producción en `src/`, verificado estáticamente por `uv run ruff check src/ evals/ tests/`.
- Comparación cuantitativa homogénea entre *baselines* deterministas y agentes LangGraph en una única UI (`http://localhost:5000`) y vía CLI (`evals/inspect_eval.py`).

**Negativas / Trade-offs**:
- El servidor local de MLflow usa SQLite (`sqlite:////mlflow/mlflow.db`) sobre un volumen Docker, suficiente para evaluación local individual pero no orientado a alta concurrencia multi-usuario sin migrar su backend store.
- Los evaluadores *LLM-as-a-Judge* introducen consumo adicional de cuota en Gemini y sesgos probabilísticos (auto-preferencia, verbosidad), lo que obliga a configurar `GEMINI_JUDGE_MODEL` separado de `GEMINI_MODEL`, exigir `generate_rationale_first=True` y realizar calibraciones periódicas Humano-vs-Juez.
