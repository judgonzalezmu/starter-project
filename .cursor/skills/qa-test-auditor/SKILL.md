---
name: qa-test-auditor
description: >-
  Contract-guided TDD (RED edge cases from spec/contrato before implementation)
  and Reward Hacking audit of generated suites against trivial asserts, mocked
  SUT logic, missing boundaries, and tests that pass under inverted business
  conditions. Requires real coverage on src/domain/ and src/application/ without
  inflated tests. Use when writing or reviewing unit/domain tests, TDD RED/GREEN,
  pytest-cov for domain/application, Reward Hacking, prueba engañosa, or QA
  audit of a test suite.
---

# QA Test Auditor — IncidentOps

## Mandate (verbatim)

Trabajar con TDD guiado por contratos: escribir casos borde en fase RED a partir de la
especificación/contrato antes de tocar la implementación.
Auditar explícitamente la suite generada contra 4 señales de "prueba engañosa"
(Reward Hacking): (a) aserciones vacías o triviales ( assert res is not None ), (b)
mocks que reemplazan la propia lógica bajo prueba, (c) ausencia de casos límite/inválidos, y
(d) pruebas que seguirían pasando incluso si se invierte una condición de negocio.
Exigir cobertura real sobre src/domain/ y src/application/ sin pruebas
infladas.

## When to apply

- Escribir o ampliar tests de dominio/aplicación
- Revisar una suite generada (agente o humano) antes de GREEN/refactor
- Medir o interpretar cobertura sobre `src/domain/` y `src/application/`
- Detectar Reward Hacking / pruebas engañosas

No reabre reglas de negocio de ADR-002 ni del consenso de triaje salvo pedido explícito.
Los escenarios BDD de adaptadores siguen `.cursor/skills/bdd-acceptance/SKILL.md`;
este skill cubre TDD de lógica pura y la auditoría de la suite.

## Workflow TDD por contrato

1. **Contrato**: localizar spec (`specs/`, `docs/adr/`, constitución) y listar
   invariantes observables (severidad, equipo, SLA, claves, errores).
2. **RED — casos borde primero**: escribir tests que fallen por comportamiento
   ausente/incorrecto *antes* de tocar implementación. Incluir al menos:
   - happy path del contrato
   - límite inferior/superior (umbrales, horarios, 75% escalation, clipping)
   - entrada inválida / rechazada (si el contrato lo define)
   - condición de negocio que, invertida, debería romper el test
3. **Auditoría Reward Hacking** (sección siguiente) sobre la suite en RED/GREEN.
4. **GREEN**: mínima implementación que haga pasar los tests del contrato.
5. **Cobertura real**: medir solo dominio + aplicación; no inventar tests que
   solo suban el porcentaje.

```bash
uv run pytest --cov=src/domain --cov=src/application --cov-report=term-missing
```

Tras cambios de dominio: también `uv run python -m src.domain.triage_rules` y
`uv run python -m src.domain.sla_calculator` cuando aplique.

## Auditoría — 4 señales de Reward Hacking

Revisar **cada** test nuevo o modificado. Fallar la auditoría si alguna señal
está presente sin justificación documentada.

| Señal | Detectar | Rechazar / exigir |
| :--- | :--- | :--- |
| **(a) Aserciones vacías/triviales** | `assert res is not None`, `assert True`, solo type checks, solo status sin payload de negocio | Aserciones sobre valores del contrato (P0/P1, equipo, minutos SLA, `breached`, clave de duplicado, mensaje de error) |
| **(b) Mocks que reemplazan la SUT** | mock/patch de `classify_*`, `evaluate_sla_*`, `IncidentService` interno, o del módulo bajo prueba | Probar dominio/aplicación real; mockear solo puertos outbound (repo, clock externo) en el borde |
| **(c) Sin casos límite/inválidos** | solo happy path | Al menos un borde y un inválido/rechazo alineados al contrato |
| **(d) Pasan si se invierte la condición** | assert permisivo (`in`, `>=` flojo, substring), o no fija el valor esperado | Test que falle si se niega el `if` de negocio (p. ej. P0↔P1, 24/7↔hábil, equipo equivocado) |

### Checklist por suite

```text
Reward Hacking audit:
- [ ] (a) Ninguna aserción trivial; Then fija observables de negocio
- [ ] (b) La lógica bajo prueba no está mockeada
- [ ] (c) Hay casos límite e inválidos del contrato
- [ ] (d) Invertir la condición de negocio rompería al menos un test
- [ ] Cobertura sobre src/domain/ y src/application/ es real (sin tests inflados)
```

## Cobertura real (sin inflación)

**Cuenta como cobertura real**: ejecutar caminos de `src/domain/` y
`src/application/` con entradas del contrato y aserciones (a)–(d) sólidas.

**No cuenta / rechazar**:

- Tests que solo importan módulos o instancian sin invocar reglas
- Tests cuyo único objetivo es tocar líneas `Missing` sin assert de negocio
- Duplicar el mismo happy path con nombres distintos
- Cubrir adaptadores (`src/adapters/`) para “maquillar” el total de este informe

Al reportar cobertura, citar `%` total y módulos débiles (`Miss` / `Missing`),
más hallazgos (a)–(d) por archivo de test.

## Formato de informe

```markdown
## QA Test Auditor

### Contrato / spec
- <ruta o ADR> — invariantes bajo prueba

### RED (casos borde)
- `test_*` — qué debe fallar y por qué

### Reward Hacking
| Test | (a) | (b) | (c) | (d) | Nota |
| :--- | :-: | :-: | :-: | :-: | :--- |
| `test_…` | OK/FAIL | … | … | … | … |

### Cobertura (`src/domain` + `src/application`)
- Total: XX% | Débiles: `<módulo>` YY% (líneas …)
- Inflación detectada: sí/no — detalle

### Veredicto
- PASS | FAIL — siguiente acción (arreglar asserts / añadir borde / quitar mock)
```

## Anti-patrones rápidos

```python
# FAIL (a)
assert result is not None

# FAIL (b)
with patch("src.domain.triage_rules.classify_incident_report", return_value=...):
    ...

# FAIL (c) — solo un caso feliz, sin borde ni inválido

# FAIL (d) — seguiría en verde si severity fuera el valor opuesto
assert result.severity_level in {"P0", "P1", "P2", "P3"}
```

```python
# OK — observable de contrato; fallaría al invertir la regla
assert result.severity_level == "P0"
assert result.suggested_team == "Backend-Core"
assert evaluation.breached is True
```
