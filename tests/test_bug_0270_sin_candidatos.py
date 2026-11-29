"""BUG-0270: with d = 2 and an isolated extreme there is no configuration of
level steps; the tools say so instead of raising."""
import os
import subprocess
import sys

from art.configuracion import (SIN_CANDIDATOS, arranques_candidatos,
                               describe_configuraciones, evalua_configuraciones)

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def test_d2_and_an_isolated_extreme_give_no_candidate():
    z = [0.1] * 20
    z[10] = -3.9
    assert arranques_candidatos(z, [10], d=2) == []
    assert arranques_candidatos(z, [10], d=1) == [(10, 1)]


def test_no_candidates_is_described_not_raised():
    import fue
    import numpy as np
    rng = np.random.default_rng(3)
    y = np.cumsum(np.cumsum(rng.standard_normal(80))) + 100.0
    m = fue.Model(fue.TimeSeries(y.tolist(), freq=1, start=(1900, 1), name="S"),
                  d=2, mu=0.0, estimate_mu=False, refactor=1.0)
    m.fit()
    conj = evalua_configuraciones(m, [], d=2)
    assert conj.candidatos == [] and conj.mejor is None
    d = describe_configuraciones(conj)
    assert SIN_CANDIDATOS in d.summary and d.data["sin_candidatos"] is True


def test_bug_0270_repro_passes():
    r = subprocess.run([sys.executable, os.path.join(ROOT, "bugs", "BUG-0270-repro", "repro.py")],
                       capture_output=True, text=True, timeout=900,
                       env={**os.environ, "PYTHONPATH": os.path.join(ROOT, "src"),
                            "ART_NO_VIEWER": "1"})
    assert r.returncode == 0, r.stdout[-2000:] + r.stderr[-2000:]
    assert "CERRADO" in r.stdout
