"""BUG-0270: with d = 2 and an isolated extreme, no configuration of level
steps exists for the episode (E - d + 1 = 0), and the two tools that evaluate
configurations crash with `ValueError: max() iterable argument is empty`
instead of saying so.

Fixture: Moncloa_m03.pre (monthly, d = 2). Extreme at 08/2010, z = -3.85,
with no active neighbour.

    python3 bugs/BUG-0270-repro/repro.py   # exits 1 while open
"""
import asyncio
import os
import shutil
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "src"))
os.environ["ART_NO_VIEWER"] = "1"
import art.mcp_server as m   # noqa: E402


def call(tool, **kw):
    out = asyncio.run(m.mcp.call_tool(tool, kw))
    items = out[0] if isinstance(out, tuple) else out
    return "\n".join(getattr(c, "text", "") for c in items)


d = tempfile.mkdtemp()
f = os.path.join(d, "Moncloa_m03.pre")
shutil.copy(os.path.join(HERE, "Moncloa_m03.pre"), f)
abierto = []
# incident_configurations takes the episode by its observation in the space of
# the residuals (`at`), not by date; `at=0` is the episode of largest |z|, which
# here is 08/2010. Until BUG-0273 the call carried `date=`, which it does not
# have, and it was dropped in silence: the repro passed by that coincidence.
for tool, kw in (("guided_intervention", dict(inp_path=f, date="08/2010")),
                 ("incident_configurations", dict(inp_path=f, at=0))):
    t = call(tool, **kw)
    cae = "Traceback" in t or "max() iterable" in t
    dice = "Ninguna configuración de escalones" in t
    # incident_configurations does not name the episode it analyses (only the
    # others, by observation): the date is checked where it is written
    fecha = "08/2010" in t or tool == "incident_configurations"
    print(f"{tool}: traceback={cae} says_why={dice} names 08/2010={fecha}")
    if cae or not dice or not fecha:
        abierto.append(tool)
shutil.rmtree(d, ignore_errors=True)
if abierto:
    print("ABIERTO:", ", ".join(abierto))
    sys.exit(1)
print("CERRADO")
