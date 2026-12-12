---
id: BUG-0268
title: La escalera recomienda el escalón (1a) que falla Treadway frente al impulso que lo pasa cuando ningún peldaño es adecuado por falta de ARMA
status: open
severity: high
component: interventions
found_in: 0.2.6
fixed_in: unreleased
reported: 2026-11-27
reporter: David / sesión Plata México — producción de plata 1730-1796, 2026-11-27
tags:
  - escalera
  - treadway
  - regresion
references:
  - src/art/escalera.py:69-99 (lectura_escalar: la firma se lee sólo sobre los EXTREMOS; un vecino bajo el umbral no cuenta)
  - src/art/escalera.py:430-470 (razones para subir y la cascada de `recomendado`: si ningún peldaño se sostiene, vuelve a `mejor_simple`)
  - bugs/BUG-0086-la-escalera-de-ockham-arbitra-entre-step-e-impulse-por-aic.md (el arreglo que sustituyó el AIC por la firma)
  - bugs/BUG-0089-la-regla-de-treadway-es-exacta-antes-del-arma-y-conservadora-despues.md
  - bugs/BUG-0157 (vuelta diferida y ganancia neta)
  - src/art/configuracion.py:767-770 y 857-860 (fijado_por_lo_extramuestral: la configuración se fija por la FECHA declarada, sin mirar la NATURALEZA)
  - bugs/BUG-0268-repro/repro.py (tercera parte, 2026-12-11: SYN_m03.inp, fixture sintético con la estructura del caso; suceso de 1797-98 declarado transitorio)
---

## Summary

Cuando NINGÚN peldaño de la escalera de Ockham es adecuado —porque al modelo le
falta estructura ARMA que no tiene que ver con el suceso—, la escalera recomienda
la lectura escalar que da la firma del residuo (`1a`, escalón permanente) aunque
ese peldaño **falla Treadway** (deja un vecino anómalo) y el otro peldaño escalar
(`1b`, impulso) **lo pasa**, y aunque el contraste de ganancia del peldaño 2 dice
que el efecto es **transitorio**. La salida se contradice dentro de sí misma:
lista el vecino anómalo de `1a` como razón para subir, declara transitorio el
peldaño 2, y aun así cierra con «se recomienda `1a`» y una llamada de
construcción con forma de escalón doble.

## Impact

Alto en el carril guiado y crítico en el autónomo, que sigue la recomendación.
Una caída de un año (−41 % y +25 % al siguiente) sale rotulada como escalón
PERMANENTE de −41 %: el signo de lo que se afirma sobre el suceso cambia. En la
sesión (producción de plata de Nueva España, 1730-1796) el mismo suceso, sobre
la muestra 1701-1810 con un MA(1), se había especificado como 1739×2 con
ganancia nula y reducido a impulso; en la ventana corta, donde el paseo
aleatorio no deja ruido blanco por otra razón, la escalera da la lectura
contraria. Que el veredicto dependa de una inadecuación ajena al suceso es lo
que no debe pasar.

**Por qué es una regresión.** Antes de BUG-0086 la escalera arbitraba `1a`/`1b`
por AIC y aquí habría elegido `1b` (AIC 501,13 frente a 505,29). BUG-0086
sustituyó, con razón, el AIC por la firma del residuo; pero la firma se lee sólo
sobre los EXTREMOS del episodio (`lectura_escalar`, escalera.py:93: «un vecino
por debajo del umbral de extremo no cuenta») y la cascada de `recomendado`
(escalera.py:~462) vuelve a esa lectura cuando ni el peldaño simple ni el 2 se
sostienen, sin mirar el Treadway de cada peldaño ni la ganancia del 2. El
diseño confía en que un vecino bajo el umbral haga subir al peldaño 2
(BUG-0083); pero si el 2 tampoco «se sostiene» —por la Q global, no por el
suceso— la subida se pierde y queda la firma.

## Reproduction

Fixture: `bugs/BUG-0268-repro/AGPROD_rw_1730-1796.inp` (log producción de plata
de Nueva España, anual 1730-1796, n=67, ARIMA(0,1,0) sin intervención; Q(9)
p<0,0001 por ACF −0,37 en el retardo 1 y ~+0,3 en 4 y 8; extremo 1739 z=−3,44,
vecino 1740 por debajo del umbral).

`guided_intervention(inp_path=…, date="1739", escalera=True)`:

    1a  escalón   AIC 505,29   vecino anómalo: después (1740, z=+2,11)  adecuado ✗
    1b  impulso   AIC 501,13   vecino anómalo: ninguno                  adecuado ✗
    2   1739×2    AIC 501,93   ω(1) p=0,272 → TRANSITORIO               adecuado ✗
    «Se lee `1a`» … «…y aun así se recomienda `1a`»

    python3 bugs/BUG-0268-repro/repro.py   # exits 1 while open

### Segunda manifestación (misma familia): la información extramuestral elige por fecha e ignora la naturaleza

Sobre el mismo fixture, `guided_intervention(date="1739", evento_desde="1739",
evento_naturaleza="transitorio", evento_fuente=...)` (Llamada 2, sin escalera)
dice en la misma salida:

    La fecha declarada fija la configuración en **1/1739×1**.            ← un escalón
    Forma — … `1/1739×2` … el nivel vuelve a la línea base … TRANSITORIO ← el veredicto
    El dato no identifica, pero la información extramuestral sí:
      **un escalón en el nivel** a partir de **1/1739**.                  ← la línea final

El analista declaró TRANSITORIO y la herramienta, por haber recibido la fecha,
le devuelve como identificada por lo extramuestral la configuración 1/1739×1:
un escalón permanente, que además está FUERA de banda (ΔAIC 3,36) y deja un
vecino anómalo. `fijado_por_lo_extramuestral` busca la configuración que
arranca en `evento_desde` y toma la primera, sin filtrar por
`evento_naturaleza`; y la línea final la presenta como la forma identificada.
Es la misma falla que arriba: una lectura (aquí, la fecha) gana a la evidencia
que la contradice (la naturaleza declarada, el contraste de ganancia, la banda,
Treadway).

## Root cause

(1) `lectura_escalar` decide la firma sólo con los extremos; un vecino
compensador por debajo del umbral (aquí 1740, +1,8σ en el modelo base) no
cuenta, así que un impulso de nivel cuya vuelta queda bajo el umbral se lee
como escalón. (2) La cascada de `recomendado` usa `mejor_simple` como último
recurso sin comprobar su Treadway frente al del otro peldaño escalar, ni la
lectura de ganancia del peldaño 2. (3) «Se sostiene» mezcla la adecuación global
del modelo (Q, JB) con la del suceso (Treadway en la fecha y vecinos): una Q que
falla por ARMA ausente descalifica todos los peldaños por igual.

## Fix

Propuesto: (a) separar la adecuación del suceso (Treadway, residuo en la fecha)
de la del modelo (Q, JB); para elegir forma cuenta la primera, y la segunda se
informa como «falta ARMA: identifica sobre el modelo con la intervención»;
(b) en la cascada, entre los peldaños escalares preferir el que pasa Treadway;
si el peldaño 2 dice transitorio, la lectura escalar coherente es `1b`, y la
forma reducida del 2 es exactamente `1b`; (c) en `lectura_escalar`, cuando hay
un vecino de signo opuesto por encima de `umbral_activo` que compensa una parte
material del extremo, leer `1b` o marcar la lectura como ambigua.

(d) en `configuracion.py`, `fijado_por_lo_extramuestral` debe filtrar por
`evento_naturaleza` (transitorio ⇒ configuraciones con ganancia no distinta de
cero, o la forma de impulso), no sólo por la fecha, y no fijar una
configuración fuera de banda sin decirlo.

## Validation

`bugs/BUG-0268-repro/repro.py` sale con 0 (comprueba las dos manifestaciones). El caso de BUG-0086 (FOOD_UEM
12/2004, escalón permanente) debe seguir recomendando `1a`. Test de simulación:
con d=1 y ARMA omitido, un impulso de nivel con vuelta bajo el umbral se
recomienda `1b`; un escalón, `1a`.

## Resolution (2026-11-29): (b) and (d)

Hechos (b) y (d), que quitan las dos manifestaciones del parte: el repro sale
con 0 y el parte se cierra. (a) se hizo después, con estudio y decisión de David; (c) se decidió no
hacerlo (abajo).

(b) `escalera_de_ockham`, en la rama en que NINGÚN peldaño se sostiene y se
vuelve al escalar: si el peldaño que lee la firma del residuo falla Treadway
(no absorbe su fecha o deja un vecino anómalo) y el otro escalar la pasa, se
recomienda el otro, salvo que el contraste de ganancia del peldaño 2 diga lo
contrario de lo que ese otro afirma (PERMANENTE frente a `1b`, TRANSITORIO
frente a `1a`). La salida lo dice («Entre los dos escalares se recomienda `1b`,
no el que lee la firma: …») y sigue diciendo que ninguna forma resuelve el
suceso. `Escalera.cambio_por_treadway` lleva la razón. No se toca
`lectura_escalar` ni cuándo se sube: con un peldaño que se sostiene, o con los
dos escalares pasando Treadway, la recomendación es la de antes (el caso de
BUG-0086, FOOD_UEM 12/2004, sigue en `1a`: `tests/test_bug_0086_…` pasa).

(d) `ConjuntoCandidatos.fijado_por_lo_extramuestral`: la fecha fija el
arranque, y DENTRO de la fecha elige la naturaleza declarada: la configuración
más corta cuya lectura de ganancia coincide (transitorio ⇒ con vuelta
expresable y ganancia no distinta de cero; permanente ⇒ ganancia distinta de
cero). Sin naturaleza, o si ninguna coincide, queda la primera, como antes, y
la discrepancia la dice `concuerda_con_lo_extramuestral`. Si la fijada está
fuera de la banda de AIC, se dice (`lo_fijado_esta_fuera_de_banda`).

En el fixture: la escalera recomienda `1b` (antes `1a`) y la Llamada 2 con
«transitorio» fija `1/1739×2` (antes `1/1739×1`).

(a), hecho después (decisión de David, 29-nov-2026, sobre un estudio con 4.983
sucesos simulados de verdad conocida y 53 episodios reales). Un peldaño «se
sostiene» si resuelve el SUCESO: absorbe su fecha y no deja vecino anómalo. Q
y JB son del MODELO: se informan aparte (`Escalera.falta_estructura`, «El
suceso y el modelo, por separado») y no descalifican una forma ni son razón
para subir; «Inadecuación» sale de `razones_para_subir`. Y la reducción: si el
peldaño 2 son dos escalones en la fecha del suceso, su ganancia no se
distingue de cero y `1b` resuelve el suceso, se recomienda `1b`
(`Escalera.reduccion`), que es la misma forma con un parámetro menos. En la
simulación la forma correcta pasa del 63,8 % al 77,4 % y la lectura contraria
(permanente por transitorio o al revés) no cambia (11,8 % y 11,9 %); en los
casos reales cambia la recomendación de 8 episodios de 53.

Decidido NO hacer: (c) que `lectura_escalar` cuente un vecino compensador por
debajo del umbral de extremo (la reducción cubre su caso), y cambiar el
sentido de la búsqueda de forma al de las tesis, de lo general a lo específico
(no mejora la lectura, pierde 8-10 puntos en el escalón limpio y mueve 26 de
53 casos reales).

Tests: `tests/test_bug_0268_escalera_treadway.py`,
`tests/test_bug_0268_a_suceso_y_modelo.py`.

## Nuevo caso (2026-12-11, ORDINCOME2 1714-1805, sesión Plata México)

Modelo m03 = ARIMA(0,1,0) en log con escalón en 1781 e impulso en 1787.
`guided_intervention(date="1797", threshold=2.5, evento_desde="1797",
evento_naturaleza="transitorio", evento_fuente=<bulas y novenos anómalos
1797-98>)` con el `umbral_activo` por defecto (1σ): el mecanismo solo
construye `1/1797×1` y «la fecha declarada fija la configuración en
**1/1797×1**», un escalón permanente, sin decir que contradice lo declarado.
El escalón deja 1799 en −2,4σ. Con `umbral_activo=0.5` aparecen 28
configuraciones y lo extramuestral fija `1/1797×3`, transitorio, que
concuerda con el contraste de ganancia (Wald p=0,38) y se reduce a impulsos en
1797-98. Es la segunda manifestación del bug: cuando lo declarado es
transitorio y el conjunto de configuraciones no tiene ninguna transitoria, la
Llamada 2 debería decirlo y proponer bajar el umbral, no fijar un escalón.

