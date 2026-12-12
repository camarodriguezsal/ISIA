---
name: qa-test-auditor
description: Guía la escritura de pruebas TDD basadas en contratos y audita suites generadas por IA contra pruebas engañosas (Reward Hacking), exigiendo cobertura real >= 80% sobre el núcleo de negocio.
---

# QA Test Auditor Skill

Usa esta skill para diseñar pruebas unitarias/negativas de alta señal y auditar suites de pruebas generadas por IA antes de aprobar un Quality Gate.

## Principios Obligatorios

1. **TDD Guiado por Contratos**:
   - Escribe primero casos borde y pruebas negativas en fase **RED** a partir de la especificación, invariantes de dominio y contratos de error (`ValidationError`, `IncidentNotFoundError`, `PermissionError`, `401`, `422`, `500`), antes de implementar o endurecer el código.

2. **Auditoría Explícita contra 4 Señales de "Prueba Engañosa" (*Reward Hacking*)**:
   Revisa cada prueba nueva o modificada y rechaza cualquiera que presente:
   - **(a) Aserciones vacías o triviales**: p. ej. `assert result is not None`, `assert isinstance(result, dict)` o solo comprobar `status_code == 200` sin verificar valores de dominio ni efectos esperados.
   - **(b) Mocks excesivos que reemplazan la lógica bajo prueba**: parchar la propia función o regla de negocio que se dice estar probando, anulando la verificación real.
   - **(c) Ausencia de casos límite e inválidos**: probar solo el *happy path* omitiendo fronteras de horario hábil, fines de semana, cadenas en blanco, límites de longitud, errores de persistencia o entradas maliciosas.
   - **(d) Pruebas no falsificables**: pruebas que seguirían pasando incluso si se invierte una condición de negocio crítica (p. ej. `is_breached`, `is_duplicate`, `severity` o `PermissionError`).

3. **Cobertura Real y Verificable**:
   - Exige cobertura real `>= 80%` sobre `src/domain/` y `src/application/` (`pytest --cov=src/domain --cov=src/application --cov-report=term-missing --cov-fail-under=80`) respaldada por aserciones específicas sobre cada rama cubierta.
