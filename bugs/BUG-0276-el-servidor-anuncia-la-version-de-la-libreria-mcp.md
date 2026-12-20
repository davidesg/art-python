---
id: BUG-0276
title: El servidor MCP de art anuncia como versión la de la librería mcp, no la suya
status: fixed
severity: low
component: mcp
found_in: 0.2.7
fixed_in: unreleased (after 0.2.7)
reported: 2026-12-19
reporter: la prueba de uso de atsw (docs/ESTUDIO-prueba-de-uso.md §3, hallazgo 1)
tags:
  - mcp
  - version
references:
  - src/art/mcp_server.py (mcp = FastMCP(...))
  - mcp/server/lowlevel/server.py (create_initialization_options: server_version = self.version or la de mcp)
---

## Summary

En el `initialize` del protocolo, `serverInfo.version` es la versión de la
librería `mcp` (1.30.0), no la de art-tseries. Un cliente que la enseñe dice
«ART 1.30.0».

## Impact

No rompe nada. Confunde a quien mira qué versión de art tiene conectada, y es
el mismo defecto en los cuatro servidores de la suite (art, mtram, sima,
janus).

## Reproduction

    python3 bugs/BUG-0276-repro/repro.py   # sale 1 mientras esté abierto

## Root cause

`FastMCP(...)` no acepta la versión del servidor y crea su servidor de bajo
nivel sin ella; `create_initialization_options` cae entonces en la versión
del paquete `mcp`.

## Fix

Tras crear `mcp`, `mcp._mcp_server.version = art.__version__`.

## Validation

El repro sale 0; `tests/test_bug_0276_0277_uso.py` lo comprueba por el
`initialize` de una sesión en memoria.
