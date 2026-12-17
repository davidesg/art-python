---
id: BUG-0271
title: Lo extramuestral no puede declarar la DURACIÓN de un suceso transitorio, y la Llamada 2 fija siempre la configuración transitoria más corta aunque quede fuera de banda
status: fixed
severity: medium
component: interventions
found_in: 0.2.6
fixed_in: unreleased
reported: 2026-12-11
reporter: David / sesión Plata México — ingresos núcleo de Nueva España (ACT) 1714-1805, 2026-12-11
tags:
  - extramuestral
  - configuraciones
references:
  - src/art/configuracion.py:479-510 (fijado_por_lo_extramuestral: «la más corta cuya lectura de ganancia coincide con lo declarado»)
  - src/art/mcp_server.py (guided_intervention: evento_desde, evento_naturaleza, evento_fuente; no hay evento_hasta)
  - bugs/BUG-0268-la-escalera-recomienda-el-escal-n-1a-que-falla-t.md (el arreglo que introdujo «la más corta transitoria»)
  - bugs/BUG-0271-repro/repro.py
---

## Summary

`guided_intervention` acepta de fuera de la muestra la fecha de arranque
(`evento_desde`) y la naturaleza (`permanente` / `transitorio` /
`recuperacion_parcial`), pero no la **duración**. Declarado transitorio, el
arreglo de BUG-0268 elige «la más corta cuya lectura de ganancia coincide»,
es decir `fecha×2`: un exceso de UN período. Cuando el analista sabe que el
exceso duró dos períodos, no tiene cómo decirlo: escribirlo en `evento_fuente`
no cambia nada. La Llamada 2 fija entonces `1/1743×2` aunque esté **fuera de la
banda de AIC** (Δ = 3,5) y deje un **vecino anómalo** después, mientras la
configuración que dicen a la vez el dato y las cuentas (`1/1743×3`, mejor AIC,
sin vecino) queda como «el dato no identifica».

## Impact

Medio en guiado (el analista lo ve y construye `×3` a mano, con el falso aviso
de BUG-0267 D de propina); alto en autónomo, que construiría `×2` —un suceso de
un año cuando duró dos— y luego intervendría 1744 como un anómalo aparte.

## Reproduction

ACT (ingresos de alcabalas, pulques y almojarifazgos, Nueva España), m02 =
ARIMA(0,1,0) en log con impulso en 1726. Las alcabalas de la caja de México
dan 0,43 / 1,77 / 0,85 / ≈0,5 millones en 1742-45: exceso en 1743 y 1744.

```
guided_intervention(inp_path=ACT_m02.inp, date="1743", umbral_activo=0.5,
    evento_desde="1743", evento_naturaleza="transitorio",
    evento_fuente="... exceso de dos años, 1743-44, que revierte en 1745 ...")
```

Configuraciones: 1743×3 (ΔAIC 0, sin vecino), ×4 (+0,54), ×7 (+0,66), ×5
(+1,41); fuera de banda ×6 (+2,99), ×2 (+3,50, vecino después), ×1 (+9,31).
Salida: «La fecha declarada fija la configuración en **1/1743×2**».

`python3 bugs/BUG-0271-repro/repro.py` sale con 1 mientras esté abierto: pide
un `evento_hasta="1744"` que fije `1/1743×3`.

## Root cause

`fijado_por_lo_extramuestral` (configuracion.py:479) sólo conoce el arranque y
la naturaleza; la longitud la decide la regla «la más corta». Falta un
argumento de duración (p. ej. `evento_hasta`: último período alterado en el
nivel ⇒ N = hasta − desde + 2 escalones para transitorio) y, sin él, que la
regla prefiera entre las transitorias de la fecha la que está en banda y sin
vecino anómalo antes que la más corta.

## Fix

- `InfoExtramuestral.hasta` y el argumento `evento_hasta` en
  `guided_intervention` e `incident_configurations`: el ÚLTIMO período
  alterado en el nivel. Valida que haya `desde` y que `hasta` no sea anterior.
- `ConjuntoCandidatos.n_escalones_declarado` cuenta la duración con la
  frecuencia de la serie (L períodos de `desde` a `hasta`): transitorio o
  recuperación parcial, L + 1 escalones (con la vuelta); permanente, L.
  `fijado_por_lo_extramuestral` toma en la fecha la configuración de esa
  longitud, antes que la regla por naturaleza.
- Sin duración, entre las configuraciones TRANSITORIAS de la fecha se prefiere
  la que el dato deja en banda, luego la que no deja vecino anómalo, y sólo
  después la más corta. Para lo permanente la regla de BUG-0268 no cambia.
- Si la duración declarada no tiene configuración construida, la Llamada 2 lo
  dice y remite a `umbral_activo` o a la Llamada 3 con `n_omega`.
- El veredicto y la «Siguiente llamada» de la Llamada 2 usan la configuración
  que fija lo extramuestral (`conj.referencia`), no la de mejor AIC.

## Validation

`bugs/BUG-0271-repro/repro.py` sale con 0 (fija `1/1743×3`).
Tests: `tests/test_bug_0271_duracion_extramuestral.py`.
