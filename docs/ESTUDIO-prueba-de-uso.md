# Estudio: la prueba de uso de atsw en las máquinas de GitHub

19-dic-2026, después de publicar atsw 2.2.0. **Decidido** por el analista el
mismo día (§6): el job «Uso» es **posterior a la publicación**, y su objetivo
es verificar que la suite es usable **en la totalidad de sus componentes**.
Implementado en `atsw-suite/preflight/uso.py` y en los jobs `uso` y
`uso-musl` de `preflight-atsw.yml`, que corren con `origen = pypi`.

> **Desde atsw 2.2.2 (22-dic-2026)** `uso.py` y `pruebas.py` son el paquete
> `atsw.check`, la orden `atsw-check` que corre cualquier usuario: `use.py` es
> la prueba de uso, e `install.py` con `reference.py` lo que era `pruebas.py`.
> El preflight los llama como `atsw-check --ci --only-use` y
> `atsw-check --ci --no-use --wheels wh`. Los datos están en
> `atsw-suite/src/atsw/check/data`. Lo que sigue describe el diseño con los
> nombres de entonces.

## 1. Lo que hay y lo que falta

El preflight (`docs/PUBLISHING.md` §4, pasos 3, 5 y 6) instala atsw en limpio
en cada sistema y Python, y `atsw-suite/preflight/pruebas.py` comprueba la
procedencia, los motores C, los asistentes y el funcionamiento. Pero
`pruebas.py` llama a las herramientas **como funciones de Python, en su propio
proceso** (`fn(M.estimate)(...)`). Así no ve lo que ve un cliente MCP:

- que cada servidor **arranca** con el comando que registra `atsw-mcp` y
  contesta al `initialize` y al `list_tools` por stdio;
- que los **argumentos** viajan en JSON y se validan con el esquema de cada
  herramienta, como los manda el cliente;
- lo que **devuelve** cada una por el protocolo: texto, figuras (`image`) y
  errores;
- que los **ficheros** pasan de un servidor a otro, cada uno en su proceso:
  el `.pre` de art a mtram y sima, el informe de fuf a janus.

Tampoco prueba las condiciones de un usuario: rutas con espacios y acentos,
ficheros escritos a mano con finales CRLF, un equipo sin compiladores.

## 2. La propuesta

Un job nuevo en `preflight-atsw.yml`, **«Uso»**, con `origen = pypi` y
también con `repos`. Corre un script nuevo, `atsw-suite/preflight/uso.py`, que
hace de cliente MCP con el paquete `mcp`, que ya viene con atsw. Lee la
configuración de `atsw-mcp --print-config`, arranca cada servidor por stdio y
recorre un análisis de principio a fin llamando a las herramientas por el
protocolo. Es determinista y no usa ningún modelo de lenguaje, así que puede
**exigirse** en cada publicación, como `pruebas.py`.

### 2.1 El recorrido

Con los datos de `atsw-suite/preflight/data` (los precios de la harina de
Tiao y Tsay, tres ciudades), en una carpeta `Mis datos/José/`:

| asistente | pasos | qué se comprueba, además de que no hay error |
|---|---|---|
| **art** | `load_data` ×2 → `confirm_and_estimate` ×2 (con guion) → `formal_tests` → `generate_forecast` → `export_guion` | escribe los `.out` y `.pre`; `confirm_and_estimate` devuelve una figura; el guion se exporta a HTML |
| **fuf** (`fuf-py`, fuera del MCP) | la entrada que escribió `generate_forecast` | escribe el `.out` con el FORECAST REPORT |
| **mtram** | `load_pre` de los `.pre` de art → `identify_link` → `set_network` → `estimate` → `diagnose` → `forecast` → `evaluate` (CSV) | reestima los `.pre` de art; `identify_link` trae su figura; `evaluate` escribe el CSV de la evaluación |
| **sima** | `load_pre` (ruta U, carril guiado, propósito de previsión) → `run_gate` → `identify_cross` → `estimate` → `check_residuals` → `evaluate` → `adopt` → `hand_over` | la puerta pasa (`GATE: PASSED`); `estimate` y `check_residuals` traen sus cuatro figuras; N5 nombra la vara |
| **sima, el VEC** | `load_example("lutkepohl_e1")` → `run_gate` → `prepare_vec` → `rank_test` → `estimate_vec` | lo mismo que ya hace `pruebas.py`, pero por el protocolo |
| **janus** | `case_protocol` → `forecast_report` del informe de fuf → `compare_forecasts` de dos evaluaciones | lee el FORECAST REPORT de fuf; el veredicto de la comparación |

Se comprueba **el contenido, no solo el indicador de error**. El spike del §3
lo enseñó: hay herramientas que contestan con un texto de error sin marcar
`isError`.

### 2.2 Las condiciones de usuario

- **Rutas**: todo en `Mis datos/José/`. En Windows, además, `TEMP` y `TMP`
  apuntan a una carpeta con acentos.
- **Finales de línea**: el CSV y los `.pre` se pasan a CRLF, como si los
  hubiera guardado el Bloc de notas. La cadena se corre con los de LF y con
  los de CRLF.
- **Sin compiladores**: el `PATH` de los servidores se reduce al venv y a lo
  mínimo del sistema. Así no se cuela un `gcc`, ni un `fue` o un `fuf` en C de
  la máquina. Es lo más cerca que se puede estar en GitHub de un equipo sin
  entorno de desarrollo.

### 2.3 Dónde corre

En las cinco plataformas de las ruedas: Linux x86_64 y arm64, macOS arm64,
macOS Intel y Windows. Mi propuesta es correrlo con los Python de los dos
extremos (3.10 y 3.14) y no con los cinco, porque la cadena es la misma y lo
que cambia entre versiones ya lo ve `pruebas.py`. También con Alpine, en el
contenedor del job de musllinux. Son unos 2-4 minutos por job.

## 3. El spike (19-dic-2026, Linux, atsw 2.2.0 de PyPI)

Un cliente de 60 líneas con `mcp` 1.30.0 recorrió la cadena del §2.1, menos
el VEC, en `Mis datos/José/`. Todos los pasos contestaron bien:

| | tiempo |
|---|---|
| arrancar los cuatro servidores e `initialize` + `list_tools` | 4,3 s art, 1,8 s mtram, 1,6 s sima, 1,2 s janus |
| art, siete llamadas | 11 s |
| mtram, siete llamadas | 36 s (`estimate` 15 s, `evaluate` 16 s) |
| sima, ocho llamadas | 32 s (`estimate` 17 s, `check_residuals` 10 s) |
| `fuf-py` y janus | < 1 s |

**Lo que encontró**, que `pruebas.py` no podía ver:

1. **Los cuatro servidores declaran como versión la de la librería `mcp`**
   (`serverInfo.version = 1.30.0`), no la suya. Un cliente que la enseñe dirá
   «art 1.30.0». No rompe nada, pero es un defecto de los cuatro.
2. **Hay errores que no marcan `isError`.** Un argumento obligatorio que
   falta sí lo marca, porque lo rechaza la validación del esquema. Pero
   `janus.forecast_report` sobre un fichero que no existe contesta «NOT READ:
   …» como texto normal. Lo mismo pasa con los avisos de art, que van dentro
   del texto. Por eso la prueba mira el contenido.
3. **`generate_forecast(output_fuf_path=X)` escribe `X.inp`**, la entrada de
   fuf: le añade la extensión aunque el nombre ya traiga una, y no corre fuf.
   Para llegar a janus hay que correr `fuf-py X`, que escribe `X.out`. La
   cadena se cierra así, pero hay que decirlo en la documentación de la
   herramienta: un analista, o un agente, pasa `Buffalo_f.out` esperando un
   `.out`.

## 4. El análisis conducido por un agente (aparte)

Es lo más parecido al uso real: Claude en GitHub Actions, con `atsw-mcp`
registrado, hace un análisis autónomo con art y con sima, y se comprueba que
llega al final y entrega el modelo. Pero:

- necesita una clave de la API como secreto del repositorio, y cada
  ejecución cuesta lo que un análisis autónomo (en art, del orden de 105.000
  a 144.000 tokens por serie, según la nota de sima);
- no es determinista: un fallo puede ser del agente y no de atsw.

Por eso no puede decidir una publicación. Lo propongo como un workflow
**manual y aparte**, que lanza el analista cuando quiere: antes de una
versión grande, o después de cambiar las instrucciones de un asistente.

## 5. Lo que sigue sin cubrirse

- SmartScreen y Gatekeeper con un binario sin firmar abierto con doble clic,
  las pantallas de alta densidad, la impresión, los menús y atajos nativos.
  Todo eso es de atsw-gui, en su `docs/PRUEBAS.md` §5.
- Un equipo que de verdad no tenga nada instalado. Los runners de GitHub
  traen compiladores, Homebrew y MSYS2; el §2.2 los aparta del `PATH`, pero
  siguen ahí.
- El cliente MCP de verdad (Claude Desktop, Claude Code, …) con sus propios
  límites de tamaño y de tiempo. El script es un cliente mínimo.

## 6. Lo que decidió el analista (19-dic-2026)

1. El job «Uso» es **post publicación**: corre con `origen = pypi`, después
   del tag de atsw, como el paso 5 de `PUBLISHING.md` §4. El objetivo es
   verificar que la suite es usable en la totalidad de sus componentes.
2. Con los Python de los dos extremos, 3.10 y 3.14.
3. El workflow del agente (§4) queda **pendiente**.
4. Los hallazgos 1 y 3 del §3 se arreglan en la próxima versión de cada
   paquete; el 2 se queda como está, y lo cubre la prueba.

## 7. La implementación

`uso.py` recorre, en `Mis datos/José/lf` y luego en `Mis datos/José/crlf`:

- **por el protocolo MCP**: art (tres series, la ventana de estimación
  incluida), mtram (hasta `evaluate` y `write_inp`), sima (el VARMA de la
  puerta a la entrega, y el VEC del E1 hasta `estimate_vec`) y janus (el
  informe de fuf, `evaluate_univariate` con `fuf-py`, la comparación de la
  transferencia con su univariante, las tablas, y el ciclo de un servicio);
- **por sus órdenes**: `fue-py` (estimar y `-f`), `fuf-py`, `pyfug`,
  `drtran-py`, `drvarma`, `drvec-py` y `janus-cycle`.

En Linux con atsw 2.2.0 de PyPI: 124 comprobaciones, unos 9 minutos.

**Lo que encontró además**, al recorrer todos los componentes. Todo es
anterior a 2.2.0, y nada se arregla aquí:

5. **janus no encuentra fuf en una instalación por pip.** `evaluate_univariate`,
   `run_cycle` y `janus-cycle` buscan un programa `fuf` en el PATH, o en
   `$JANUS_FUF`. pip instala `fuf-py`, que sirve (su cabecera es «FUF 1.13»),
   pero sólo si se le pasa explícitamente. Sin eso: «NOT RUN: fuf not found».
   Por lo mismo, las pruebas del ciclo de la suite de janus se saltan en el
   preflight (`needs_fuf`): fueron 6 tests saltados.
6. **La orden `pyfug` no lee el CSV de art.** Lee la columna 0, que en ese
   CSV es la fecha, y no tiene opción para elegir otra. Su `.inp` es el de
   fug, no el de un modelo de fue: con un `.inp` de fue lee ceros sin avisar,
   y falla después en el Box-Cox («λ=0 requires data+m > 0»). Igual desde
   pyfug 2.0.3. La prueba usa un CSV de una columna.
7. **`pyfug --format png` escribe un PDF** con `-a`.
8. **`mtram.write_inp` falla si la carpeta de destino no existe** («No such
   file or directory»), en vez de crearla.
9. **El CSV de evaluación de drtran trae `error` = previsión − observado**,
   el signo contrario al convenio de fuf. janus no lo nota, porque recalcula
   el error desde `actual` y `forecast`, pero quien lea la columna sí.
   Toca un motor: va al estudio, con la regla de oro.
10. **En Windows, mtram, sima y janus no funcionaban con un cliente MCP**, y
    éste sí se arregló (el analista, 19-dic-2026). En windows-latest, con
    Python 3.10 y 3.14, `mtram.load_pre`, `sima.load_pre` y
    `sima.load_example` no volvían, y `janus.evaluate_univariate` y
    `janus.run_cycle` respondían «not the program fuf». La causa es una sola:
    una DLL que se carga mientras el servidor lee stdin por la tubería del
    cliente, o un proceso hijo que hereda ese stdin, se queda esperando. Las
    herramientas importaban scipy y los motores al llamarlas, y janus lanzaba
    fuf sin `stdin`. La pila del servidor (`USO_VOLCADO`) lo dejó en la carga
    de la DLL de BLAS de scipy, y un servidor FastMCP mínimo lo reprodujo sin
    nada de la suite. No lo trajo la rueda abi3: es el «tiempos de espera» de
    la práctica 7 (drtran `docs/BUGS.md`), que se atribuyó a las ruedas.
    Arreglado en drtran BUG-91 (#17), sima BUG-0022 (#56) y janus BUG-0001
    (#4): cada servidor carga al arrancar lo que sus herramientas cargan, y
    los hijos no reciben stdin. Con las tres ramas sobre atsw 2.2.0, la
    prueba pasa en Windows (run 50522453713). Queda uno del mismo tipo en
    drvec (`c_engine.py`, el `--version` del binario C sin `stdin`), sólo
    para quien use ese binario.

Para que un cuelgue no vuelva a agotar el job: cada llamada por el protocolo
tiene un límite (`USO_LIMITE`, 900 s), una sesión que se rompe cuenta como
fallo y la prueba sigue con las demás, y `USO_VOLCADO=N` arranca los
servidores con `faulthandler`, que vuelca su pila cada N segundos.
