---
id: BUG-0269
title: Las figuras de los nodos (Box-Cox, serie a d, identificación) se escriben en el temporal compartido y el guion no las referencia; ninguna herramienta vuelve a dibujar la figura de una versión del guion
status: fixed
severity: medium
component: mcp-tools
found_in: 0.2.6
fixed_in: unreleased
reported: 2026-11-29
reporter: David / sesión Plata México — relativo NE/Madrid, 2026-11-29
tags:
  - figuras
  - guion
  - render
references:
  - src/art/mcp_server.py:1887 (_show_fig: las figuras van a ART_FIG_DIR o al temporal del sistema)
  - src/art/mcp_server.py:7375-7392 (record_version: SOLO las versiones con modelo guardan su figura en figs/)
  - src/art/mcp_server.py (guion_evidencia: «v<N> es un nodo de DECISIÓN, no un modelo»)
  - src/art/guion.py:181 (figure_path existe en toda entrada, también en los nodos, y en los nodos queda en None)
  - bugs/BUG-0082 (ART_FIG_DIR, temporal compartido)
  - bugs/BUG-0269-repro/repro.py
---

## Summary

Las figuras de los NODOS de identificación —el Box-Cox, la serie transformada a
un d, la identificación ACF/PACF, la Llamada 2 de intervención— se escriben en el
temporal del sistema (`/tmp/art_*.png`, o `ART_FIG_DIR`) y el guion no las
referencia: la entrada del nodo lleva `figure_path = None`. Las de los MODELOS sí
se copian a `figs/` junto al guion y `guion_evidencia` las devuelve; pero
`guion_evidencia` rechaza una versión de nodo («es un nodo de DECISIÓN, no un
modelo») y no hay otra herramienta que vuelva a dibujar la figura de un nodo.
Resultado: la evidencia gráfica sobre la que el analista decidió λ, d o los
órdenes no queda con el guion y no se puede pedir de nuevo.

## Impact

Medio. En la sesión (relativo NE/Madrid, carril guiado) el analista pidió ver otra
vez el gráfico de la serie a d=1 que ART había producido. No había puerta: el
asistente tuvo que leer `/tmp/art_identification_<huella>.png` a mano, copiarlo a
la carpeta del análisis y abrirlo con el sistema; antes había dibujado una figura
propia con matplotlib, que no era la de ART. El guion, que es el registro
reproducible del análisis, pierde la evidencia de los nodos de especificación
justo donde más se discute (λ contra el estadístico, d contra ADF/KPSS, empates
de órdenes). Y como `/tmp` se limpia, y la misma huella se reutiliza (BUG-0122),
la figura puede no existir ya cuando se pide.

## Reproduction

Fixture: `bugs/BUG-0269-repro/REL_NE_MAD.inp` (log del relativo NE/Madrid en
plata, anual 1730-1796, sólo datos).

1. `guided_identification(inp, domain="ratio", guion_path=g)` y
   `guided_identification(inp, lam=0, domain="ratio", guion_path=g)`.
2. La salida dice «Figura: `/tmp/art_series_d0_<huella>.png`»; en `g` las
   entradas de nodo (dominio, lambda, d) tienen `figure_path: null`.
3. `guion_evidencia(g, version=<nodo lambda>)` → error; no hay otra herramienta.

    python3 bugs/BUG-0269-repro/repro.py   # exits 1 while open

## Root cause

`record_version` sólo copia a `figs/` la figura de las entradas con modelo
(mcp_server.py:7375-7392); `guion_node` y las llamadas guiadas que cierran un
nodo no pasan la figura al guion. `guion_evidencia` se diseñó para la evidencia
de un MODELO (ecuación desde el `.out`, diagnosis, residuos) y no tiene rama
para un nodo.

## Fix

Propuesto: (1) cuando una llamada con `guion_path` muestra la figura de un nodo
(Box-Cox, serie a d, identificación, Llamada 2), copiarla a `figs/` con la
versión del nodo y rellenar `figure_path`, igual que con los modelos; (2) que
`guion_evidencia` acepte versiones de nodo y devuelva su figura y su evidencia
(lo decidido, la razón, los estadísticos), regenerándola desde el `.inp` y la
especificación del nodo (λ, d, D, pre_path) si falta, y avisando; (3) en el
guiado, la figura del nodo debería quedar junto a la serie, no sólo en el
temporal (BUG-0082 ya movió la suite fuera de él; la salida real sigue ahí).

## Validation

`bugs/BUG-0269-repro/repro.py` sale con 0: la entrada del nodo lambda tiene
`figure_path` bajo `figs/`, y `guion_evidencia` sobre esa versión devuelve la
imagen. Test: tras borrar `/tmp/art_*.png`, `guion_evidencia` regenera la figura
de un nodo d a partir del `.inp`.

## Resolution (2026-11-29)

Hecho (1) y (2) de la propuesta; (3) no.

1. `guided_identification`, con `guion_path`, copia a `figs/` la figura de cada
   paso y la ata al nodo que ese paso deja pendiente (`_figura_al_nodo`):
   Box-Cox → `lambda`; serie a d=0 → `d`; serie a d y, si la hay, la del
   contraste estacional → `estacionalidad`; ACF/PACF → `ordenes`. La entrada
   lleva `figure_path` (la primera), `node["figuras"]` (todas, en orden) y
   `node["figura_spec"]` (paso, `.inp`, λ, d, D, `.pre` base): lo necesario
   para rehacerla. El nombre es `<serie>_n<versión>_<nodo>__<huella>.png`, con
   la misma huella que la copia del temporal (BUG-0119). El nodo `dominio` no
   tiene figura: su paso no dibuja ninguna.
2. `guion_evidencia(guion, version=<nodo>)` ya no rechaza un nodo: devuelve lo
   decidido, la propuesta, la evidencia, la razón y la figura guardada; si el
   fichero no está, la rehace desde el `.inp` con `figura_spec` y lo dice (es
   la misma imagen, byte a byte, en el test). Un nodo escrito con `guion_node`
   o con un art anterior no tiene figura, y lo dice. Sin modelos y sin
   `version`, el error lista los nodos que se pueden pedir. El guion en HTML
   enseña la figura dentro del nodo.
3. No se cambia dónde escribe art cuando NO hay guion: sigue en `ART_FIG_DIR` o
   el temporal (BUG-0082). Con guion, que es el caso del parte, la figura ya
   queda junto a él.

Fuera de este arreglo: la Llamada 2 de `guided_intervention` no escribe nodo
(el nodo `intervenciones` nace al construir, y el modelo que le sigue guarda su
diagnosis), así que su figura de configuraciones sigue sin registro. El repro
decía «nodo de DECISIÓN» para (B) y el mensaje real, sin modelos en el guion,
era «el guion no tiene ningún modelo todavía»: los dos casos quedan cubiertos.

Tests: `tests/test_bug_0269_figuras_de_los_nodos.py`,
`tests/test_guion_evidencia.py::test_un_nodo_de_decision_da_su_evidencia`.
