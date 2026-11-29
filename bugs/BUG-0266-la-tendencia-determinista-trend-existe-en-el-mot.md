---
id: BUG-0266
title: La tendencia determinista trend existe en el motor FUE pero ninguna herramienta MCP la ofrece, y compare_versions la rotula trend(?)
status: fixed
severity: medium
component: mcp-tools
found_in: 0.2.6
fixed_in: unreleased
reported: 2026-11-26
reporter: David / sesión Plata México — precio relativo NE/Londres 2026-11-26
tags:
  - trend
  - determinista
  - exposicion
references:
  - src/art/pipeline.py:597 (serializador: escribe `trend` como variable determinista sin fecha)
  - src/art/describe.py:1482-1486 (render: ξₜ^{t})
  - src/art/guion.py:1300 (SIN_FECHA = ("easter", "trend"))
  - src/art/mcp_server.py:9211-9216 (_spec_diff: (type, date) con date="?" para los deterministas sin fecha)
  - src/art/mcp_server.py (confirm_and_estimate expone `easter` pero no `trend`; las intervenciones solo pulse/impulse/step/ramp)
  - bugs/BUG-0097-el-efecto-easter-existe-en-el-motor-fue-pero-no-.md (el mismo patrón, para easter)
  - bugs/BUG-0266-repro/repro.py
---

## Summary

La tendencia determinista lineal `trend` está en el motor FUE y en todo art-python
—el serializador la escribe en el `.inp` (pipeline.py:597), la ecuación la
dibuja como ξₜ^{t} (describe.py:1486) y el guion la trata como determinista sin
fecha (guion.py:1300)— pero **ninguna herramienta MCP la ofrece**:
`confirm_and_estimate` tiene `easter` y no `trend`, `build_model` tampoco, y las
herramientas de intervención (`guided_intervention`, `suggest_intervention_form`)
solo construyen `pulse`, `impulse`, `step` y `ramp`. Para poner una tendencia
lineal el analista tiene que usar una `ramp` en la primera observación —con los
avisos de BUG-0182, pensados para rampas con fecha elegida sobre el dato— o
editar el `.inp` a mano. Y cuando la tendencia está en el modelo,
`compare_versions` la anuncia como `+trend(?)`, porque `_spec_diff` rellena con
"?" la fecha que un determinista sin fecha no tiene.

## Impact

Medio. (1) Exposición: en el carril guiado el asistente llegó a afirmar que ART
«no tiene una tendencia lineal como opción directa», que es cierto de las
herramientas y falso del motor; el analista tuvo que preguntarlo. Una pregunta
tan corriente como «¿es estacionario alrededor de una tendencia?» —la
alternativa del ADF/KPSS con tendencia, la de la paridad con deriva en un tipo
de cambio real— no tiene puerta. (2) La sustitución por `ramp` en la primera
observación da el MISMO modelo (medido abajo: ℓ, ω, φ y μ idénticos), pero sale
rotulada como intervención con fecha, arrastra el aviso de Zivot-Andrews de
BUG-0182 —que no aplica a una tendencia desde el origen— y en autónomo está
vetada. (3) Presentación: `trend(?)` en la línea de cambios de compare_versions;
el modelo se lee bien, solo el rótulo es defectuoso.

## Reproduction

Caso real (sesión Plata México, 2026-11-26): log del precio relativo Nueva
España / Londres en plata, anual 1730-1796 (n=67), AR(1) con media, d=0.

1. `guided_intervention(date="1730", form="ramp", n_omega=1, ...)` → m02:
   ramp ω=−0,5649 (0,1636), φ=0,7011 (0,0892), μ=628,6915, ℓ=−238,817.
2. Editar a mano `ramp 1730` → `trend` (única línea distinta) y estimar:
   resultado IDÉNTICO en todas las cifras, μ incluida (el origen de `trend` en
   fue es la primera observación, como la rampa).
3. `compare_versions(m02, m03)` → `**Cambios (A→B)**: +trend(?), −ramp(1730)`.

Los dos `.inp` están en `bugs/BUG-0266-repro/` (REL_ramp.inp, REL_trend.inp).

    python3 bugs/BUG-0266-repro/repro.py   # exits 1 while open

Comprueba (A) que ninguna puerta (confirm_and_estimate, build_model,
guided_intervention, suggest_intervention_form) ofrece `trend`; (B) que
compare_versions no la rotule `trend(?)`; y (C), que debe seguir valiendo, que
rampa en la primera observación y `trend` dan el mismo ℓ.

## Root cause

Exposición incompleta, como en BUG-0097 para `easter`: el término se añadió al
motor, al serializador, al render y al guion, pero no a la interfaz MCP. En
`_spec_diff` (mcp_server.py:9211-9216) la clave de una intervención es
`(type, date)` con `date="?"` por defecto, sin mirar `SIN_FECHA`.

## Fix

Propuesto: (1) un parámetro `trend: bool` en `confirm_and_estimate` (y
`build_model`), simétrico de `easter`: lo AÑADE sobre los deterministas
heredados con `base_pre_path` y no lo duplica si ya está; documentar que es el
término de la alternativa «estacionario alrededor de tendencia» y que, con d=0,
es la forma de contrastar esa alternativa en el nodo d. (2) En el nodo d, cuando
la tendencia explica mucho del nivel (`trend_r2`), ofrecer el ADF/KPSS con
tendencia y la ruta d=0 + `trend`. (3) `_spec_diff`: para los tipos de
`SIN_FECHA`, rotular sin paréntesis (`+trend`). (4) Si se mantiene la vía
`ramp` en la primera observación, que el aviso de BUG-0182 no salte cuando la
fecha es el inicio de la muestra.

## Validation

`bugs/BUG-0266-repro/repro.py` sale con 0. Test: confirm_and_estimate con
`trend=True` sobre REL_ramp.inp sin la rampa reproduce ℓ=−238,817 y
ω=−0,5649; compare_versions imprime `+trend` sin `(?)`.

## Resolution (2026-11-29)

Hechos (1), (3) y (4) de la propuesta; (2) queda para decisión de David.

1. `confirm_and_estimate(..., trend=True)`, simétrico de `easter`: en un modelo
   nuevo y con `base_pre_path` (se AÑADE a los deterministas heredados y no se
   duplica). Con d o D ≥ 1 se RECHAZA con la razón: una tendencia lineal
   diferenciada es una constante, la media de la serie diferenciada, y ahí la
   deriva se pide con `estimate_mu=True`. `build_model` no la lleva, como no
   lleva `easter`: es el atajo heurístico y no decide deterministas de
   calendario ni de tendencia. Las instrucciones del servidor dicen que existe
   y que no se sustituye por una rampa en la primera observación.
3. `_spec_diff` rotula los deterministas sin fecha (`SIN_FECHA`: `easter`,
   `trend`) sin paréntesis: `+trend`.
4. El aviso de la previsión (BUG-0182) cubre también `trend`, y cuando el
   término arranca en el inicio de la muestra (`trend`, o una rampa en la
   primera observación) no cita Zivot-Andrews: no hay fecha elegida sobre el
   dato. Lo de la previsión —la pendiente se hereda sin caducidad y la banda no
   la recoge— se sigue diciendo.

No se hace, (2): ofrecer en el nodo d la ruta «d=0 + `trend`» con el ADF/KPSS
con tendencia cuando `trend_r2` es alto. **Decisión de David (29-nov-2026):
no.** La tendencia determinista es un instrumento avanzado, no es estándar en
Box y Jenkins ni en la escuela, y art no la ofrece salvo que el analista la
busque expresamente. Queda como está: existe (`trend=True`) y no se propone.

Medido: `trend=True` sobre la serie del parte, AR(1) con media y d=0, da
ℓ=−238,817 y ω=−0,5649, lo mismo que la rampa en 1730.
Tests: `tests/test_bug_0266_trend.py`.

