"""Section 4 of atsw-check: the reference results, in this process.

The second half of the preflight's pruebas.py. art estimates three flour-price
series; mtram, a transfer function on art's models; sima reproduces the
restricted VAR(1) of Lütkepohl and Poskitt (1996), logL -669.129921, by both
routes (U: echelon form from the univariate models; V: the vector first), and
the r = 1 VEC of Lütkepohl's E1, logL 750.524709; drvec runs a bootstrap of
the rank by its C; janus compares two rolling-origin evaluations.
"""
from __future__ import annotations

import json
import os
import random
import re
import shutil

fn = lambda t: getattr(t, "fn", t)                               # noqa: E731
txt = lambda o: "\n".join(c if isinstance(c, str) else getattr(c, "text", "")  # noqa: E731
                          for c in (o if isinstance(o, list) else [o]))
# sima's tools, as text: since sima 0.2.5 estimate returns a list (the report
# and its figures)
fm = lambda t: (lambda *a, **kw: txt(fn(t)(*a, **kw)))           # noqa: E731


def _line(text, key):
    return next((l.strip() for l in text.splitlines() if key in l), "")[:70]


def run(k, data: str, work: str):
    os.makedirs(work, exist_ok=True)
    from .install import NO_C_DRVEC
    k.start("4. Reference results")

    def step(name, f):
        try:
            return f()
        except Exception as e:                                   # noqa: BLE001
            k.check(name, False, f"{type(e).__name__}: {e}"[:160])
            return None

    # art: three series of flour prices, by its tools
    pres = {}

    def art():
        from art import mcp_server as A
        csv = shutil.copy(os.path.join(data, "flour_prices.csv"), work)
        spec = dict(lam=0.0, d=1, D=0, n_harmonics=0, seasonal=False, estimate_mu=False)
        for nm in ("Buffalo", "Minneapolis", "KansasCity"):
            inp = os.path.join(work, f"{nm}.inp")
            fn(A.load_data)(csv, inp, column=nm)
            p, q = (0, 0) if nm == "Buffalo" else (1, 0)
            fn(A.confirm_and_estimate)(inp, os.path.join(work, f"{nm}_m.inp"), p=p, q=q, **spec)
            pres[nm] = os.path.join(work, f"{nm}_m.pre")
            k.check(f"art estimates {nm}", os.path.exists(pres[nm]))
        import fue
        phi = fue.load(pres["Minneapolis"])[1].ar[0][0]
        k.check("art: the AR(1) of Minneapolis", abs(phi - 0.2289) < 2e-3, f"φ = {phi:.4f}")
    step("art", art)

    def mtram():
        from drtran import mcp_server as T
        out = fn(T.load_pre)("t", f"{pres['KansasCity']},{pres['Buffalo']}")
        k.check("mtram load_pre", "Error" not in out[:200], out.splitlines()[0][:70] if out else "")
        fn(T.set_network)("t", json.dumps([{"out": 0, "inp": 1, "b": 0, "r": 0, "s": 0}]))
        est = fn(T.estimate)("t")
        k.check("mtram estimates the transfer function",
                "log" in est.lower() and "Error" not in est[:200])
    if len(pres) == 3:
        step("mtram", mtram)

    from sima import mcp_server as M
    Z = ("phi_KansasCity[B^1], AR1[Buffalo<-KansasCity], "
         "AR1[Minneapolis<-KansasCity], AR1[KansasCity<-Buffalo]")

    def route_u():
        fm(M.load_pre)("u", json.dumps([os.path.join(data, f) for f in
                                        ("Buffalo_rw.pre", "Minneapolis_ar1.pre",
                                         "KansasCity_ar1.pre")]))
        k.check("sima route U: the gate", "GATE: PASSED" in fm(M.run_gate)("u"))
        e = fm(M.estimate)("u", indices="1, 1, 1", zeros=Z + ", " + ", ".join(
            [f"theta_{a}[B^1]" for a in ("Buffalo", "Minneapolis", "KansasCity")]
            + [f"MA1[{a}<-{b}]" for a in ("Buffalo", "Minneapolis", "KansasCity")
               for b in ("Buffalo", "Minneapolis", "KansasCity") if a != b]))
        k.check("sima route U, echelon form: the VAR(1) of Lütkepohl and Poskitt",
                "exact log-likelihood -669.1299" in e, _line(e, "exact log-likelihood"))
    step("sima route U", route_u)

    def route_v():
        t = fm(M.load_example)("lutkepohl_poskitt", session="v", dest=os.path.join(work, "lp"))
        k.check("sima load_example", 'characterize("v")' in t)
        fm(M.characterize)("v")
        fm(M.write_specs)("v")
        k.check("sima route V: the gate", "GATE: PASSED" in fm(M.run_gate)("v"))
        e = fm(M.estimate)("v", 1, 0, zeros=Z)
        k.check("sima route V: the VAR(1) of Lütkepohl and Poskitt",
                "exact log-likelihood -669.1299" in e, _line(e, "exact log-likelihood"))
        ev = fm(M.evaluate)("v", 1, 0, estwin=72, horizon=6, zeros=Z)
        k.check("sima evaluate (N5) names the yardstick",
                "the univariate models are the yardstick" in ev)
    step("sima route V", route_v)

    # the VEC (drvec): N1c, the rank (the example caches the B = 499 bootstrap,
    # a 30 s job) and the r = 1 VEC
    e1 = os.path.join(work, "e1")

    def vec():
        t = fm(M.load_example)("lutkepohl_e1", session="c", dest=e1)
        k.check("sima load_example (VEC)", "prepare_vec" in t)
        k.check("sima VEC: the gate", "GATE: PASSED" in fm(M.run_gate)("c"))
        fm(M.canonical_analysis)("c")
        fm(M.prepare_vec)("c", purpose="long run", p=2, case="2")
        rk = fm(M.rank_test)("c", B=499)
        from sima.provenance import platform_tier
        if platform_tier() == "exact" and not NO_C_DRVEC:
            k.check("sima VEC: the rank of E1 (cached)",
                    "Proposed r-hat, read from the bootstrap's critical values: 1" in rk,
                    next((l.strip() for l in rk.splitlines()
                          if l.strip().startswith("r=0")), "")[:70])
            ve = fm(M.estimate_vec)("c", r=1)
        else:
            # the cache key carries the platform tier and the bootstrap's engine:
            # off linux-x86_64 with glibc it does not match and the rank is a new
            # job. It is checked that it starts, it is cancelled, and the r = 1
            # VEC is estimated on theory
            jid = re.search(r"job id: `([0-9a-f]{16})`", rk)
            k.check("sima VEC: the rank of E1 (a job; the cache is linux-x86_64's)",
                    jid is not None, jid.group(1) if jid else rk.splitlines()[0][:70])
            if jid:
                fm(M.job_cancel)(jid.group(1))
            ve = fm(M.estimate_vec)("c", r=1, theory="atsw-check: the rank's cache is "
                                                     "linux-x86_64's")
        k.check("sima: the r = 1 VEC of E1", "logL 750.5247" in ve, _line(ve, "logL"))
    step("sima VEC", vec)

    def bootstrap():
        import drvec
        e1pre = [os.path.join(e1, "art", f"e1{s}.pre") for s in ("invest", "income", "cons")]
        rt = drvec.rank_test(e1pre, 2, 0, case=2, bootstrap=10, engine="c",
                             folder=os.path.join(work, "e1boot"))
        pv = rt.provenance
        k.check("drvec: a bootstrap by its C", pv.engine == "c"
                and pv.extra.get("source") == "bundled"
                and all(len(bs.reps) == 10 for bs in rt.bootstraps),
                f"{pv.engine} {pv.extra.get('source')} {pv.extra.get('elapsed', 0):.1f} s",
                warn=True)
    if not NO_C_DRVEC and os.path.isdir(os.path.join(e1, "art")):
        step("drvec bootstrap", bootstrap)

    # janus does not estimate: it reads rolling-origin evaluations. Two of 40
    # one-step origins, the second with errors 30 % smaller: it must keep it
    def janus():
        from janus_tseries import mcp_server as J
        rnd = random.Random(7)
        ev = {"a": os.path.join(work, "eval_a.csv"), "b": os.path.join(work, "eval_b.csv")}
        rows = [(100 + g, 100.0 + 0.1 * g, rnd.gauss(0, 1)) for g in range(40)]
        for key, scale in (("a", 1.0), ("b", 0.7)):
            with open(ev[key], "w", encoding="utf-8") as f:
                f.write("origin,horizon,actual,forecast,error\n")
                for g, y, e in rows:
                    f.write(f"{g},1,{y:.6f},{y - scale * e:.6f},{scale * e:.6f}\n")
        cf = J.compare_forecasts(ev["a"], ev["b"], "Y", label_yardstick="univariate",
                                 label_model="transfer")
        k.check("janus compare_forecasts", "transfer against univariate" in cf
                and "40 origins" in cf and "0.700" in cf, cf.splitlines()[0][:70] if cf else "")
        k.check("janus: the case protocol, version 2", "version 2" in J.case_protocol()[:400])
    step("janus", janus)
