"""La prueba de uso de atsw, después de publicar (docs/ESTUDIO-prueba-de-uso.md).

    python uso.py DATA

Con el Python del venv en que se instaló atsw desde PyPI. Usa la suite como
un usuario: cada componente por su entrada pública.

  1. Los asistentes por el protocolo MCP, como un cliente: arranca cada
     servidor con el comando que registra `atsw-mcp`, por stdio, y recorre un
     análisis de principio a fin: art → fuf → mtram → sima (VARMA y VEC) →
     janus (la comparación, la evaluación y el ciclo de un servicio).
  2. Las órdenes de cada motor: fue-py, fuf-py, pyfug, drtran-py, drvarma,
     drvec-py y janus-cycle.

En condiciones de usuario: una carpeta con espacios y acentos (`Mis
datos/José`), los ficheros de datos con finales LF y con CRLF, y un PATH con
sólo el venv (en Windows, más System32): ni compiladores ni los motores en C
de la máquina. Se comprueba el contenido de cada respuesta, no sólo su marca
de error: hay errores que llegan como texto. Sale 1 si algo falla.
"""
import asyncio
import csv
import json
import os
import re
import shutil
import subprocess
import sys
import sysconfig
import tempfile
import time
from datetime import timedelta

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

DATA = os.path.abspath(sys.argv[1])
SCRIPTS = sysconfig.get_paths()["scripts"]
EXE = ".exe" if os.name == "nt" else ""

fallos = []
LIMITE = int(os.environ.get("USO_LIMITE", 900))               # s por llamada: una herramienta colgada es un fallo


def check(nombre, ok, detalle=""):
    print(f"  [{'OK' if ok else 'FALLA'}] {nombre}" + (f" — {detalle}" if detalle else ""),
          flush=True)
    if not ok:
        fallos.append(nombre)


# ── las condiciones de usuario ────────────────────────────────────────────
RAIZ = os.path.join(tempfile.mkdtemp(), "Mis datos", "José")
PATH = SCRIPTS
if os.name == "nt":
    PATH += os.pathsep + os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "System32")
ENV = dict(os.environ, PATH=PATH, ART_NO_VIEWER="1", MPLBACKEND="Agg",
           PYTHONUTF8="1", PYTHONIOENCODING="utf-8")
if os.name == "nt":
    tmp = os.path.join(RAIZ, "Temp ñ")
    os.makedirs(tmp, exist_ok=True)
    ENV.update(TEMP=tmp, TMP=tmp)
ENV.pop("JANUS_FUF", None)

print("0. Condiciones de usuario")
check("carpeta con espacios y acentos", " " in RAIZ and "é" in RAIZ, RAIZ)
ajenos = [p for p in ("gcc", "cc", "clang", "cl", "fue", "fuf", "drtran", "drvarma_c")
          if shutil.which(p, path=PATH)]
check("ni compiladores ni motores en C en el PATH", not ajenos, ", ".join(ajenos))
FUF = shutil.which("fuf-py", path=PATH)
check("fuf-py en el venv", FUF is not None, FUF or "")


def carpeta(finales):
    """Los datos de la prueba en RAIZ/finales, con esos finales de línea."""
    w = os.path.join(RAIZ, finales)
    os.makedirs(w, exist_ok=True)
    for f in os.listdir(DATA):
        src = os.path.join(DATA, f)
        if not os.path.isfile(src):
            continue
        with open(src, "rb") as fh:
            b = fh.read().replace(b"\r\n", b"\n")
        if finales == "crlf" and f.endswith((".csv", ".pre", ".inp")):
            b = b.replace(b"\n", b"\r\n")
        with open(os.path.join(w, f), "wb") as fh:
            fh.write(b)
    return w


# ── 1. los asistentes por el protocolo ───────────────────────────────────
def servidores():
    exe = shutil.which("atsw-mcp", path=SCRIPTS)
    p = subprocess.run([exe, "--print-config"], capture_output=True, text=True, env=ENV,
                       timeout=120)
    return json.loads(p.stdout)["mcpServers"]


def _texto(res):
    return "\n".join(c.text for c in res.content if c.type == "text")


async def _sesion(srv, nombre, pasos, etiqueta, textos):
    """Una sesión con un servidor. Cada paso: (herramienta, args, debe, figuras):
    `debe` es un texto (o una tupla de textos) que la respuesta tiene que traer,
    `figuras` cuántas imágenes como mínimo. Devuelve los textos por herramienta."""
    c = srv[nombre]
    cmd, cargs = c["command"], c.get("args", [])
    volcado = os.environ.get("USO_VOLCADO")
    if volcado:            # diagnóstico: la pila del servidor cada USO_VOLCADO s
        ep = os.path.splitext(os.path.basename(cmd))[0]
        cargs = ["-c", "import faulthandler, sys; from importlib.metadata import entry_points; "
                 f"faulthandler.dump_traceback_later({int(volcado)}, repeat=True); "
                 f"sys.exit(next(iter(entry_points(group='console_scripts', name={ep!r})))"
                 ".load()())"] + cargs
        cmd = os.path.join(SCRIPTS, "python" + EXE)
    p = StdioServerParameters(command=cmd, args=cargs, env=ENV,
                              cwd=os.path.dirname(c["command"]))
    async with stdio_client(p) as (r, w):
        async with ClientSession(r, w) as s:
            init = await s.initialize()
            n = len((await s.list_tools()).tools)
            check(f"{etiqueta} {nombre}: arranca por stdio", n > 0,
                  f"{init.serverInfo.name[:40]}, {n} herramientas")
            for paso in pasos:
                tool, args = paso[:2]
                debe = paso[2] if len(paso) > 2 else None
                figuras = paso[3] if len(paso) > 3 else 0
                if callable(args):
                    args = args(textos)
                    if args is None:                         # el paso no toca
                        continue
                t0 = time.time()
                try:
                    res = await s.call_tool(tool, args,
                                            read_timeout_seconds=timedelta(seconds=LIMITE))
                    txt, nimg = _texto(res), sum(c.type == "image" for c in res.content)
                    debes = (debe,) if isinstance(debe, str) else (debe or ())
                    falta = [d for d in debes if d not in txt]
                    cabeza = txt[:300]
                    ok = (not res.isError and not falta and nimg >= figuras
                          and not re.search(r"\b(Error|NOT READ|NOT RUN|Traceback)\b", cabeza))
                    det = f"{time.time() - t0:.1f} s" + (f", {nimg} fig." if nimg else "")
                    if not ok:
                        det += f" | falta {falta!r}" if falta else ""
                        det += f" | {nimg}/{figuras} fig." if nimg < figuras else ""
                        det += " | " + " ".join(cabeza.split())[:160]
                except Exception as e:                       # noqa: BLE001
                    txt, ok, det = "", False, f"{type(e).__name__}: {e}"[:200]
                    if time.time() - t0 >= LIMITE:           # colgado: la sesión acaba aquí
                        check(f"{etiqueta} {nombre}.{tool}", False, f"más de {LIMITE} s")
                        break
                check(f"{etiqueta} {nombre}.{tool}", ok, det)
                textos[tool] = txt


async def sesion(srv, nombre, pasos, etiqueta):
    """Una sesión que se rompe es un fallo, y la prueba sigue con las demás."""
    textos = {}
    try:
        await _sesion(srv, nombre, pasos, etiqueta, textos)
    except BaseException as e:                               # noqa: BLE001
        if isinstance(e, KeyboardInterrupt):
            raise
        check(f"{etiqueta} {nombre}: la sesión", False, f"{type(e).__name__}: {e}"[:200])
    return textos


def existe(etiqueta, ruta):
    check(f"{etiqueta} escribe {os.path.basename(ruta)}", os.path.isfile(ruta))


def ventana(w, columna, n):
    """La serie hasta la ventana de estimación (n datos), y la serie entera
    como `date,value`: lo que janus evalúa y lo que el ciclo prevé."""
    with open(os.path.join(w, "flour_prices.csv"), newline="", encoding="utf-8") as f:
        filas = list(csv.DictReader(f))
    with open(os.path.join(w, "ventana.csv"), "w", newline="", encoding="utf-8") as f:
        f.write("date," + columna + "\n")
        f.writelines(f"{r['date']},{r[columna]}\n" for r in filas[:n])
    with open(os.path.join(w, f"{columna}_datos.csv"), "w", newline="", encoding="utf-8") as f:
        f.write("date,value\n")
        f.writelines(f"{r['date']},{r[columna]}\n" for r in filas)
    with open(os.path.join(w, "Buffalo_columna.csv"), "w", newline="", encoding="utf-8") as f:
        f.write("Buffalo\n")
        f.writelines(f"{r['Buffalo']}\n" for r in filas)


def correr(etiqueta, w, args, debe="", producto=None, timeout=600):
    exe = shutil.which(args[0], path=PATH)
    if exe is None:
        check(f"{etiqueta} {args[0]}", False, "no está en el venv")
        return ""
    t0 = time.time()
    try:
        p = subprocess.run([exe] + args[1:], cwd=w, env=ENV, capture_output=True, text=True,
                           encoding="utf-8", errors="replace", timeout=timeout)
        sal = p.stdout + p.stderr
        ok = p.returncode == 0 and (not debe or debe in sal) and (
            producto is None or os.path.isfile(os.path.join(w, producto)))
        det = f"{time.time() - t0:.1f} s"
        if not ok:
            det += f", rc={p.returncode} | " + " ".join(sal.split())[-200:]
    except Exception as e:                                   # noqa: BLE001
        sal, ok, det = "", False, f"{type(e).__name__}: {e}"[:200]
    check(f"{etiqueta} {' '.join(args)[:60]}", ok, det)
    return sal


async def recorrido(srv, finales):
    w = carpeta(finales)
    P = lambda *a: os.path.join(w, *a)                       # noqa: E731
    e = f"[{finales}]"
    print(f"\n1. Los asistentes por el protocolo, datos con finales {finales.upper()}")
    E = 72                                                   # la ventana de estimación
    ventana(w, "Minneapolis", E)

    # art: dos series, la estimación con su guion, los contrastes, la previsión
    await sesion(srv, "art", [
        ("load_data", {"source_path": P("flour_prices.csv"), "output_inp": P("Buffalo.inp"),
                       "column": "Buffalo"}, "Buffalo"),
        ("load_data", {"source_path": P("flour_prices.csv"), "output_inp": P("Minneapolis.inp"),
                       "column": "Minneapolis"}, "Minneapolis"),
        ("load_data", {"source_path": P("ventana.csv"), "output_inp": P("MinE.inp"),
                       "column": "Minneapolis"}, "Minneapolis"),
        ("confirm_and_estimate", {"inp_path": P("Buffalo.inp"), "output_path": P("Buffalo_m.inp"),
                                  "p": 0, "q": 0, "d": 1, "guion_path": P("guion_Buffalo.json")},
         "Buffalo_m", 1),
        ("confirm_and_estimate", {"inp_path": P("Minneapolis.inp"),
                                  "output_path": P("Minneapolis_m.inp"), "p": 1, "q": 0, "d": 1},
         "Minneapolis_m", 1),
        ("confirm_and_estimate", {"inp_path": P("MinE.inp"), "output_path": P("MinE_m.inp"),
                                  "p": 1, "q": 0, "d": 1}, "MinE_m", 1),
        ("formal_tests", {"inp_path": P("Buffalo_m.inp")}),
        ("generate_forecast", {"inp_path": P("Buffalo_m.pre"), "horizon": 6,
                               "output_fuf_path": P("Buffalo_f"),
                               "output_html": P("Buffalo_f.html")}, "Buffalo"),
        ("export_guion", {"guion_path": P("guion_Buffalo.json"), "output_html": P("guion.html")}),
    ], e)
    for f in ("Buffalo_m.pre", "Minneapolis_m.pre", "MinE_m.pre", "Buffalo_f.inp", "guion.html"):
        existe(f"{e} art", P(f))

    # fuf: el informe de la previsión, y la entrada de fuf de la ventana
    correr(f"{e}", w, ["fuf-py", "Buffalo_f"], producto="Buffalo_f.out")
    correr(f"{e}", w, ["fue-py", "MinE_m", "-f", "6"], producto="forecast_MinE_m.inp")

    # mtram: la transferencia Buffalo → Minneapolis sobre los .pre de art
    await sesion(srv, "mtram", [
        ("load_pre", {"name": "t", "paths": P("Minneapolis_m.pre") + "," + P("Buffalo_m.pre")},
         "2 series"),
        ("identify_link", {"name": "t", "input_index": 1}, None, 1),
        ("set_network", {"name": "t",
                         "links_json": json.dumps([{"out": 0, "inp": 1, "b": 0, "r": 0, "s": 0}])},
         "1 enlace"),
        ("estimate", {"name": "t"}, "log"),
        ("diagnose", {"name": "t"}),
        ("forecast", {"name": "t", "horizon": 6}, "Minneapolis"),
        ("evaluate", {"name": "t", "window": E, "horizon": 6, "path": P("eval_tf.csv")}),
        ("write_inp", {"name": "t", "outdir": w}),
    ], e)
    existe(f"{e} mtram", P("eval_tf.csv"))

    # sima: el VARMA por la ruta U, de la puerta a la entrega
    pres = [P(f) for f in ("Buffalo_rw.pre", "Minneapolis_ar1.pre", "KansasCity_ar1.pre")]
    await sesion(srv, "sima", [
        ("load_pre", {"name": "u", "paths_json": json.dumps(pres), "lane": "guided",
                      "purpose": "forecast"}),
        ("run_gate", {"name": "u"}, "GATE: PASSED"),
        ("identify_cross", {"name": "u"}, "N2"),
        ("estimate", {"name": "u", "p": 1, "q": 0}, "exact log-likelihood", 1),
        ("check_residuals", {"name": "u"}, None, 1),
        ("evaluate", {"name": "u", "p": 1, "q": 0, "estwin": E, "horizon": 6},
         "the univariate models are the yardstick"),
        ("adopt", {"name": "u", "model": "univariates", "why": "prueba de uso"}, "Adopted"),
        ("forecast", {"name": "u", "horizon": 6}),
        ("hand_over", {"name": "u"}, "hand-over"),
    ], e)

    # sima: el VEC del E1 de Lütkepohl. Fuera de linux-x86_64 con glibc el
    # rango no sale de la caché: es un job, se cancela y el VEC va sobre teoría
    def vec(textos):
        rk = textos.get("rank_test", "")
        jid = re.search(r"job id: `([0-9a-f]{16})`", rk)
        return {"name": "c", "r": 1} if not jid else {
            "name": "c", "r": 1, "theory": "prueba de uso: el rango es un job"}

    def cancela(textos):
        jid = re.search(r"job id: `([0-9a-f]{16})`", textos.get("rank_test", ""))
        return {"job_id": jid.group(1)} if jid else None

    await sesion(srv, "sima", [
        ("load_example", {"name": "lutkepohl_e1", "session": "c", "dest": P("e1")},
         "prepare_vec"),
        ("run_gate", {"name": "c"}, "GATE: PASSED"),
        ("canonical_analysis", {"name": "c"}),
        ("prepare_vec", {"name": "c", "purpose": "long run", "p": 2, "case": "2"}),
        ("rank_test", {"name": "c", "B": 499}),
        ("job_cancel", cancela),
        ("estimate_vec", vec, "logL"),
    ], e + " VEC")

    # janus: el informe de fuf, la comparación de la transferencia con su
    # univariante, y el ciclo de un servicio con fuf-py
    with open(P("servicio.toml"), "w", encoding="utf-8") as f:
        f.write("name = 'Harina'\narchive = 'archivo'\n[[chapter]]\ntitle = 'Precios'\n"
                "[[chapter.series]]\nmodel = 'forecast_MinE_m.inp'\n"
                "data = 'Minneapolis_datos.csv'\ntitle = 'Minneapolis'\n")
    await sesion(srv, "janus", [
        ("case_protocol", {}, "version 2"),
        ("forecast_report", {"out": P("Buffalo_f.out")}, "Buffalo"),
        ("evaluate_univariate", {"model": P("forecast_MinE_m.inp"),
                                 "data": P("Minneapolis_datos.csv"),
                                 "out": P("eval_uni.csv"), "fuf": FUF or ""}, "origins"),
        ("compare_forecasts", {"yardstick": P("eval_uni.csv"), "model": P("eval_tf.csv"),
                               "series": "Minneapolis", "label_yardstick": "univariate",
                               "label_model": "transfer"}, "transfer against univariate"),
        ("summary_table", {"outs": [P("Buffalo_f.out")]}, "Buffalo"),
        ("tracking_table", {"outs": [P("Buffalo_f.out")]}, "Buffalo"),
        ("run_cycle", {"registry": P("servicio.toml"), "fuf": FUF or ""},
         "forecast by fuf"),
        ("service_bulletin", {"registry": P("servicio.toml")}),
    ], e)

    # 2. las órdenes de los motores, en la misma carpeta
    print(f"\n2. Las órdenes de los motores, datos con finales {finales.upper()}")
    correr(e, w, ["fue-py", "Buffalo_m"], producto="Buffalo_m.out")
    # pyfug: una columna (su orden lee la columna 0: en el CSV de art es la
    # fecha; y su .inp es el de fug, no el de un modelo de fue)
    os.makedirs(P("pyfug"), exist_ok=True)
    correr(e, w, ["pyfug", "Buffalo_columna.csv", "one", "-a", "-o", "pyfug"])
    dib = os.listdir(P("pyfug"))
    check(f"{e} pyfug dibuja la serie", any(f.endswith((".pdf", ".png")) for f in dib),
          ", ".join(dib))
    correr(e, w, ["drtran-py", "Minneapolis_m.pre", "Buffalo_m.pre", "-Q"],
           producto="Minneapolis_Buffalo.out")
    correr(e, w, ["drvarma"] + [os.path.basename(p) for p in pres] + ["1", "0", "-o", "lp"],
           "Exact log-likelihood", producto="lp.out")
    e1 = sorted(os.path.join("e1", "art", f) for f in os.listdir(P("e1", "art"))
                if f.endswith(".pre")) if os.path.isdir(P("e1", "art")) else []
    correr(e, w, ["drvec-py"] + e1 + ["2", "0", "1", "-name", "e1vec"], "logL",
           producto="e1vec.out")
    correr(e, w, ["janus-cycle", "--fuf", FUF or "fuf-py", "servicio.toml"])


async def main():
    srv = servidores()
    print("\n   servidores: " + ", ".join(srv))
    check("atsw-mcp registra los cuatro asistentes",
          set(srv) == {"art", "mtram", "sima", "janus"}, ", ".join(srv))
    for finales in ("lf", "crlf"):
        await recorrido(srv, finales)


asyncio.run(main())
print()
if fallos:
    print(f"FALLAN {len(fallos)}: " + "; ".join(fallos))
    sys.exit(1)
print("TODO EN ORDEN")
