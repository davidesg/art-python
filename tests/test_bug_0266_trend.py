"""BUG-0266: the deterministic linear trend the engine has is offered by
confirm_and_estimate (`trend=True`, like `easter`), compare_versions labels it
without a date, and it is refused with a difference."""
import asyncio
import os
import shutil
import subprocess
import sys

import pytest

pytest.importorskip("fue")
os.environ.setdefault("ART_NO_VIEWER", "1")

import art.mcp_server as m

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
REPRO = os.path.join(ROOT, "bugs", "BUG-0266-repro")


def _call(tool, **kw):
    out = asyncio.run(m.mcp.call_tool(tool, kw))
    items = out[0] if isinstance(out, tuple) else out
    return "\n".join(getattr(c, "text", "") or "" for c in items)


def test_bug_0266_repro_passes():
    r = subprocess.run([sys.executable, os.path.join(REPRO, "repro.py")],
                       capture_output=True, text=True, timeout=900,
                       env={**os.environ, "PYTHONPATH": os.path.join(ROOT, "src"),
                            "ART_NO_VIEWER": "1"})
    assert r.returncode == 0, r.stdout[-2000:] + r.stderr[-2000:]
    assert "CERRADO" in r.stdout


@pytest.fixture(scope="module")
def estimado(tmp_path_factory):
    """AR(1) with mean and trend=True on the series of the report, d=0."""
    d = str(tmp_path_factory.mktemp("b266"))
    inp = os.path.join(d, "REL.inp")
    shutil.copy(os.path.join(REPRO, "REL_ramp.inp"), inp)
    out = os.path.join(d, "REL_t.inp")
    txt = _call("confirm_and_estimate", inp_path=inp, output_path=out, p=1, q=0,
                lam=0.0, d=0, D=0, estimate_mu=True, trend=True,
                guion_path=os.path.join(d, "guion.json"))
    return d, out, txt


def test_trend_true_gives_the_model_of_the_report(estimado):
    """The ramp at the first observation of the session: l = -238.817,
    omega = -0.5649 (0.1636)."""
    _d, out, txt = estimado
    import fue
    _, mod = fue.load(out)
    assert [i.type for i in mod.interventions] == ["trend"]
    _, fit = fue.load(os.path.splitext(out)[0] + ".pre")
    fit.fit()
    assert fit.loglik == pytest.approx(-238.817, abs=2e-3)
    assert fit.params[0] == pytest.approx(-0.5649, abs=2e-3)      # the trend's omega


def test_the_trend_is_said_in_the_forecast_warning_without_zivot_andrews(estimado):
    _d, _out, txt = estimado
    assert "TENDENCIA DETERMINISTA EN EL NIVEL" in txt
    assert "Zivot-Andrews" not in txt


def test_trend_is_added_once_on_a_base_pre(estimado):
    d, out, _ = estimado
    pre = os.path.splitext(out)[0] + ".pre"
    out2 = os.path.join(d, "REL_t2.inp")
    _call("confirm_and_estimate", inp_path=out, output_path=out2, p=1, q=0,
          base_pre_path=pre, estimate_mu=True, trend=True,
          guion_path=os.path.join(d, "guion.json"))
    import fue
    _, mod = fue.load(out2)
    assert [i.type for i in mod.interventions] == ["trend"]


@pytest.mark.parametrize("dd, DD", [(1, 0)])
def test_trend_with_a_difference_is_refused(tmp_path, dd, DD):
    inp = str(tmp_path / "REL.inp")
    shutil.copy(os.path.join(REPRO, "REL_ramp.inp"), inp)
    txt = _call("confirm_and_estimate", inp_path=inp,
                output_path=str(tmp_path / "x.inp"), p=1, q=0, lam=0.0, d=dd,
                D=DD, trend=True)
    assert "estimate_mu=True" in txt and "trend=True con d=1" in txt
    assert not os.path.exists(str(tmp_path / "x.inp"))


def test_spec_diff_labels_dateless_terms_without_a_date():
    a = {"interventions": [{"type": "ramp", "date": "1730"}]}
    b = {"interventions": [{"type": "trend"}, {"type": "easter"}]}
    assert m._spec_diff(a, b) == ["+easter", "+trend", "−ramp(1730)"]
