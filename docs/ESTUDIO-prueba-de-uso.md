# Estudio: la prueba de uso de atsw en las máquinas de GitHub

19-dic-2026, después de publicar atsw 2.2.0. **Sin decidir**: es la propuesta
para que el analista la apruebe antes de tocar `preflight-atsw.yml`.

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

## 6. Lo que tiene que decidir el analista

1. Si el job «Uso» entra en el preflight y **bloquea** la publicación, como
   `pruebas.py`.
2. Con qué Python corre: los dos extremos (3.10 y 3.14), que es mi propuesta,
   o los cinco.
3. Si se hace también el workflow manual del agente (§4), y con qué clave.
4. Qué hacer con los tres hallazgos del §3. Mi propuesta: el 1 y el 3 son
   arreglos pequeños para la próxima versión de cada paquete; el 2 se queda
   como está, y lo cubre la prueba.
