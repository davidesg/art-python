---
id: BUG-0273
title: Las herramientas MCP aceptan en silencio argumentos que no existen — un parámetro mal escrito o inventado se descarta y la respuesta llega como si se hubiera usado
status: fixed
severity: medium
component: mcp-tools
found_in: 0.2.6
fixed_in: unreleased (after 0.2.6)
reported: 2026-12-11
reporter: David / revisión de la sesión Plata México, 2026-12-11
tags:
  - mcp
  - argumentos
references:
  - src/art/mcp_server.py:999 (mcp = FastMCP(...): las 52 herramientas se registran con el modelo de argumentos por defecto)
  - mcp 1.27.2, server/fastmcp/utilities/func_metadata.py:48-66 (ArgModelBase: model_config sin `extra`, que en pydantic es «ignore») y :88 (model_validate antes de llamar a la función)
  - bugs/BUG-0271-lo-extramuestral-no-puede-declarar-la-duracion-de-un-suceso-transitorio.md (su repro llama con `evento_hasta`, que no existe, y la herramienta responde con normalidad)
  - bugs/BUG-0116-la-descripcion-de-la-herramienta-no-sobrevive-al-cliente.md (el agente llama a menudo sin tener el esquema delante)
  - bugs/BUG-0273-repro/repro.py
---

## Summary

Cualquier herramienta del servidor MCP de art acepta argumentos que no están
en su firma. El argumento se descarta antes de que la herramienta se ejecute y
la respuesta es exactamente la misma que sin él: ni error ni aviso. Quien
llama —el agente casi siempre— cree que su parámetro se usó.

## Impact

Medio. No falsea ningún número, pero oculta errores de llamada justo donde más
cuestan:

- un parámetro mal escrito (`umbral_activos`, `evento_naturalesa`) deja la
  herramienta en su valor por defecto y el análisis sigue con otra cosa que la
  pedida;
- un parámetro que el agente supone que existe oculta una carencia de la
  herramienta. Es el caso que lo descubrió: en BUG-0271 no hay forma de
  declarar la duración de un suceso, y una llamada con `evento_hasta="1744"`
  responde con normalidad y fija la configuración corta, sin decir que la
  duración no se leyó;
- en el carril autónomo nadie mira la llamada: el guion registra una decisión
  tomada con argumentos que no llegaron.

Un argumento obligatorio que falta sí da error (se vio el 10-dic con
`guion_annotate` llamada con `note` en lugar de `campo` y `texto`): lo que
falla es solo el argumento de más.

## Reproduction

    python3 bugs/BUG-0273-repro/repro.py   # exits 1 while open

Llama a `protocolo_autonomo` (sin argumentos) y otra vez con
`argumento_que_no_existe="x"`. Hoy las dos respuestas son idénticas:

    known call answers: True
    unknown argument refused or named in the answer: False | same answer as without it: True

## Root cause

No es código de art: FastMCP valida los argumentos con un modelo de pydantic
que construye de la firma de cada función (`ArgModelBase`), y ese modelo no
fija `extra`, de modo que vale el defecto de pydantic, «ignore». Los
argumentos desconocidos se tiran en `model_validate` y la función recibe solo
los que conoce. Las 52 herramientas de art heredan ese modelo.

Por la misma razón es de esperar lo mismo en los demás servidores de la suite
que usan FastMCP (mtram, sima, janus). No está comprobado.

## Fix

Propuesto, sin aplicar: después de registrar las herramientas, recorrerlas
(el servidor ya lo hace en mcp_server.py:1439) y poner
`extra="forbid"` en el modelo de argumentos de cada una, reconstruyéndolo; o,
si se prefiere no depender de un interior de FastMCP, envolver el registro
con un decorador que compare los argumentos recibidos con la firma. En los dos
casos el mensaje debe nombrar el argumento sobrante y listar los que la
herramienta admite, que es lo que el agente necesita para corregir la llamada.

A decidir: error o aviso. Un error corta una llamada que hoy «funciona»; un
aviso al principio de la respuesta se puede perder. La escuela de este
registro (BUG-0010, BUG-0116) es que lo que no se pudo hacer se dice: error.

## Validation

`bugs/BUG-0273-repro/repro.py` sale con 0. Test: una herramienta llamada con
un argumento de más devuelve un error que lo nombra; con sus argumentos, la
misma respuesta que antes.

## Resolution (2026-12-17)

Hecho con la primera opción del parte, y como ERROR: `_rechaza_argumentos_desconocidos`
(mcp_server.py), llamada una vez con todas las herramientas registradas, pone
delante del modelo de argumentos de cada una una comprobación de los nombres.
Un argumento que no está en la firma corta la llamada antes de ejecutar:

    `guided_intervention` no tiene el argumento `umbral_activos`. No se ha
    ejecutado. Admite: `aportada_por`, `con_figuras`, `date`, …

El esquema que ve el cliente no cambia (no se añade ningún campo). Las 52
herramientas quedan cubiertas, y una nueva lo queda al registrarse.

No cubre los demás servidores de la suite (mtram, sima, janus), que heredan el
mismo defecto de FastMCP: cada uno lleva su parte.

Tests: `tests/test_bug_0273_argumentos_desconocidos.py`.

La guarda encontró en el registro un caso que el defecto escondía: el repro de
BUG-0270 llamaba a `incident_configurations` con `date="08/2010"`, que esa
herramienta no tiene (toma el episodio por su observación en `at`). El
argumento se tiraba y el repro pasaba porque, sin `at`, la herramienta analiza
el episodio de mayor |z|, que en ese fichero es justo el de 08/2010. El repro
pasa ahora `at=0` y lo dice.
