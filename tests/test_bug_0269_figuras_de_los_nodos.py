"""BUG-0269: the figure the analyst looked at in a node of the guided lane
(Box-Cox, the series at a d, the identification) stays with the guion, in
figs/, and guion_evidencia gives it back for a node version, redrawing it
from the .inp when the file is gone."""
import asyncio
import json
import os
import shutil
import subprocess
import sys

import pytest

pytest.importorskip("fue")
os.environ.setdefault("ART_NO_VIEWER", "1")

import art.mcp_server as m

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
INP = os.path.join(ROOT, "bugs", "BUG-0269-repro", "REL_NE_MAD.inp")


def _call(tool, **kw):
    out = asyncio.run(m.mcp.call_tool(tool, kw))
    return out[0] if isinstance(out, tuple) else out


def _text(items):
    return "\n".join(getattr(c, "text", "") or "" for c in items)


def _images(items):
    return [c for c in items if getattr(c, "type", "") == "image"]


def test_bug_0269_repro_passes():
    r = subprocess.run([sys.executable, os.path.join(ROOT, "bugs", "BUG-0269-repro", "repro.py")],
                       capture_output=True, text=True, timeout=900,
                       env={**os.environ, "PYTHONPATH": os.path.join(ROOT, "src"),
                            "ART_NO_VIEWER": "1"})
    assert r.returncode == 0, r.stdout[-2000:] + r.stderr[-2000:]
    assert "CERRADO" in r.stdout


@pytest.fixture(scope="module")
def guiado(tmp_path_factory):
    """The four steps of the guided lane on an annual series, with a guion."""
    d = str(tmp_path_factory.mktemp("b269"))
    inp = os.path.join(d, "REL_NE_MAD.inp")
    shutil.copy(INP, inp)
    g = os.path.join(d, "guion.json")
    k = dict(inp_path=inp, domain="ratio", guion_path=g)
    _call("guided_identification", expectativas="repro", **k)
    _call("guided_identification", lam=0.0, razon="r", **k)
    _call("guided_identification", lam=0.0, d=1, razon="r", **k)
    _call("guided_identification", lam=0.0, d=1, D=0, razon="r", **k)
    return d, g


def _nodos(g):
    return {e["node"]["nodo"]: e for e in json.load(open(g))["entries"]
            if e.get("kind") == "node"}


def test_every_node_with_a_step_keeps_its_figure_beside_the_guion(guiado):
    d, g = guiado
    n = _nodos(g)
    for nodo in ("lambda", "d", "estacionalidad", "ordenes"):
        e = n[nodo]
        assert e["figure_path"].startswith("figs" + os.sep), nodo
        for r in e["node"]["figuras"]:
            assert os.path.getsize(os.path.join(d, r)) > 1000
        assert f"_n{e['version']}_{nodo}" in e["figure_path"]
        assert e["node"]["figura_spec"]["inp_path"].endswith("REL_NE_MAD.inp")
    assert not n["dominio"].get("figure_path")          # no figure in that step


def test_guion_evidencia_gives_the_node_and_its_figure(guiado):
    d, g = guiado
    v = _nodos(g)["d"]["version"]
    out = _call("guion_evidencia", guion_path=g, version=v)
    t = _text(out)
    assert "Evidencia del nodo `d`" in t and "ADF" in t
    assert "figs" in t and "REHECHO" not in t
    assert len(_images(out)) == 1


def test_a_lost_figure_is_redrawn_from_the_inp_and_said(guiado):
    d, g = guiado
    for nodo in ("lambda", "d", "ordenes"):
        e = _nodos(g)[nodo]
        with open(os.path.join(d, e["figure_path"]), "rb") as fh:
            guardada = fh.read()
        os.remove(os.path.join(d, e["figure_path"]))
        out = _call("guion_evidencia", guion_path=g, version=e["version"])
        assert "REHECHO" in _text(out), nodo
        imgs = _images(out)
        assert len(imgs) == 1
        import base64
        assert base64.b64decode(imgs[0].data) == guardada, nodo   # the same figure


def test_the_html_guion_shows_the_figure_of_the_node(guiado):
    d, g = guiado
    from art.guion import load_guion, export_guion_html
    txt = export_guion_html(load_guion(g))
    assert _nodos(g)["estacionalidad"]["figure_path"] in txt
