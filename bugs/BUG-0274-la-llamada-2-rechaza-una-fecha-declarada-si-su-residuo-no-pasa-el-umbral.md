---
id: BUG-0274
title: La Llamada 2 rechaza una fecha declarada con su información extramuestral si el residuo de esa fecha no pasa el umbral — lo declarado no gobierna la entrada
status: open
severity: medium
component: interventions
found_in: 0.2.6
fixed_in:
reported: 2026-12-12
reporter: David / telemetría de la sesión Plata México, 2026-12-12
tags:
  - intervenciones
  - extramuestral
  - llamada-2
references:
  - src/art/mcp_server.py:10913-10938 (Llamada 2: los extremos por encima de `threshold`, los episodios, y el error si la fecha no cae en ninguno)
  - bugs/BUG-0268-la-escalera-recomienda-el-escal-n-1a-que-falla-t.md (lo extramuestral y la configuración que fija)
  - bugs/BUG-0271-lo-extramuestral-no-puede-declarar-la-duracion-de-un-suceso-transitorio.md (la duración declarada)
  - bugs/BUG-0274-repro/repro.py
---

## Summary

`guided_intervention(date=..., evento_desde=..., evento_naturaleza=...,
evento_fuente=...)` devuelve un error cuando la fecha no cae en un episodio
de residuos por encima de `threshold`, aunque el analista haya declarado el
suceso con fecha, naturaleza y fuente:

    ❌ Error: 1796 (obs 82 de los residuos) no cae en ningún episodio detectado
    con |z| > 3. Los que hay: 1797. Si el suceso que buscas tiene el arranque
    por debajo del umbral, baja `threshold`.

La información extramuestral, que en el método es la que manda sobre dónde
empieza un suceso, no gobierna la entrada a la Llamada 2. Manda el tamaño del
residuo.

## Impact

Medio. No falsea números, pero obliga a rodear la herramienta:

- el analista baja `threshold` a mano hasta que la fecha «cae» en un episodio
  (a 1,5 en un caso real), con lo que entran en el análisis extremos que no
  tienen nada que ver con el suceso;
- un suceso cuya fecha de arranque no es extrema pero cuyos años siguientes
  sí lo son no entra ni bajando el umbral: los extremos forman episodios que
  no contienen la fecha declarada;
- un suceso documentado que el ruido del modelo absorbe (residuo pequeño) no
  se puede calibrar con la Llamada 2, que es justo la que dice qué forma
  admite el dato. Queda construirlo a ciegas con la Llamada 3.

Visto cuatro veces en tres series anuales de un mismo estudio (11 y 12 de
diciembre de 2026):

| serie | fecha declarada | residuo | qué salió |
|---|---|---|---|
| ingreso ordinario | 1787 | bajo el umbral; el extremo es 1788 | error; «los que hay: 1788» |
| ingreso sin un ramo | 1781 | z = 1,58 | error; se entró con `threshold=1.5` |
| consumo de un insumo | 1797, con duración declarada hasta 1803 | bajo el umbral | error con `threshold` 3 y con 2; los episodios eran 1798 y 1801–1803, dentro de la duración declarada |

## Reproduction

    python3 bugs/BUG-0274-repro/repro.py   # sale 1 mientras esté abierto

El fichero es sintético (`SYN_m03.inp`, el de BUG-0268): un paseo aleatorio
en logaritmos, 1714-1805, con un exceso en 1797-98 que el modelo no lleva. El
único residuo por encima de 3 es 1797. Declarar el suceso desde 1796 (un año
antes del extremo) o analizar 1798 (el segundo año del exceso) devuelve el
error.

## Root cause

`mcp_server.py`, Llamada 2: los episodios se forman sólo con los residuos
`|z| > threshold` (`ext`, `decide_episodios`) y la fecha se busca dentro de
ellos (`ep = next(...)`); si no está, `_err`. `evento_desde` y, donde exista,
la duración declarada no intervienen en ese paso: se leen después, para
elegir entre las configuraciones de un episodio que ya tuvo que existir.

## Fix

Propuesta (no aplicada):

- con el suceso declarado (`evento_desde` y `evento_fuente`), la Llamada 2
  no exige que la fecha sea extrema: toma como episodio el que toca el
  intervalo declarado y, si no hay ninguno, uno de un período en la fecha
  declarada;
- lo dice: «el residuo de la fecha declarada es z = …, por debajo del umbral:
  se analiza porque el suceso está declarado, no porque el dato lo pida»;
- sin suceso declarado, el error se queda como está.

Qué configuraciones construir cuando el arranque no es extremo toca las
reglas de BUG-0268 y BUG-0271: se decide con el analista antes de tocar el
código.

## Validation

`bugs/BUG-0274-repro/repro.py` sale 0 cuando las dos llamadas devuelven el
análisis de la fecha declarada en lugar del error.
