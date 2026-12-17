"""BUG-0275: the LR of two nested models is written as a test in the guion,
in the entry of the richer model, by the tool that computed it."""
import asyncio
import json
import os
import shutil
import subprocess
import sys

import pytest

os.environ["ART_NO_VIEWER"] = "1"
import art.mcp_server as m   # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
REPRO = os.path.join(ROOT, "bugs", "BUG-0275-repro")


def _call(tool, **kw):
    out = asyncio.run(m.mcp.call_tool(tool, kw))
    items = out[0] if isinstance(out, tuple) else out
    return "\n".join(getattr(c, "text", "") for c in items)


@pytest.fixture(scope="module")
def caso(tmp_path_factory):
    d = str(tmp_path_factory.mktemp("bug0275"))
    g = os.path.join(d, "guion.json")
    for n in ("SYN_m00", "SYN_m01"):
        shutil.copy(os.path.join(REPRO, n + ".inp"), d)
        _call("estimate_and_diagnose", inp_path=os.path.join(d, n + ".inp"),
              output_path=os.path.join(d, n.replace("SYN_", "") + ".inp"),
              base_pre_path=(os.path.join(d, "m00.pre") if n == "SYN_m01" else ""),
              guion_path=g, guion_name=n, guion_decision="test BUG-0275")
    return d, g, os.path.join(d, "m00.inp"), os.path.join(d, "m01.inp")


def _contrastes(g):
    return {e["name"]: e.get("contrastes") or [] for e in json.load(open(g))["entries"]}


def test_the_lr_is_a_row_of_the_richer_model(caso):
    d, g, a, b = caso
    t = _call("compare_versions", inp_path_a=a, inp_path_b=b, guion_path=g)
    assert "registrados en el guion" in t
    c = _contrastes(g)
    assert c["SYN_m00"] == []
    fila = c["SYN_m01"][-1]
    assert fila["contraste"] == "LR anidado" and fila["nombre_estadistico"] == "LR"
    assert fila["gl"] == 1 and fila["restringido"] == "m00.inp"
    # the statistic is the one of the exact likelihoods, not of rounded ones
    assert fila["estadistico"] == pytest.approx(
        2 * (fila["loglik"] - fila["loglik_restringido"]), abs=1e-9)
    assert fila["estadistico"] == pytest.approx(7.037, abs=5e-3)
    assert fila["critico"] == pytest.approx(3.8415, abs=1e-3)
    assert "se rechaza H0" in fila["veredicto"] and "1781" in fila["hipotesis"]


def test_the_order_of_the_arguments_does_not_matter(caso):
    d, g, a, b = caso
    antes = len(_contrastes(g)["SYN_m01"])
    _call("compare_versions", inp_path_a=b, inp_path_b=a, guion_path=g)
    c = _contrastes(g)
    # repeated, it ADDS a run; and it is still the richer model that holds it
    assert len(c["SYN_m01"]) == antes + 1 and c["SYN_m00"] == []
    assert c["SYN_m01"][-1]["restringido"] == "m00.inp"


def test_a_model_with_itself_writes_nothing(caso):
    d, g, a, b = caso
    antes = _contrastes(g)
    _call("compare_versions", inp_path_a=a, inp_path_b=a, guion_path=g)
    assert _contrastes(g) == antes


def test_bug_0275_repro_passes():
    r = subprocess.run([sys.executable, os.path.join(REPRO, "repro.py")],
                       capture_output=True, text=True, timeout=900,
                       env={**os.environ, "PYTHONPATH": os.path.join(ROOT, "src"),
                            "ART_NO_VIEWER": "1"})
    assert r.returncode == 0, r.stdout[-2000:] + r.stderr[-2000:]
    assert "CERRADO" in r.stdout
