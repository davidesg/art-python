---
id: BUG-0277
title: generate_forecast con output_fuf_path en .out escribe X.out.inp, y no dice que el informe de fuf hay que hacerlo aparte
status: fixed
severity: low
component: mcp
found_in: 0.2.7
fixed_in: unreleased (after 0.2.7)
reported: 2026-12-19
reporter: la prueba de uso de atsw (docs/ESTUDIO-prueba-de-uso.md §3, hallazgo 3)
tags:
  - mcp
  - fuf
  - janus
references:
  - src/art/mcp_server.py (_fuf_path, generate_forecast)
---

## Summary

`generate_forecast(output_fuf_path=X)` escribe la ENTRADA de fuf, `X.inp`, y
no corre fuf. Si el nombre trae otra extensión se le añade `.inp`: con
`Buffalo_f.out` escribe `Buffalo_f.out.inp`, y `fuf-py` sobre él escribiría
`Buffalo_f.out.out`. Ni la documentación ni la respuesta dicen que el informe
de fuf, el `.out` que lee janus, lo escribe `fuf-py X`.

## Impact

Un analista, o un agente, que pasa `Buffalo_f.out` esperando un `.out` para
janus se encuentra con otro nombre y sin informe.

## Reproduction

    python3 bugs/BUG-0277-repro/repro.py   # sale 1 mientras esté abierto

## Root cause

`_fuf_path` sólo respetaba `.inp` y `.pre`, y añadía `.inp` a todo lo demás.

## Fix

Un `.out` se sustituye por `.inp` (`Buffalo_f.out` -> `Buffalo_f.inp`). La
documentación de la herramienta dice que el fichero es la entrada de fuf, y
la respuesta da los dos nombres y la orden: `fuf-py X` escribe `X.out`.

## Validation

El repro sale 0; `tests/test_bug_0276_0277_uso.py` corre `generate_forecast`
con un `.out`.
