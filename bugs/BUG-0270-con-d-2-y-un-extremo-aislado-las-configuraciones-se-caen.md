---
id: BUG-0270
title: Con d=2 y un extremo aislado no hay configuración de escalones, y guided_intervention (Llamada 2) e incident_configurations se caen con «max() iterable argument is empty»
status: fixed
severity: medium
component: interventions
found_in: 0.2.6
fixed_in: unreleased
reported: 2026-11-29
reporter: Claude / estudio de la escalera, 2026-11-29 (53 episodios reales)
tags:
  - configuraciones
  - traceback
references:
  - src/art/configuracion.py (arranques_candidatos: n = E − d + 1; evalua_configuraciones: max() sobre una lista vacía)
  - src/art/mcp_server.py (guided_intervention Llamada 2; incident_configurations)
  - bugs/BUG-0270-repro/repro.py
---

## Summary

`arranques_candidatos` escribe un episodio de E residuos contiguos, con d
diferencias regulares, como E − d + 1 escalones en el nivel. Con d = 2 y un
extremo aislado, sin vecinos activos, la cuenta da cero y la lista de
candidatos vuelve vacía. `evalua_configuraciones` hacía `max()` sobre ella y
las dos herramientas que la llaman devolvían una traza de Python.

## Impact

Medio. La herramienta no da una forma equivocada: no da nada, y lo que el
analista o el agente reciben es una traza, sin saber que el motivo es el
orden de diferenciación. `suggest_intervention_form(form="auto")` no se cae
(tiene su propia guarda).

## Reproduction

Fixture: `bugs/BUG-0270-repro/Moncloa_m03.pre` (mensual, d = 2). Extremo en
08/2010, z = −3,85, sin vecino con |z| ≥ 1.

    guided_intervention(inp_path=…, date="08/2010")
    incident_configurations(inp_path=…, date="08/2010")
    → ValueError: max() iterable argument is empty   (configuracion.py:620)

    python3 bugs/BUG-0270-repro/repro.py   # exits 1 while open

## Root cause

`evalua_configuraciones` guardaba el caso vacío para `_centro` y no para
`_radio`, en la línea siguiente.

## Fix

`evalua_configuraciones` admite la lista vacía y devuelve un conjunto sin
candidatos. `describe_configuraciones` distingue «no hay nada que estimar» de
«ninguna estimable» y dice por qué (`configuracion.SIN_CANDIDATOS`): la cuenta
E − d + 1, que con d = 2 y un extremo aislado da cero; que se revise si d = 2
es la diferenciación que se quiere; y que, si lo es, la forma la da el
analista en la Llamada 3. El veredicto de la Llamada 2 dice que la herramienta
no propone forma. No se cambia qué candidatos se generan ni ninguna regla.

## Validation

`bugs/BUG-0270-repro/repro.py` sale con 0.
Tests: `tests/test_bug_0270_sin_candidatos.py`.
