---
id: BUG-0275
title: El LR de una intervención (modelo sin ella frente a modelo con ella) no queda como contraste en el guion
status: fixed
severity: medium
component: guion
found_in: 0.2.6
fixed_in: unreleased (after 0.2.6)
reported: 2026-12-17
reporter: David / revisión de los casos de una serie anual de ingresos, 2026-12-17
tags:
  - guion
  - contrastes
  - intervenciones
  - casos
references:
  - src/art/mcp_server.py:10199-10220 (compare_versions: «guion_path … unused currently, reserved»)
  - src/art/mcp_server.py:10394-10440 (compare_versions: el LR anidado, que sólo se imprime)
  - src/art/mcp_server.py:4467 (_resultados_al_guion)
  - src/art/mcp_server.py:4669, 4876 (sus dos únicos llamantes: formal_tests y ar_factorization)
  - src/art/describe.py:2595 (_fila_contraste: el formato de una fila)
  - bugs/BUG-0272-repro/SYN_m00.inp (el fixture que se reutiliza)
  - bugs/BUG-0275-repro/repro.py
---

## Summary

El caso de una serie se escribe desde el guion, y cada contraste tiene que
citarse con su hipótesis, su estadístico, su crítico y su veredicto. Para los
contrastes de orden de integración eso ya funciona: `formal_tests` escribe sus
filas en el campo `contrastes` de la entrada del modelo
(`_resultados_al_guion`). Para el contraste de una INTERVENCIÓN no hay camino.
`compare_versions` calcula el LR entre el modelo sin la intervención y el
modelo con ella, pero sólo lo imprime: su `guion_path` está documentado como
«unused currently, reserved». Ninguna otra herramienta escribe en
`contrastes` el LR, el t de ω ni el Wald de ganancia de `test_interventions`.

Consecuencia: un escalón contrastado y rechazado no deja constancia como
contraste. El LR acaba en texto libre (el `callejón` de la versión abandonada,
o la razón de un nodo) o en ninguna parte, y el caso no lo puede citar. Es lo
que se vio al revisar los casos contra el protocolo 1 de janus: frases como
«needs no step in 1781» quedaron con `[MISSING: statistic]` porque el
contraste no se había hecho, y al hacerlo no hay dónde anotarlo como tal.

## Impact

Medio. No cambia ninguna estimación, pero rompe la trazabilidad que el guion
promete para los casos: los LR de intervención (el contraste más frecuente de
un análisis guiado, junto con el de órdenes) son justo los que hoy no se
registran con cifra. El analista los copia a mano o se pierden; y una regla de
trabajo que exige «cada contraste anotado como contraste» no se puede cumplir
con las herramientas.

## Reproduction

Fixture: `SYN_m00.inp` de BUG-0272 (sintética: anual 1714-1805, log, d=1,
MA(1), media; subida del 27 % en 1781) y `SYN_m01.inp`, la misma con un
escalón de un ω en 1781. Se estiman las dos con `estimate_and_diagnose` en un
guion temporal (m01 con `base_pre_path` = m00.pre) y se comparan.

```
python3 bugs/BUG-0275-repro/repro.py   # sale con 1 mientras esté abierto
```

Salida observada:

```
compare_versions LR line: LR = 2·(-349.648−-353.167) = **7.037**, df=1, p=0.0080 → B mejora significativamente ✓
rows in `contrastes` of the guion: 0
ABIERTO: el LR se calcula y no queda en el guion
```

## Root cause

`_resultados_al_guion` existe y busca la entrada por la huella del `.pre`,
pero sólo lo llaman `formal_tests` (campo `contrastes`) y `ar_factorization`
(campo `factorizacion`). `compare_versions` recibe `guion_path` y no lo usa.

## Fix

Propuesta:

1. `compare_versions`, cuando los modelos están anidados y sus verosimilitudes
   son comparables, escribe con `_resultados_al_guion` una fila en
   `contrastes` de la entrada del modelo MÁS RICO (el que lleva la
   intervención o el parámetro de más), con `_fila_contraste`:
   `contraste="LR anidado"`, la hipótesis («A ⊂ B: los parámetros de más son
   0», nombrándolos a partir del diff de especificación: «escalón 1781»),
   `estadistico`, `g.l.`, `critico` al 5 % y `veredicto`, y la versión de la
   que es restricción. Devuelve la línea «registrado en …» como hace
   `formal_tests`.
2. Igual para `test_interventions`: el t de cada ω y el Wald de ganancia nula,
   en la entrada del modelo contrastado.
3. Si el modelo restringido no es una entrada del guion, se registra igual en
   la del rico y se dice.

## Validation

- `repro.py` sale con 0: hay al menos una fila en `contrastes` con el LR de
  7,037 y g.l. 1.
- Repetir la comparación AÑADE otra fila (como `formal_tests`), no pisa.
- Un par no anidado o con verosimilitudes no comparables no escribe nada.

## Nota lateral (no es este bug)

Al preparar el repro, `confirm_and_estimate` sobre `SYN_m01.inp` devolvió el
mismo modelo que sobre `SYN_m00.inp`: sin el escalón y sin la media (ℓ y θ
idénticos). Si `confirm_and_estimate` construye el modelo desde el estado de
identificación y no desde el `.inp`, conviene que lo diga cuando el `.inp`
trae términos que va a ignorar; si no es así, es otro bug.

## Resolution (2026-12-17)

Hecho el punto 1 y el 3 de la propuesta: `compare_versions`, cuando los dos
modelos están anidados y sus verosimilitudes son comparables, escribe con
`_resultados_al_guion` una fila en `contrastes` de la entrada del modelo MÁS
RICO, sea A o B: `contraste = "LR anidado"`, la hipótesis con lo que el rico
lleva de más (el diff de especificación: `+step(1781)`), `estadistico` (el de
las verosimilitudes exactas, no redondeadas), `gl`, `p`, críticos al 10, 5 y
1 %, veredicto, `restringido` (el fichero del modelo restringido) y las dos
verosimilitudes. La respuesta termina con la línea que dice si consta y dónde.
Repetir la comparación añade otra corrida. Un par no anidado, no comparable o
con LR negativo no escribe nada. Si el modelo restringido no es una entrada
del guion, se registra igual en la del rico.

Queda fuera el punto 2 (el t de cada ω y el Wald de ganancia de
`test_interventions`): son contrastes sobre un solo modelo, que el caso lee de
la hoja del modelo; si hace falta que consten en `contrastes`, va en un parte
propio.

La nota lateral no es un defecto: `confirm_and_estimate` documenta que ignora
la especificación del `.inp` salvo con `base_pre_path`.

Tests: `tests/test_bug_0275_lr_al_guion.py`.
