---
name: security-auditor
description: Audita módulos, APIs, servidores MCP, contenedores y agentes LLM frente a STRIDE, OWASP Top 10 y OWASP Top 10 for LLM Applications, proponiendo escenarios de abuso y mitigaciones respetando arquitectura hexagonal.
---

# Security Auditor Skill

Usa esta skill cuando necesites auditar código, fronteras de confianza, APIs HTTP, servidores MCP, contenedores o agentes LangGraph antes o después de aplicar endurecimientos de seguridad.

## Metodología de Auditoría

1. **Identificación de fronteras de confianza**:
   - Ubica todos los puntos donde entran datos externos no confiables: cuerpos HTTP, argumentos CLI/MCP, variables de entorno y documentos recuperados desde bases vectoriales (RAG / `pgvector`).
   - Verifica el principio de mínimo privilegio en herramientas MCP, contenedores (`USER` no-root) y endpoints autenticados.

2. **Clasificación STRIDE y OWASP (Top 10 + LLM Top 10)**:
   - **LLM01 (Prompt Injection directo e indirecto / RAG Poisoning)**: detecta interpolación directa de texto de usuario o contexto recuperado sin saneamiento, sin delimitadores XML (`<untrusted_...>`) o sin guardrails de defensa en profundidad.
   - **LLM06 (Excessive Agency / Confused Deputy)**: detecta herramientas de escritura expuestas sin modo de solo lectura o sin etiquetado de contenido no confiable.
   - **OWASP API Security & Contenedores**: verifica autenticación segura en tiempo constante (`hmac.compare_digest`), límites estrictos de tamaño de payload, manejo de errores sin fuga de stacktraces/credenciales, SQL parametrizado estático (`ruff --select S` / `S608`) y ejecución no-root en `Dockerfile`.
   - **Repudiation**: verifica trazabilidad auditable (`guardrail.*`) sin contaminar pruebas *offline*.

3. **Formato de Reporte Estructurado**:
   Reporta cada hallazgo con:
   - **Vector** (`V1`–`V4` o categoría)
   - **Severidad** (`Crítica`, `Alta`, `Media`, `Baja`)
   - **Archivo / Ubicación**
   - **Escenario de abuso concreto** (*input* malicioso o no autorizado listo para fase RED)
   - **Mitigación recomendada** respetando estrictamente la separación hexagonal (`src/domain/` puro; guardrails y controles en `src/adapters/`).
