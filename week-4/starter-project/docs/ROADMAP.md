# Roadmap de Producto y Operaciones — IncidentOps

| Hito | Iniciativa | Valor de Negocio y Alcance Operativo | Estado |
| :--- | :--- | :--- | :--- |
| **H001** | Triaje multi-interfaz | Exponer la clasificación y el enrutamiento determinista de reportes sin persistencia para consumo inmediato desde web y terminal. | Completado |
| **H002** | Resumen de incidentes activos | Permitir consultar los incidentes actualmente activos, sus incumplimientos de SLA y el filtrado por componente desde web y terminal. | Completado |
| **H003** | Ciclo de vida, duplicados y SLA | Registrar incidentes entrantes de forma persistente, alertar si ya existe un incidente equivalente abierto y auditar su estado de SLA en cualquier instante de referencia. | Completado |
| **H004** | Persistencia relacional dedicada y runtime en contenedores | Preparar el servicio para una ejecución reproducible en contenedores con base de datos relacional dedicada y verificación real de conectividad operativa. | Completado |
| **H005** | Triaje Agéntico con Respaldo Determinista | Sustituir las reglas literales de clasificación de severidad, componente, equipo y clave de correlación por un agente inteligente que utilice historial de incidentes similares como referencia y preserve el motor determinista como respaldo automático en todos los canales (REST, CLI y MCP). | Completado |
| **H006** | Evaluación Sistemática de Agentes (*Graders & Evals*) | Disponer de una suite reproducible que compare cuantitativamente los clasificadores deterministas heredados frente a los agentes LangGraph en métricas exactas y calidad de justificación (*LLM-as-a-Judge*) sobre una plataforma de evaluación autohospedada en contenedores. | Completado |
