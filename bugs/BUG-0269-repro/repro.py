"""BUG-0269: the figures of the identification NODES (Box-Cox, the series at a
given d, the identification ACF/PACF) are written to the temporary directory
and are not referenced by the guion; and no tool redraws the figure of a guion
version or node on request.

Fixture: REL_NE_MAD.inp — log relative price New Spain / Madrid in silver,
annual 1730-1796 (n=67), data only.

Open while
  (A) after guided_identification(lam=0, d=1, guion_path=...) the node entries
      written to the guion carry figure_path = None while the call returned a
      figure saved outside the guion's folder (the system temp); or
  (B) guion_evidencia — the door that redraws a MODEL version's figure —
      refuses a NODE version («es un nodo de DECISIÓN … su contenido está en
      guion_map»), so the analyst who asks «show me the figure of the series at
      d=1 again» has no door: the guided figure lives in /tmp and is not in the
      guion.

    python3 bugs/BUG-0269-repro/repro.py   # exits 1 while open
"""
import asyncio
import json
import os
import re
import shutil
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.join(HERE, "..", "..")
sys.path.insert(0, os.path.join(ROOT, "src"))
os.environ["ART_NO_VIEWER"] = "1"
os.environ.pop("ART_FIG_DIR", None)
import art.mcp_server as m   # noqa: E402


def call(tool, **kw):
    out = asyncio.run(m.mcp.call_tool(tool, kw))
    items = out[0] if isinstance(out, tuple) else out
    return "\n".join(getattr(c, "text", "") for c in items)


abierto = []
d = tempfile.mkdtemp()
inp = os.path.join(d, "REL_NE_MAD.inp")
shutil.copy(os.path.join(HERE, "REL_NE_MAD.inp"), inp)
guion = os.path.join(d, "guion.json")

call("guided_identification", inp_path=inp, domain="ratio", guion_path=guion,
     expectativas="repro")
txt = call("guided_identification", inp_path=inp, lam=0.0, domain="ratio",
           guion_path=guion, razon="repro")
fig = re.search(r"Figura: `([^`]+\.png)`", txt)
fig_path = fig.group(1) if fig else None
g = json.load(open(guion))
nodos = [e for e in g["entries"] if e.get("kind") == "node"]
sin_fig = all(not e.get("figure_path") for e in nodos)
fuera = bool(fig_path) and not os.path.abspath(fig_path).startswith(os.path.abspath(d))
print("(A) figure returned:", fig_path, "| outside the guion folder:", fuera,
      "| node entries with figure_path:", sum(1 for e in nodos if e.get("figure_path")), "of", len(nodos))
if sin_fig and fuera:
    abierto.append("A: la figura del nodo queda en el temporal y el guion no la referencia")

# (B) guion_evidencia redraws the figure of a MODEL version (from figs/ or the
# .inp). Asked for a NODE version — the transformation the analyst decided on —
# it refuses: there is no door to the figure of λ, d or the identification.
g = json.load(open(guion))
v_nodo = next(e["version"] for e in g["entries"] if e.get("kind") == "node" and e.get("node", {}).get("nodo") == "lambda")
ev = call("guion_evidencia", guion_path=guion, version=v_nodo)
print("(B) guion_evidencia on node v%d:" % v_nodo, ev.strip().splitlines()[0][:120])
if "nodo de DECISIÓN" in ev or "Error" in ev:
    abierto.append("B: ninguna herramienta vuelve a dibujar la figura de un NODO del guion (guion_evidencia solo cubre modelos)")

shutil.rmtree(d, ignore_errors=True)
if abierto:
    print("ABIERTO:", "; ".join(abierto))
    sys.exit(1)
print("CERRADO")
