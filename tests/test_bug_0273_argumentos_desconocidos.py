"""BUG-0273: a tool called with an argument that does not exist is refused,
and the error names it and lists the ones the tool takes."""
import asyncio
import os
import subprocess
import sys

import pytest

os.environ["ART_NO_VIEWER"] = "1"
import art.mcp_server as m   # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _call(tool, **kw):
    out = asyncio.run(m.mcp.call_tool(tool, kw))
    items = out[0] if isinstance(out, tuple) else out
    return "\n".join(getattr(c, "text", "") for c in items)


def test_an_unknown_argument_is_refused_and_named():
    with pytest.raises(Exception) as e:
        _call("guided_intervention", inp_path="x.inp", umbral_activos=0.5)
    msg = str(e.value)
    assert "`umbral_activos`" in msg and "No se ha ejecutado" in msg
    # the list of what it takes is what the caller needs to correct the call
    assert "`umbral_activo`" in msg and "`inp_path`" in msg


def test_several_unknown_arguments_are_all_named():
    with pytest.raises(Exception) as e:
        _call("protocolo_autonomo", uno=1, dos=2)
    assert "`dos`, `uno`" in str(e.value)


def test_the_known_call_answers_as_before():
    assert "AUTÓNOMO" in _call("protocolo_autonomo").upper()


def test_every_tool_is_guarded_and_its_schema_is_the_same():
    tools = m.mcp._tool_manager.list_tools()
    assert len(tools) >= 50
    for t in tools:
        modelo = t.fn_metadata.arg_model
        assert modelo.__dict__.get("argumentos_comprobados"), t.name
        # the guard adds no field: the client sees the signature, nothing else
        assert set(modelo.model_fields) == set(t.parameters.get("properties") or {}), t.name


def test_bug_0273_repro_passes():
    r = subprocess.run([sys.executable, os.path.join(ROOT, "bugs", "BUG-0273-repro", "repro.py")],
                       capture_output=True, text=True, timeout=900,
                       env={**os.environ, "PYTHONPATH": os.path.join(ROOT, "src"),
                            "ART_NO_VIEWER": "1"})
    assert r.returncode == 0, r.stdout[-2000:] + r.stderr[-2000:]
    assert "CERRADO" in r.stdout
