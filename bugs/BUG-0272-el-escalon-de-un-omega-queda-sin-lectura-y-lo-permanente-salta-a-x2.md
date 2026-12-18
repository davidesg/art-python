---
id: BUG-0272
title: El escalón de un solo ω queda sin lectura de ganancia en la Llamada 2, y declarado PERMANENTE se salta y se fija fecha×2
status: open
severity: medium
component: interventions
found_in: 0.2.6
fixed_in:
reported: 2026-12-11
reporter: David / sesión de análisis de una serie anual de ingresos, 2026-12-11
tags:
  - extramuestral
  - configuraciones
references:
  - src/art/interventions.py:600-622 (test_intervention: el Wald de ω(1) sólo si k > 1)
  - src/art/configuracion.py:260 (Candidato.transitorio: None sin wald_p)
  - src/art/configuracion.py:571-572 (fijado_por_lo_extramuestral, permanente: sólo c.transitorio is False)
  - src/art/configuracion.py:902-906 (la frase de la Llamada 2, de BUG-0271)
  - bugs/BUG-0268-la-escalera-recomienda-el-escal-n-1a-que-falla-t.md
  - bugs/BUG-0272-repro/repro.py
---

## Summary

En la tabla de configuraciones de la Llamada 2 (`incident_configurations`), el
escalón de un solo ω (`fecha×1`) sale sin error típico, sin IC y sin lectura
(«—»): `test_intervention` sólo calcula el Wald de la ganancia cuando hay más
de un ω. Pero un escalón simple es PERMANENTE por construcción —su ganancia es
el propio ω₀ y su Wald es la t² de ω₀—. Declarado el suceso `permanente`,
`fijado_por_lo_extramuestral` sólo acepta las configuraciones con lectura
`transitorio is False`, descarta `×1` por no tener lectura y fija `×2`. La
regla escrita de BUG-0268 («la más corta cuya lectura de ganancia coincide con
lo declarado») diría `×1`.

Segundo defecto, del arreglo de BUG-0271: la frase que justifica la elección
dice, también para lo PERMANENTE, «de ellas la que el dato deja en banda y sin
vecino anómalo antes que la más corta». Esa ordenación sólo se aplica a lo
transitorio (configuracion.py:583); en lo permanente la regla sigue siendo la
más corta. La frase describe mal lo que hace el código.

## Impact

Medio. En guiado el analista ve la tabla y puede construir `×1` a mano; la
ganancia apenas cambia (+26,9 frente a +28,9), pero `×2` añade un ω que el
dato no pide (ΔAIC +1,84) y que la propia Llamada 3 declara «prescindible»
(ω₀ t = 1,7, ω₁ t = −0,4). En autónomo se construiría `×2` sin más. Y la
frase de la Llamada 2 justifica la elección con un criterio que no se aplicó.

## Reproduction

El caso se vio en una serie anual de ingresos, 1714-1805 (ARIMA(0,1,1) en log
con media), con un suceso permanente declarado en 1781. El repro usa una
serie SINTÉTICA con esa estructura (`SYN_m00.inp`: paseo aleatorio en log con
deriva, subida del 27 % en 1781 y del 14 % en 1782).

```
guided_intervention(inp_path=SYN_m00.inp, date="1781", threshold=1.5,
    evento_desde="1781", evento_naturaleza="permanente", evento_fuente="...")
```

| configuración | AIC | ΔAIC | ω(1) | SE | IC 95% | vecino | lectura |
|---|---|---|---|---|---|---|---|
| 1/1781×1 | 705.30 | +0.00 | +31.0114 | — | — | — | — |
| 1/1781×2 | 705.71 | +0.42 | +43.1077 | 14.721 | [+14.255, +71.960] | — | PERMANENTE |

Salida: «La fecha declarada fija la configuración en **1/1781×2** (en esa
fecha, la que es **permanente**, como se declaró, y de ellas la que el dato
deja en banda y sin vecino anómalo antes que la más corta)». En el caso
original la tabla era la misma (×1 con ΔAIC 0 y sin lectura, ×2 a +1,84 y
PERMANENTE), y el escalón simple construido a mano daba t = 2,44.

`python3 bugs/BUG-0272-repro/repro.py` sale con 1 mientras esté abierto: pide
que la fila `×1` se lea PERMANENTE y que se fije `1/1781×1`.

## Root cause

`test_intervention` (interventions.py:616) calcula `se_om1`, `wald_stat` y
`wald_p` sólo si `k > 1`, con razón para su uso original (el Wald contrasta la
ganancia NULA de un escalón con vuelta; con un ω no hay vuelta que contrastar,
BUG-0157). En las configuraciones de la Llamada 2, `Candidato.transitorio`
(configuracion.py:260) depende de `wald_p`, así que el escalón simple queda en
`None` y la regla por naturaleza lo excluye.

## Fix

Propuesto:
- En `evalua_configuraciones`, para `n_escalones == 1`, tomar el SE de ω₀ de
  la covarianza del ajuste y el Wald como t² (no tocar `test_intervention`,
  cuyo `None` para k < 2 usan la reducción a impulso y otros sitios). Lectura:
  PERMANENTE si se rechaza ω₀ = 0; si no, «no deja efecto medible» (lo que ya
  dice `en_palabras`), que no es «transitorio» y no debe contar como tal para
  BUG-0268 (`puede_expresar_una_vuelta` ya lo excluye).
- La frase de la Llamada 2: la cláusula de banda y vecino sólo cuando la
  naturaleza declarada es `transitorio`.

## Validation

`bugs/BUG-0272-repro/repro.py` debe salir con 0. Test nuevo que cubra la fila
`×1` (SE, IC, lectura) y la elección con `permanente`, y que la frase no
mencione banda y vecino para lo permanente.

## Addendum (2026-12-11) — related manifestations, same session (TRI, tributos de indios 1714-1805)

1. **Declared duration does not govern when the mechanism does not build it.** m00 (random walk), date 1738,
   evento desde 1738 hasta 1739 transitorio: with the default `umbral_activo` only 1738×1 is built, and the output
   says both «La fecha declarada fija la configuración en 1/1738×1» and «La duración declarada pide 3
   escalones … no construyó esa configuración». The verdict should not fix ×1 against the declared duration; it
   should build the declared ×3 (it did with `umbral_activo=0.8`: ×3 the only one in band, transitory).
2. **Call 2 standard errors and AIC differ from the model built in Call 3, and the reading flips.** On
   m02 (= m00 + impulse 1738×2), date 1742, `umbral_activo=0.8`: Call 2 gives 1742×4 ω(1) +63.5585, SE 34.611,
   IC [-4.3, +131.4] → «transitorio», AIC 785.12; 1742×1 AIC 791.50. Built on the same m02.pre in Call 3:
   ω(1) +63.5585 (identical), Wald χ² 4.899 → SE ≈ 28.7, p 0.027 → **PERMANENTE**, AIC 755.19; 1742×1 AIC 766.66.
   Point gains agree, the SE and the AIC do not, and the permanent/transitory reading the Call 2 reports is
   not the one of the model it recommends.
3. **"camino del NIVEL" labels.** For a step with gain not different from zero (m01, 1738×3, Wald p 0.90) it
   prints «→ el nivel se queda desplazado (PERMANENTE)». For an impulse it prints the cumulative sum of ω's
   (-72.5, -126.1, -126.1, …) instead of the level effect (-72.5, -53.6, 0).

