"""Table 2: replication of published results, with sima's worked examples.

The data of the examples travel in sima's wheel (sima/material/examples); the
calls are the functions of sima.mcp_server, as each example's run.py makes them,
and the numbers are read from what the tools answer, which is what an analyst
reads.

How a published figure is compared (docs/ESTUDIO-atsw-validate.md §2):
  * a statistic computed the paper's way (Tiao and Box's M(l)): to the printed
    digit;
  * an estimate, where the paper's estimator, sample or deterministic terms are
    not atsw's: close, within a quarter of the standard error the paper prints
    (or, where it prints none, two units of the last digit), and the note says
    what differs;
  * where the example documents a difference, the row says so (differs).
The MA is Tiao and Box's (I - Theta B): a paper that writes (I + M B) is
translated (Theta = -M) before comparing.

--full adds the rank tests by bootstrap (B = 499). Their caches travel with the
examples for drvec's C on linux-x86_64; elsewhere they are computed (minutes;
much longer in pure Python).
"""
from __future__ import annotations

import os
import re
import time

import numpy as np

R = "replications"


def _fn(t):
    return getattr(t, "fn", t)


def _text(out):
    parts = out if isinstance(out, list) else [out]
    return "\n".join(p if isinstance(p, str) else getattr(p, "text", "") for p in parts)


def _call(tool, *a, **kw):
    return _text(_fn(tool)(*a, **kw))


def _params(text):
    """The estimate table of a sima report: name -> (estimate, s.e.)."""
    out = {}
    for m in re.finditer(r"^\s{2}(\S+(?: in ec\d+| <- \S+)?)\s+(-?\d+\.\d+)\s+(-?\d+\.\d+|nan)\b",
                         text, re.M):
        out[m.group(1)] = (float(m.group(2)), float(m.group(3)))
    return out


def _example(M, name, session, work):
    dest = os.path.join(work, session)
    _call(M.load_example, name, session=session, dest=dest)
    return dest


def _sigma(session):
    from sima import session as S
    s = S.get(session)
    return np.asarray(s.fits[s.current].result.sigma, float)


NOT_READY = ("The result is not ready", "job id: `")


def _ready(tool, *a, timeout=7200, **kw):
    """A tool that may answer with a background job (structure, rank_test): the
    same arguments return the same job, or its result once it exists."""
    t0 = time.time()
    while True:
        text = _call(tool, *a, **kw)
        if not any(s in text for s in NOT_READY):
            return text
        if time.time() - t0 > timeout:
            raise TimeoutError(f"{_fn(tool).__name__} did not finish in {timeout} s")
        time.sleep(5)


def _rank_hat(text):
    m = re.search(r"Proposed r-hat[^:]*:\s*(\d+)", text)
    return int(m.group(1)) if m else None


# ------------------------------------------------------------- Tiao and Box

TB_ZEROS = ", ".join([f"phi_InputGasRate[B^{l}]" for l in (4, 5, 6)]
                     + [f"AR{l}[InputGasRate<-CO2]" for l in range(1, 7)]
                     + ["AR1[CO2<-InputGasRate]", "AR2[CO2<-InputGasRate]",
                        "phi_CO2[B^5]", "phi_CO2[B^6]"])


def tiao_box(v, work):
    """Tiao and Box (1981, JASA), §5.2: Box and Jenkins' gas furnace, route V."""
    from sima import mcp_server as M
    from drvarma.identification_mv import stepwise_ar
    N = "v_tiao_box"
    d = _example(M, "tiao_box", N, work)
    data = os.path.join(d, "data", "gas_furnace.csv")
    src = "Tiao & Box (1981), Table 12"
    # M(l): their stepwise autoregression, the routine sima's identify_matrices runs
    X = np.genfromtxt(data, delimiter=",", skip_header=1)[:, -2:]
    Ml = stepwise_ar(X, 11)["M"]
    for l, txt in enumerate(("1650", "665", "31.7", "22.5", "5.6", "12.9", "1.8", "8.0"), 1):
        if l == 6:
            v.add(f"M({l})", src, None, Ml[l - 1], "printed", ref_text=txt, units=2,
                  note="12.85 is half a unit from 12.8 and from 12.9: one unit")
        else:
            v.add(f"M({l})", src, None, Ml[l - 1], "printed", ref_text=txt)
    for l, txt in ((9, "3.5"), (10, "0"), (11, "2.0")):
        v.add(f"M({l})", src, float(txt), Ml[l - 1], "differs",
              note="|S(l)|/|S(l-1)| within 1 % of one: a 1979 program's precision on a "
                   "log near zero; not significant either way")

    _call(M.load_data, N, data, freq=1, start="1000")
    _call(M.characterize, N, set="InputGasRate: lam=1, d=0; CO2: lam=1, d=0")
    _call(M.build_univariate, N, route="V")
    _call(M.run_gate, N)
    im = _call(M.identify_matrices, N, nlags=11)
    v.claim("the last significant M(l) is at l = 6: an AR(6)", src,
            "last significant M(l) is at l = 6" in im, "sima's reading of the M(l) table")

    p6 = _params(_call(M.estimate, N, 6, 0))
    se = "within a quarter of the paper's s.e.; their series centred, sima estimates the means"
    v.add("VAR(6): φ₁₁(1), the gas on its own lag", "Tiao & Box (1981), (5.6)", 1.93,
          p6["phi_InputGasRate[B^1]"][0], "close", tol=0.25 * 0.06, note=se)
    st6 = _ready(M.structure, N)
    v.claim("no feedback at AR(6): the CO2 does not enter the gas equation",
            "Tiao & Box (1981), §5.2",
            re.search(r"CO2 -> InputGasRate\s+LR = [\d.]+, df \d+, p [\d.]+\s*$", st6, re.M)
            is not None, "the LR of dropping it is not rejected at 5 %")

    _call(M.estimate, N, 2, 0)
    st2 = _ready(M.structure, N)
    m = re.search(r"CO2 -> InputGasRate\s+LR = ([\d.]+), df (\d+), p ([\d.]+)\s*\*", st2)
    v.claim("the spurious feedback at AR(2)", "Tiao & Box (1981), Table 14", m is not None,
            f"CO2 -> gas at AR(2): LR {m.group(1)}, df {m.group(2)}" if m else "not found",
            value=float(m.group(1)) if m else None)

    r = _params(_call(M.estimate, N, 6, 0, zeros=TB_ZEROS))
    two = "no s.e. printed: two units of the last digit; their series centred"
    src57 = "Tiao & Box (1981), (5.7)"
    for name, ref in (("phi_InputGasRate[B^1]", 1.98), ("phi_InputGasRate[B^2]", -1.38),
                      ("phi_InputGasRate[B^3]", 0.35), ("phi_CO2[B^1]", 1.53),
                      ("phi_CO2[B^2]", -0.58), ("phi_CO2[B^3]", -0.14),
                      ("AR3[CO2<-InputGasRate]", -0.53)):
        v.add(f"restricted AR(6): {name}", src57, ref, r[name][0], "close", tol=0.02,
              note=two if name != "AR3[CO2<-InputGasRate]" else "the delay of three periods")
    Sg = _sigma(N) / 1e4
    for i, (nm, ref) in enumerate((("gas", 0.0359), ("CO2", 0.0561))):
        v.add(f"restricted AR(6): Var(a) of the {nm}", src57, ref, Sg[i, i], "close", tol=0.03,
              rel=True, note="sima's variances ×10⁻⁴ (its scale); the paper's divisor "
                             "of Σ̂ is not stated")


# ---------------------------------------------------- Lütkepohl and Poskitt

LP_VAR_ZEROS = ("phi_KansasCity[B^1], AR1[Buffalo<-KansasCity], "
                "AR1[Minneapolis<-KansasCity], AR1[KansasCity<-Buffalo]")
LP_MA_ZEROS = ("theta_KansasCity[B^1], MA1[Buffalo<-KansasCity], "
               "MA1[Minneapolis<-KansasCity], MA1[KansasCity<-Buffalo]")
LP_SHIFT = 27.63          # their log det on the differences of the logs; sima's, ×100


def lutkepohl_poskitt(v, work):
    """Lütkepohl and Poskitt (1996), §4.1, Tables 1 and 2: the flour prices."""
    from sima import mcp_server as M
    N = "v_lutkepohl_poskitt"
    d = _example(M, "lutkepohl_poskitt", N, work)
    _call(M.load_data, N, os.path.join(d, "data", "flour_prices.csv"))
    _call(M.characterize, N,
          set="Buffalo: lam=0, d=1; Minneapolis: lam=0, d=1; KansasCity: lam=0, d=1")
    _call(M.build_univariate, N, route="V")
    _call(M.run_gate, N)
    ech = _call(M.identify_echelon, N, max_index=6)
    v.claim("HQ chooses the indices (0, 0, 0)", "Lütkepohl & Poskitt (1996), Table 1",
            "HQ would choose (0, 0, 0)" in ech or "HQ agrees" in ech,
            "n_max 6, as theirs")

    t2 = "Lütkepohl & Poskitt (1996), Table 2"
    shift = f"their log det + {LP_SHIFT} (sima works on 100 × the differences)"
    _call(M.estimate, N, indices="1, 1, 1")
    v.add("unrestricted (1, 1, 1): log|Σ̃|", t2, 4.725, np.log(np.linalg.det(_sigma(N))),
          "close", tol=0.05, note=shift + "; an overfitted optimum: the three own MAs "
                                        "outside the unit circle, on the wall")

    var = _params(_call(M.estimate, N, 1, 0, zeros=LP_VAR_ZEROS))
    names_var = ("phi_Buffalo[B^1]", "AR1[Buffalo<-Minneapolis]",
                 "AR1[Minneapolis<-Buffalo]", "phi_Minneapolis[B^1]",
                 "AR1[KansasCity<-Minneapolis]")
    q = "within a quarter of the paper's s.e."
    for nm, (ref, s) in zip(names_var, ((-0.88, 0.18), (1.02, 0.19), (-0.44, 0.18),
                                        (0.62, 0.19), (0.25, 0.10))):
        v.add(f"restricted VAR(1): {nm}", t2, ref, var[nm][0], "close", tol=0.25 * s, note=q)
    v.add("restricted VAR(1): log|Σ̃|", t2, 4.985, np.log(np.linalg.det(_sigma(N))),
          "close", tol=0.02, note=shift)

    ma = _params(_call(M.estimate, N, 0, 1, zeros=LP_MA_ZEROS))
    names_ma = ("theta_Buffalo[B^1]", "MA1[Buffalo<-Minneapolis]",
                "MA1[Minneapolis<-Buffalo]", "theta_Minneapolis[B^1]",
                "MA1[KansasCity<-Minneapolis]")
    tr = q + "; their (I + M₁B) translated: Θ = −M₁"
    for nm, (ref, s) in zip(names_ma, ((-0.90, 0.20), (1.06, 0.20), (-0.45, 0.20),
                                       (0.67, 0.21), (0.28, 0.10))):
        v.add(f"restricted MA(1): {nm}", t2, -ref, ma[nm][0], "close", tol=0.25 * s, note=tr)
    v.add("restricted MA(1): log|Σ̃|", t2, 5.004, np.log(np.linalg.det(_sigma(N))),
          "close", tol=0.03, note=shift)


# ---------------------------------------------------------- Jenkins and Alavi

def jenkins_alavi(v, work):
    """Jenkins and Alavi (1981), §6.3, Table VIII: muskrat and mink."""
    import json
    from sima import mcp_server as M
    N = "v_jenkins_alavi"
    d = _example(M, "jenkins_alavi", N, work)
    files = [os.path.join(d, "art", "MUSKRAT_m03.pre"), os.path.join(d, "art", "MINK_m02.pre")]
    _call(M.load_pre, N, json.dumps(files))
    _call(M.run_gate, N)
    _call(M.estimate, N, 2, 0, False, links="MUSKRAT<-MINK, MINK<-MUSKRAT", start="preliminary")
    fu = _call(M.forecast_uncertainty, N, horizon=3, estwin=48)
    rows = {int(m.group(1)): [float(x) for x in m.group(2, 3, 4, 5)]
            for m in re.finditer(r"^\s+(\d)\s+([\d.]+)\s+([\d.]+)\*?\s+([\d.]+)\s+([\d.]+)\*?",
                                 fu, re.M)}
    src = "Jenkins & Alavi (1981), Table VIII"
    uni = {"muskrat": ("25.6", "38.6", "40.8"), "mink": ("25.9", "31.8", "32.9")}
    biv = {"muskrat": ("19.2", "32.7", "41.9"), "mink": ("24.2", "31.2", "34.1")}
    note = ("art's univariate models refitted on 48 observations, not their (6.10)-(6.11): "
            "the coefficients differ by up to .06")
    for j, s in enumerate(("muskrat", "mink")):
        for l in (1, 2, 3):
            v.add(f"univariate V({l}), {s}", src, float(uni[s][l - 1]), rows[l][2 * j],
                  "close", tol=0.02, rel=True, note=note)
        for l in (1, 2, 3):
            v.add(f"bivariate V({l}), {s}", src, float(biv[s][l - 1]), rows[l][2 * j + 1],
                  "differs", note="sima keeps the full univariate operators on the "
                                  "diagonal; their (6.12) was simplified")


# -------------------------------------------------------- the cointegrated ones

def johansen_juselius(v, work):
    """Johansen and Juselius (1990): the Danish money demand, r = 1 on theory."""
    from sima import mcp_server as M
    N = "v_johansen_juselius"
    _example(M, "johansen_juselius", N, work)
    _call(M.run_gate, N)
    _call(M.prepare_vec, N, purpose="long run", p=2, case="2")
    b = _params(_call(M.estimate_vec, N, r=1, normalise_on="LRM",
                      theory="atsw-validate: Johansen and Juselius' r = 1"))
    src = "Johansen & Juselius (1990)"
    note = ("within atsw's s.e.: their estimator is Johansen's (conditional) with centred "
            "seasonal dummies for every series; sima's is exact ML with each series' own")
    for s, ref in (("LRY", 1.03), ("IBO", -5.21), ("IDE", 4.22)):
        est, se = b[f"{s} in ec1"]
        v.add(f"the money demand: LRM on {s}", src, ref, -est, "close", tol=se, note=note)


def flour_prices(v, work):
    """Tiao and Tsay (1989), §6.1: the contrast between the three markets."""
    from sima import mcp_server as M
    N = "v_flour_prices"
    _example(M, "flour_prices", N, work)
    _call(M.run_gate, N)
    can = _call(M.canonical_analysis, N)
    m = re.search(r"^\s+1\s+([\d.]+)\s+([\d.]+)\s+", can, re.M)
    v.add("the root of the contrast between markets", "Tiao & Tsay (1989), §6.1", 0.88,
          float(m.group(2)), "close", tol=0.02,
          note="Box and Tiao's canonical √λ of the least predictable component against "
               "their fitted AR(1)")


def martin_manjon_treadway(v, work):
    """Martín Manjón and Treadway (1997): the Fed controls one of two rates."""
    from sima import mcp_server as M
    N = "v_martin_manjon_treadway"
    _example(M, "martin_manjon_treadway", N, work)
    _call(M.run_gate, N)
    _call(M.prepare_vec, N, purpose="long run", p=4)
    t = _call(M.estimate_vec, N, r=1, normalise_on="R3",
              theory="atsw-validate: the paper's r = 1")
    m = re.search(r"E\[W\] vector:\s*\n(?:\s*-?[\d.]+\s*\n)*?\s*(-?\d+\.\d+)\s*\ndelta", t)
    src = "Martín Manjón & Treadway (1997)"
    if m:
        v.add("the constant of R3, μ (%)", src, None, float(m.group(1)) / 100, "printed",
              ref_text="-0.89", note="sima's rates ×100")
    b = _params(t)
    for s, ref in (("R0T", 0.48), ("R30", 0.63)):
        v.add(f"R3 on {s}", src, ref, -b[f"{s} in ec1"][0], "differs",
              note="the scanned table is hard to read (about .48 and .63), and the example "
                   "uses the whole regime, 1985-2008, not the paper's 1985-95")


# ------------------------------------------------------------- --full: ranks

def ranks(v, work):
    """The rank by sima's bootstrap (B = 499): cached on linux-x86_64."""
    from sima import mcp_server as M
    cases = (
        ("lutkepohl_e1", dict(p=2, case="2"), 1, "Lütkepohl (2005), E1",
         "one cointegrating relation", None),
        ("martin_manjon_treadway", dict(p=4), 1, "Martín Manjón & Treadway (1997)",
         "CI(1,1): one relation", None),
        ("johansen_juselius", dict(p=2, case="2"), 1, "Johansen & Juselius (1990)",
         "r = 1 by the asymptotic trace test",
         "the exact-likelihood test calibrated by bootstrap does not confirm r = 1 at 5 %: "
         "the asymptotic critical values are too small at n = 55"),
        ("flour_prices", dict(p=2, case="pre"), 1, "Tiao & Tsay (1989)",
         "a stationary contrast between markets",
         "a reading is not a test: with n = 99 a root of .87 is hard to tell from 1"),
    )
    for ex, kw, paper, src, what, why in cases:
        N = f"v_rank_{ex}"
        _example(M, ex, N, work)
        _call(M.run_gate, N)
        _call(M.prepare_vec, N, purpose="long run", **kw)
        t0 = time.time()
        rk = _rank_hat(_ready(M.rank_test, N, B=499))
        dt = time.time() - t0
        if why is None:
            v.claim(f"{ex}: the rank, r̂ = {paper}", src, rk == paper,
                    f"{what}; sima's bootstrap proposes r̂ = {rk} ({dt:.0f} s)", value=rk)
        else:
            v.add(f"{ex}: the rank", src, paper, rk, "differs", note=why)


CASES = [
    ("Tiao and Box (1981): the gas furnace", tiao_box),
    ("Lütkepohl and Poskitt (1996): the echelon form", lutkepohl_poskitt),
    ("Jenkins and Alavi (1981): muskrat and mink", jenkins_alavi),
    ("Johansen and Juselius (1990): the money demand", johansen_juselius),
    ("Tiao and Tsay (1989): the flour prices", flour_prices),
    ("Martín Manjón and Treadway (1997): the term structure", martin_manjon_treadway),
]


def run(v, work, full=False):
    os.environ.setdefault("MPLBACKEND", "Agg")
    for title, f in CASES:
        v.step(R, title, lambda vv, f=f: f(vv, work))
    if full:
        v.step(R, "The ranks by bootstrap (--full)", lambda vv: ranks(vv, work))
