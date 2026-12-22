"""Table 1: accuracy against external oracles.

statsmodels runs live; R's values are stored (data/r_reference.json, made by
r/reference.R), so a reviewer does not need R. TASTE is compared privately.

Exact or not (checked 22-Dec-2026; docs/ESTUDIO-atsw-validate.md §3.2):
  statsmodels  SARIMAX and VARMAX: exact (Kalman, stationary start) -> equal
  R arima      method = "ML": exact (Kalman); on the differenced series  -> equal
  R urca       Johansen: conditional                                    -> close
  MTS VMAe     exact, pure VMA; its optimiser stops short               -> close
  statsmodels VECM: Johansen, conditional                               -> close
"""
from __future__ import annotations

import csv
import json
import os
import re

import numpy as np

from . import DATA, EXAMPLES

O = "oracles"


def _airline_series():
    with open(os.path.join(DATA, "airline_serie_G.csv"), newline="") as f:
        rows = list(csv.reader(f))[1:]
    return np.array([float(r[1]) for r in rows])


def _wti_cpi():
    out = []
    for name in ("WTI.csv", "IPC_ES.csv"):
        with open(os.path.join(EXAMPLES, name), newline="") as f:
            out.append([float(r[1]) for r in list(csv.reader(f))[1:]])
    return np.column_stack(out)


def _r():
    with open(os.path.join(DATA, "r_reference.json"), encoding="utf-8") as f:
        return json.load(f)


def _airline_ma(t, T):
    """(1 - tB)(1 - TB^12) as the MA coefficients of Box and Jenkins' sign."""
    th = np.zeros(13)
    th[0], th[11], th[12] = t, T, -t * T
    return th


# ---------------------------------------------------------------- the airline

def airline(v):
    """Box and Jenkins' series G, (0,1,1)(0,1,1)_12 on log z.

    The book (5th ed., Box, Jenkins, Reinsel and Ljung 2015, sec. 9.2, pp.
    322-323) prints two estimates: its own, least squares (the unconditional sum
    of squares with back-forecasts: an approximation to maximum likelihood,
    without the determinant), and the exact likelihood of the R output it
    reproduces, with R's sign. Both are reproduced here.
    """
    import fue
    from fue.elfvarma import elf_scalar
    from scipy.optimize import minimize

    z = _airline_series()
    m = fue.Model(fue.TimeSeries(z, freq=12), d=1, D=1, boxlam=0.0, refactor=1.0,
                  ma=[[0.4]], ma_free=[[True]], ma_s=[[0.6]], ma_s_free=[[True]],
                  estimate_mu=False)
    m.fit()
    r = m._result
    th, Th = m.ma[0][0], m.ma_s[0][0]
    se = np.asarray(r.std_errors, float)

    bj = "Box & Jenkins (BJRL 2015, p. 323, R output)"
    note = "exact ML; the book prints R's -θ, translated"
    v.add("θ", bj, None, th, "printed", ref_text="0.4018", note=note)
    v.add("Θ", bj, None, Th, "printed", ref_text="0.5569", note=note)
    v.add("s.e. θ", bj, None, se[0], "printed", ref_text="0.0896")
    v.add("s.e. Θ", bj, None, se[1], "printed", ref_text="0.0731")
    v.add("σ²", bj, None, r.sigma2, "printed", ref_text="0.001348")
    v.add("logL", bj, None, m.loglik, "printed", ref_text="244.7")

    # their own estimator: minimise the quadratic form S(θ, Θ) of the exact
    # likelihood alone, without the determinant (fue's AS 311 returns both)
    y = np.log(z)
    w = (y[13:] - y[12:-1]) - (y[1:-12] - y[:-13])
    n = len(w)

    def S(p):
        _, f1, _, _, ifault = elf_scalar(n, 0, 13, np.zeros(0), _airline_ma(*p), w)
        return f1 if ifault == 0 else 1e10

    ls = minimize(S, [th, Th], method="Nelder-Mead",
                  options=dict(xatol=1e-10, fatol=1e-15, maxiter=4000))
    bjl = "Box & Jenkins (BJRL 2015, p. 322, least squares)"
    lnote = "their estimator: the unconditional sum of squares, no determinant"
    v.add("θ (least squares)", bjl, None, ls.x[0], "printed", ref_text="0.40", note=lnote)
    v.add("Θ (least squares)", bjl, None, ls.x[1], "printed", ref_text="0.61", note=lnote)
    v.add("σ² (least squares)", bjl, None, ls.fun / n, "printed", ref_text="1.34e-3")

    # statsmodels, live: exact; its default stopping is loose and its default
    # standard errors are the OPG's, so BFGS with gtol 1e-10 and cov_type="approx"
    import statsmodels.api as sm
    s = sm.tsa.SARIMAX(y, order=(0, 1, 1), seasonal_order=(0, 1, 1, 12)).fit(
        disp=0, method="bfgs", maxiter=2000, gtol=1e-10, cov_type="approx")
    sn = "statsmodels SARIMAX"
    tr = "−θ translated; BFGS gtol 1e-10"
    v.add("θ", sn, -s.params[0], th, tol=1e-5, note=tr)
    v.add("Θ", sn, -s.params[1], Th, tol=1e-5, note=tr)
    v.add("s.e. θ", sn, s.bse[0], se[0], tol=1e-3, rel=True, note='cov_type="approx"')
    v.add("s.e. Θ", sn, s.bse[1], se[1], tol=1e-3, rel=True, note='cov_type="approx"')
    v.add("logL", sn, s.llf, m.loglik, tol=1e-6)

    R = _r()["airline"]
    rn = "R arima (stored)"
    rnote = 'method="ML" on ∇∇₁₂ log z; −θ translated'
    v.add("θ", rn, -R["ma1"], th, tol=1e-5, note=rnote)
    v.add("Θ", rn, -R["sma1"], Th, tol=1e-5, note=rnote)
    v.add("s.e. θ", rn, R["se"][0], se[0], tol=1e-3, rel=True)
    v.add("s.e. Θ", rn, R["se"][1], se[1], tol=1e-3, rel=True)
    v.add("logL", rn, R["loglik"], m.loglik, tol=1e-6,
          note="with the differences inside the model R's diffuse start adds 3e-3")


# ------------------------------------------------- VARMA: the same parameter point

def _varmax_point(vm, Phi, Theta, mu, Sigma):
    """drvarma's parameters as VARMAX's vector, by name.

    drvarma writes (w - mu) = sum Phi_l (w - mu) + a - sum Theta_l a; VARMAX an
    intercept c = (I - sum Phi_l) mu and the MA with a positive sign (-Theta).
    """
    k = len(mu)
    c = (np.eye(k) - sum(Phi, np.zeros((k, k)))) @ np.asarray(mu, float)
    L = np.linalg.cholesky(np.asarray(Sigma, float))
    out = []
    for name in vm.param_names:
        if name.startswith("intercept.y"):
            out.append(c[int(name[11:]) - 1])
        elif m := re.fullmatch(r"L(\d+)\.e\(y(\d+)\)\.y(\d+)", name):
            l, j, i = map(int, m.groups())
            out.append(-Theta[l - 1][i - 1, j - 1])
        elif m := re.fullmatch(r"L(\d+)\.y(\d+)\.y(\d+)", name):
            l, j, i = map(int, m.groups())
            out.append(Phi[l - 1][i - 1, j - 1])
        elif m := re.fullmatch(r"sqrt\.var\.y(\d+)", name):
            i = int(m.group(1)) - 1
            out.append(L[i, i])
        elif m := re.fullmatch(r"sqrt\.cov\.y(\d+)\.y(\d+)", name):
            j, i = int(m.group(1)) - 1, int(m.group(2)) - 1
            out.append(L[i, j])
        else:
            raise ValueError(f"VARMAX parameter not mapped: {name}")
    return np.array(out)


def _same_point(model):
    """VARMAX's exact logL at drvarma's optimum, on the series drvarma fits."""
    from statsmodels.tsa.statespace.varmax import VARMAX
    w = np.asarray(model._w, float)
    vm = VARMAX(w, order=(model.p, model.q), trend="c")
    Phi = [np.asarray(x, float) for x in model.phi] if model.p else []
    Theta = [np.asarray(x, float) for x in model.theta] if model.q else []
    return vm.loglike(_varmax_point(vm, Phi, Theta, np.ravel(model.mu), model.sigma))


def _same_point_rows(v, label, m):
    """The same point, and what AS 311's truncation costs.

    drvarma reports the logL of AS 311 with XITOL = 1e-3 (Mauricio 1997; the C's
    value too): the Xi sequence of a model with an MA part is truncated there.
    Evaluated with XITOL = 1e-10 it is the exact likelihood VARMAX computes.
    """
    from drvarma import elfvarma_py as E
    ref = _same_point(m)
    if not m.q:
        v.add(f"logL, {label}", "statsmodels VARMAX", ref, m.loglik, tol=1e-6,
              note="the same parameter point: μ → c = (I − ΣΦ)μ")
        return
    fine = E.elf_varma(np.asarray(m._w, float), np.ravel(m.mu), np.asarray(m.phi, float),
                       np.asarray(m.theta, float), np.asarray(m.sigma, float),
                       xitol=1e-10)[0]
    v.add(f"logL, {label}, AS 311 with XITOL 1e-10", "statsmodels VARMAX", ref, fine,
          tol=1e-6, note="the same parameter point: μ → c = (I − ΣΦ)μ, −Θ")
    v.add(f"logL, {label}, as reported (XITOL 1e-3)", "statsmodels VARMAX", ref, m.loglik,
          "close", tol=1e-5, note="AS 311 truncates its Ξ sequence at XITOL = 1e-3, "
                                  "the engine's default and the C's")


def varma_real(v):
    import drvarma
    Y = _wti_cpi()
    for p, q in ((1, 0), (1, 1)):
        m = drvarma.Model(drvarma.MultiSeries(Y, names=["WTI", "CPI"]), lam=0.0, d=1,
                          scale=100.0, p=p, q=q, include_mean=True)
        m.fit()
        _same_point_rows(v, f"VARMA({p},{q}), at drvarma's optimum", m)


def varma_simulated(v):
    import drvarma
    from drvarma import datasets as D
    for c in D.varma_cases():
        if c["name"] not in ("var1_m2", "var2_m3", "varma11_m2", "fullsigma_m3"):
            continue
        p, q = len(c["phi"]), len(c["theta"])
        ms = D.simulate_varma(c["phi"], c["theta"] or None, c["sigma"], n=300,
                              mu=c["mu"], seed=20261222)
        m = drvarma.Model(ms, lam=1.0, d=0, scale=1.0, p=p, q=q, include_mean=True)
        m.fit()
        _same_point_rows(v, f"{c['name']} (VARMA({p},{q}), k = {len(c['mu'])}), simulated", m)


def diagonal(v):
    """A diagonal VARMA with a diagonal Σ is the univariate models side by side."""
    import drvarma
    import fue
    Y = _wti_cpi()
    m = drvarma.Model(drvarma.MultiSeries(Y, names=["WTI", "CPI"]), lam=0.0, d=1,
                      scale=100.0, p=1, q=1, include_mean=True,
                      diag_ar=True, diag_ma=True, diag_cov=True)
    m.fit()
    tot = 0.0
    for j in range(2):
        u = fue.Model(fue.TimeSeries(Y[:, j], freq=12), d=1, boxlam=0.0, refactor=100.0,
                      ar=[[0.3]], ar_free=[[True]], ma=[[0.1]], ma_free=[[True]],
                      estimate_mu=True)
        u.fit()
        tot += u.loglik
    v.add("logL, diagonal VARMA(1,1) = sum of the two ARMA(1,1)", "fue (two univariate fits)",
          tot, m.loglik, tol=1e-5, note="two optimisers; WTI and CPI, 100·∇ln")


# ------------------------------------------------------------- the VEC, Johansen

def vec_johansen(v):
    """Lütkepohl's E1, r = 1, p = 2, the constant in the relation (drvec's case 2).

    Johansen's estimator is conditional on the first observations and drvec's is
    the exact likelihood: close, not equal.
    """
    import sima
    import drvec
    from statsmodels.tsa.vector_ar.vecm import VECM
    import tempfile

    e1 = os.path.join(os.path.dirname(sima.__file__), "material", "examples",
                      "lutkepohl_e1", "art")
    pre = [os.path.join(e1, f"e1{s}.pre") for s in ("invest", "income", "cons")]
    r = drvec.fit(pre, 2, 0, 1, case=2, folder=tempfile.mkdtemp(prefix="vec-"))
    b = np.asarray(r.beta, float).ravel()
    a = np.asarray(r.alpha, float).ravel()
    b, a = b / b[2], a * b[2]                        # normalised on cons
    X = np.asarray(r.data.raw, float)
    j = VECM(X, k_ar_diff=1, coint_rank=1, deterministic="ci").fit()
    jb = j.beta.ravel()
    ja = j.alpha.ravel() * jb[2]
    jb = jb / jb[2]
    R = _r()["johansen_e1_case2"]["beta"]
    why = "Johansen is conditional, drvec exact ML"
    for i, s in enumerate(("invest", "income")):
        v.add(f"β[{s}] (normalised on cons)", "statsmodels VECM (Johansen)", jb[i], b[i],
              "close", tol=0.02, note=why)
        v.add(f"β[{s}] (normalised on cons)", "R urca::ca.jo (stored)", R[i], b[i],
              "close", tol=0.02, note=why)
    for i, s in enumerate(("invest", "income", "cons")):
        v.add(f"α[{s}]", "statsmodels VECM (Johansen)", ja[i], a[i], "close", tol=0.02,
              note=why)


# ---------------------------------------------------------------- MTS, VMAe

def vma_mts(v):
    """R's only exact multivariate estimator (MTS::VMAe, pure VMA).

    MTS writes the MA as Tiao and Box do (no translation). It returns no logL:
    both points are scored by VARMAX's exact likelihood.
    """
    import drvarma
    from statsmodels.tsa.statespace.varmax import VARMAX
    Y = _wti_cpi()
    m = drvarma.Model(drvarma.MultiSeries(Y, names=["WTI", "CPI"]), lam=0.0, d=1,
                      scale=100.0, p=0, q=1, include_mean=True)
    m.fit()
    R = _r()["vmae_wti_cpi"]
    Th = np.asarray(R["Theta"], float).reshape(2, 2)
    T = np.asarray(m.theta[0], float)
    for i in range(2):
        for k in range(2):
            v.add(f"Θ[{i + 1},{k + 1}], VMA(1)", "R MTS::VMAe (stored)", Th[i, k], T[i, k],
                  "close", tol=2e-2, rel=True,
                  note="MTS stops short of the optimum (below)")
    vm = VARMAX(np.asarray(m._w, float), order=(0, 1), trend="c")
    at_mts = vm.loglike(_varmax_point(vm, [], [Th], R["mu"],
                                      np.asarray(R["Sigma"], float).reshape(2, 2)))
    gap = m.loglik - at_mts
    v.add("exact logL at MTS's point (VARMAX) and at atsw's", "R MTS::VMAe, scored by VARMAX",
          at_mts, m.loglik, "close", tol=1e-2,
          note=(f"atsw's point is higher by {gap:.1e}: MTS stops short" if gap > 0
                else f"MTS's point is higher by {-gap:.1e}"))


def taste(v):
    v.private("transfer functions, seven cases including twelve inputs",
              "TASTE (UCM, 1987–2001)",
              "compared privately: no script and no output published")


CASES = [
    ("Box and Jenkins, series G: the airline", airline),
    ("VARMA on WTI and CPI: the same parameter point", varma_real),
    ("VARMA, simulated: the same parameter point", varma_simulated),
    ("A diagonal VARMA is its univariate models", diagonal),
    ("The VEC of Lütkepohl's E1 against Johansen", vec_johansen),
    ("R's exact VMA (MTS::VMAe)", vma_mts),
    ("Transfer functions (drtran) against TASTE", taste),
]


def run(v, work):
    for title, f in CASES:
        v.step(O, title, f)
