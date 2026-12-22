"""Section 5 of atsw-check: the use walk (art-python docs/ESTUDIO-prueba-de-uso.md).

It uses the suite as a user does, each component by its public entry:

  1. the assistants over the MCP protocol, as a client: each server started by
     the command `atsw-mcp` registers, over stdio, through an analysis from end
     to end: art -> fuf -> mtram -> sima (VARMA and VEC) -> janus (the
     comparison, the evaluation and the cycle of a service);
  2. the commands of each engine: fue-py, fuf-py, pyfug, drtran-py, drvarma,
     drvec-py and janus-cycle.

In a user's conditions: a folder with spaces and accents (`Mis datos/José`),
and a PATH with only this environment (on Windows, plus System32): neither
compilers nor the C engines of the machine. The content of every answer is
checked, not only its error flag: some errors arrive as text. Under --ci the
walk runs twice, with LF and with CRLF data files.

It was the preflight's uso.py (art-python, atsw-suite/preflight).
"""
from __future__ import annotations

import asyncio
import contextlib
import csv
import json
import os
import re
import shutil
import subprocess
import sysconfig
import time
from datetime import timedelta

SCRIPTS = sysconfig.get_paths()["scripts"]
EXE = ".exe" if os.name == "nt" else ""
LIMIT = int(os.environ.get("ATSW_CHECK_LIMIT", os.environ.get("USO_LIMITE", 900)))  # s per call


class Walk:
    def __init__(self, k, data, work):
        self.k, self.data = k, data
        self.root = os.path.join(work, "Mis datos", "José")
        os.makedirs(self.root, exist_ok=True)
        path = SCRIPTS
        if os.name == "nt":
            path += os.pathsep + os.path.join(os.environ.get("SystemRoot", r"C:\Windows"),
                                              "System32")
        self.path = path
        self.env = dict(os.environ, PATH=path, ART_NO_VIEWER="1", MPLBACKEND="Agg",
                        PYTHONUTF8="1", PYTHONIOENCODING="utf-8")
        if os.name == "nt":
            tmp = os.path.join(self.root, "Temp ñ")
            os.makedirs(tmp, exist_ok=True)
            self.env.update(TEMP=tmp, TMP=tmp)
        self.env.pop("JANUS_FUF", None)
        self.fuf = shutil.which("fuf-py", path=path)
        # the servers' own stderr (their logging) goes to a file, not the terminal
        self.errlog_path = os.path.join(work, "servers-stderr.log")

    # ── the user's conditions ──────────────────────────────────────────────
    def conditions(self):
        k = self.k
        k.start("5. Use: the user's conditions")
        k.check("a folder with spaces and accents", " " in self.root and "é" in self.root,
                self.root)
        foreign = [p for p in ("gcc", "cc", "clang", "cl", "fue", "fuf", "drtran", "drvarma_c")
                   if shutil.which(p, path=self.path)]
        if k.ci:
            k.check("neither compilers nor C engines in the PATH", not foreign,
                    ", ".join(foreign))
        elif foreign:
            k.info("this environment's folder also holds", ", ".join(foreign))
        k.check("fuf-py in this environment", self.fuf is not None, self.fuf or "")

    def folder(self, endings):
        """The test's data in root/endings, with those line endings."""
        w = os.path.join(self.root, endings)
        os.makedirs(w, exist_ok=True)
        for f in os.listdir(self.data):
            src = os.path.join(self.data, f)
            if not os.path.isfile(src):
                continue
            with open(src, "rb") as fh:
                b = fh.read().replace(b"\r\n", b"\n")
            if endings == "crlf" and f.endswith((".csv", ".pre", ".inp")):
                b = b.replace(b"\n", b"\r\n")
            with open(os.path.join(w, f), "wb") as fh:
                fh.write(b)
        return w

    # ── the assistants over the protocol ───────────────────────────────────
    def servers(self):
        exe = shutil.which("atsw-mcp", path=SCRIPTS)
        p = subprocess.run([exe, "--print-config"], capture_output=True, text=True,
                           env=self.env, timeout=120)
        return json.loads(p.stdout)["mcpServers"]

    async def _session(self, srv, name, steps, label, texts):
        """A session with a server. Each step: (tool, args, must, figures): `must`
        is a text (or a tuple of texts) the answer has to carry, `figures` the
        least number of images."""
        from mcp import ClientSession, StdioServerParameters
        from mcp.client.stdio import stdio_client
        k = self.k
        c = srv[name]
        cmd, cargs = c["command"], c.get("args", [])
        dump = os.environ.get("ATSW_CHECK_DUMP", os.environ.get("USO_VOLCADO"))
        if dump:            # diagnosis: the server's stack every `dump` seconds
            ep = os.path.splitext(os.path.basename(cmd))[0]
            cargs = ["-c", "import faulthandler, sys; from importlib.metadata import entry_points; "
                     f"faulthandler.dump_traceback_later({int(dump)}, repeat=True); "
                     f"sys.exit(next(iter(entry_points(group='console_scripts', name={ep!r})))"
                     ".load()())"] + cargs
            cmd = os.path.join(SCRIPTS, "python" + EXE)
        p = StdioServerParameters(command=cmd, args=cargs, env=self.env,
                                  cwd=os.path.dirname(c["command"]))
        async with contextlib.AsyncExitStack() as stack:
            errlog = stack.enter_context(open(self.errlog_path, "a", encoding="utf-8"))
            r, w = await stack.enter_async_context(stdio_client(p, errlog=errlog))
            s = await stack.enter_async_context(ClientSession(r, w))
            init = await s.initialize()
            n = len((await s.list_tools()).tools)
            k.check(f"{label} {name}: starts over stdio", n > 0,
                    f"{init.serverInfo.name[:40]}, {n} tools")
            for st in steps:
                tool, args = st[:2]
                must = st[2] if len(st) > 2 else None
                figures = st[3] if len(st) > 3 else 0
                if callable(args):
                    args = args(texts)
                    if args is None:                         # the step does not apply
                        continue
                t0 = time.time()
                try:
                    res = await s.call_tool(tool, args,
                                            read_timeout_seconds=timedelta(seconds=LIMIT))
                    text = "\n".join(c.text for c in res.content if c.type == "text")
                    nimg = sum(c.type == "image" for c in res.content)
                    musts = (must,) if isinstance(must, str) else (must or ())
                    missing = [d for d in musts if d not in text]
                    head = text[:300]
                    ok = (not res.isError and not missing and nimg >= figures
                          and not re.search(r"\b(Error|NOT READ|NOT RUN|Traceback)\b", head))
                    det = f"{time.time() - t0:.1f} s" + (f", {nimg} fig." if nimg else "")
                    if not ok:
                        det += f" | missing {missing!r}" if missing else ""
                        det += f" | {nimg}/{figures} fig." if nimg < figures else ""
                        det += " | " + " ".join(head.split())[:160]
                except Exception as e:                       # noqa: BLE001
                    text, ok, det = "", False, f"{type(e).__name__}: {e}"[:200]
                    if time.time() - t0 >= LIMIT:            # hung: the session ends here
                        k.check(f"{label} {name}.{tool}", False, f"more than {LIMIT} s")
                        break
                k.check(f"{label} {name}.{tool}", ok, det)
                texts[tool] = text

    async def session(self, srv, name, steps, label):
        """A session that breaks is a failure, and the walk goes on with the others."""
        texts = {}
        try:
            await self._session(srv, name, steps, label, texts)
        except BaseException as e:                               # noqa: BLE001
            if isinstance(e, KeyboardInterrupt):
                raise
            self.k.check(f"{label} {name}: the session", False, f"{type(e).__name__}: {e}"[:200])
        return texts

    def exists(self, label, path):
        self.k.check(f"{label} writes {os.path.basename(path)}", os.path.isfile(path))

    def window(self, w, column, n):
        """The series up to the estimation window (n data), and the whole series
        as `date,value`: what janus evaluates and what the cycle forecasts."""
        with open(os.path.join(w, "flour_prices.csv"), newline="", encoding="utf-8") as f:
            rows = list(csv.DictReader(f))
        with open(os.path.join(w, "ventana.csv"), "w", newline="", encoding="utf-8") as f:
            f.write("date," + column + "\n")
            f.writelines(f"{r['date']},{r[column]}\n" for r in rows[:n])
        with open(os.path.join(w, f"{column}_datos.csv"), "w", newline="", encoding="utf-8") as f:
            f.write("date,value\n")
            f.writelines(f"{r['date']},{r[column]}\n" for r in rows)
        with open(os.path.join(w, "Buffalo_columna.csv"), "w", newline="", encoding="utf-8") as f:
            f.write("Buffalo\n")
            f.writelines(f"{r['Buffalo']}\n" for r in rows)

    def run_cmd(self, label, w, args, must="", product=None, timeout=600):
        k = self.k
        exe = shutil.which(args[0], path=self.path)
        if exe is None:
            k.check(f"{label} {args[0]}", False, "not in this environment")
            return ""
        t0 = time.time()
        try:
            p = subprocess.run([exe] + args[1:], cwd=w, env=self.env, capture_output=True,
                               text=True, encoding="utf-8", errors="replace", timeout=timeout)
            out = p.stdout + p.stderr
            ok = p.returncode == 0 and (not must or must in out) and (
                product is None or os.path.isfile(os.path.join(w, product)))
            det = f"{time.time() - t0:.1f} s"
            if not ok:
                det += f", rc={p.returncode} | " + " ".join(out.split())[-200:]
        except Exception as e:                                   # noqa: BLE001
            out, ok, det = "", False, f"{type(e).__name__}: {e}"[:200]
        k.check(f"{label} {' '.join(args)[:60]}", ok, det)
        return out

    async def walk(self, srv, endings):
        k = self.k
        w = self.folder(endings)
        P = lambda *a: os.path.join(w, *a)                       # noqa: E731
        e = f"[{endings}]"
        k.start(f"5. Use: the assistants over the protocol, data with {endings.upper()} endings")
        E = 72                                                   # the estimation window
        self.window(w, "Minneapolis", E)
        FUF = self.fuf

        # art: two series, the estimation with its guion, the tests, the forecast
        await self.session(srv, "art", [
            ("load_data", {"source_path": P("flour_prices.csv"), "output_inp": P("Buffalo.inp"),
                           "column": "Buffalo"}, "Buffalo"),
            ("load_data", {"source_path": P("flour_prices.csv"),
                           "output_inp": P("Minneapolis.inp"), "column": "Minneapolis"},
             "Minneapolis"),
            ("load_data", {"source_path": P("ventana.csv"), "output_inp": P("MinE.inp"),
                           "column": "Minneapolis"}, "Minneapolis"),
            ("confirm_and_estimate", {"inp_path": P("Buffalo.inp"),
                                      "output_path": P("Buffalo_m.inp"), "p": 0, "q": 0, "d": 1,
                                      "guion_path": P("guion_Buffalo.json")}, "Buffalo_m", 1),
            ("confirm_and_estimate", {"inp_path": P("Minneapolis.inp"),
                                      "output_path": P("Minneapolis_m.inp"), "p": 1, "q": 0,
                                      "d": 1}, "Minneapolis_m", 1),
            ("confirm_and_estimate", {"inp_path": P("MinE.inp"), "output_path": P("MinE_m.inp"),
                                      "p": 1, "q": 0, "d": 1}, "MinE_m", 1),
            ("formal_tests", {"inp_path": P("Buffalo_m.inp")}),
            ("generate_forecast", {"inp_path": P("Buffalo_m.pre"), "horizon": 6,
                                   "output_fuf_path": P("Buffalo_f"),
                                   "output_html": P("Buffalo_f.html")}, "Buffalo"),
            ("export_guion", {"guion_path": P("guion_Buffalo.json"),
                              "output_html": P("guion.html")}),
        ], e)
        for f in ("Buffalo_m.pre", "Minneapolis_m.pre", "MinE_m.pre", "Buffalo_f.inp",
                  "guion.html"):
            self.exists(f"{e} art", P(f))

        # fuf: the forecast report, and fuf's input for the window
        self.run_cmd(e, w, ["fuf-py", "Buffalo_f"], product="Buffalo_f.out")
        self.run_cmd(e, w, ["fue-py", "MinE_m", "-f", "6"], product="forecast_MinE_m.inp")

        # mtram: the transfer function Buffalo -> Minneapolis on art's .pre files
        await self.session(srv, "mtram", [
            ("load_pre", {"name": "t",
                          "paths": P("Minneapolis_m.pre") + "," + P("Buffalo_m.pre")},
             "2 series"),
            ("identify_link", {"name": "t", "input_index": 1}, None, 1),
            ("set_network", {"name": "t", "links_json": json.dumps(
                [{"out": 0, "inp": 1, "b": 0, "r": 0, "s": 0}])}, "1 enlace"),
            ("estimate", {"name": "t"}, "log"),
            ("diagnose", {"name": "t"}),
            ("forecast", {"name": "t", "horizon": 6}, "Minneapolis"),
            ("evaluate", {"name": "t", "window": E, "horizon": 6, "path": P("eval_tf.csv")}),
            ("write_inp", {"name": "t", "outdir": w}),
        ], e)
        self.exists(f"{e} mtram", P("eval_tf.csv"))

        # sima: the VARMA by route U, from the gate to the hand-over
        pres = [P(f) for f in ("Buffalo_rw.pre", "Minneapolis_ar1.pre", "KansasCity_ar1.pre")]
        await self.session(srv, "sima", [
            ("load_pre", {"name": "u", "paths_json": json.dumps(pres), "lane": "guided",
                          "purpose": "forecast"}),
            ("run_gate", {"name": "u"}, "GATE: PASSED"),
            ("identify_cross", {"name": "u"}, "N2"),
            ("estimate", {"name": "u", "p": 1, "q": 0}, "exact log-likelihood", 1),
            ("check_residuals", {"name": "u"}, None, 1),
            ("evaluate", {"name": "u", "p": 1, "q": 0, "estwin": E, "horizon": 6},
             "the univariate models are the yardstick"),
            ("adopt", {"name": "u", "model": "univariates", "why": "atsw-check"}, "Adopted"),
            ("forecast", {"name": "u", "horizon": 6}),
            ("hand_over", {"name": "u"}, "hand-over"),
        ], e)

        # sima: the VEC of Lütkepohl's E1. Off linux-x86_64 with glibc the rank
        # does not come from the cache: it is a job, it is cancelled, and the
        # VEC goes on theory
        def vec(texts):
            jid = re.search(r"job id: `([0-9a-f]{16})`", texts.get("rank_test", ""))
            return {"name": "c", "r": 1} if not jid else {
                "name": "c", "r": 1, "theory": "atsw-check: the rank is a job"}

        def cancel(texts):
            jid = re.search(r"job id: `([0-9a-f]{16})`", texts.get("rank_test", ""))
            return {"job_id": jid.group(1)} if jid else None

        await self.session(srv, "sima", [
            ("load_example", {"name": "lutkepohl_e1", "session": "c", "dest": P("e1")},
             "prepare_vec"),
            ("run_gate", {"name": "c"}, "GATE: PASSED"),
            ("canonical_analysis", {"name": "c"}),
            ("prepare_vec", {"name": "c", "purpose": "long run", "p": 2, "case": "2"}),
            ("rank_test", {"name": "c", "B": 499}),
            ("job_cancel", cancel),
            ("estimate_vec", vec, "logL"),
        ], e + " VEC")

        # janus: fuf's report, the comparison of the transfer function with its
        # univariate model, and the cycle of a service with fuf-py
        with open(P("servicio.toml"), "w", encoding="utf-8") as f:
            f.write("name = 'Harina'\narchive = 'archivo'\n[[chapter]]\ntitle = 'Precios'\n"
                    "[[chapter.series]]\nmodel = 'forecast_MinE_m.inp'\n"
                    "data = 'Minneapolis_datos.csv'\ntitle = 'Minneapolis'\n")
        await self.session(srv, "janus", [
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

        # the engines' commands, in the same folder
        k.start(f"5. Use: the engines' commands, data with {endings.upper()} endings")
        self.run_cmd(e, w, ["fue-py", "Buffalo_m"], product="Buffalo_m.out")
        # pyfug: one column (its command reads column 0: in art's CSV that is
        # the date; and its .inp is fug's, not a fue model's)
        os.makedirs(P("pyfug"), exist_ok=True)
        self.run_cmd(e, w, ["pyfug", "Buffalo_columna.csv", "one", "-a", "-o", "pyfug"])
        drawn = os.listdir(P("pyfug"))
        k.check(f"{e} pyfug draws the series", any(f.endswith((".pdf", ".png")) for f in drawn),
                ", ".join(drawn))
        self.run_cmd(e, w, ["drtran-py", "Minneapolis_m.pre", "Buffalo_m.pre", "-Q"],
                     product="Minneapolis_Buffalo.out")
        self.run_cmd(e, w, ["drvarma"] + [os.path.basename(p) for p in pres] + ["1", "0", "-o", "lp"],
                     "Exact log-likelihood", product="lp.out")
        e1 = sorted(os.path.join("e1", "art", f) for f in os.listdir(P("e1", "art"))
                    if f.endswith(".pre")) if os.path.isdir(P("e1", "art")) else []
        self.run_cmd(e, w, ["drvec-py"] + e1 + ["2", "0", "1", "-name", "e1vec"], "logL",
                     product="e1vec.out")
        self.run_cmd(e, w, ["janus-cycle", "--fuf", FUF or "fuf-py", "servicio.toml"])


def run(k, data: str, work: str, endings=("lf",)):
    wk = Walk(k, data, work)
    wk.conditions()

    async def main():
        try:
            srv = wk.servers()
        except Exception as e:                                   # noqa: BLE001
            k.check("atsw-mcp --print-config", False, f"{type(e).__name__}: {e}"[:160])
            return
        k.check("atsw-mcp registers the four assistants",
                set(srv) == {"art", "mtram", "sima", "janus"}, ", ".join(srv))
        for en in endings:
            await wk.walk(srv, en)

    asyncio.run(main())
