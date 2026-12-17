"""BUG-0272: a ONE-omega step gets no gain reading (no SE, no Wald) in the
configurations of guided_intervention's Call 2, so with
evento_naturaleza="permanente" it is never "accorded" and the Call 2 fixes the
next longer permanent configuration (1781x2), against BUG-0268's own rule
("the shortest whose gain reading agrees with what was declared").

Fixture: SYN_m00.inp, SYNTHETIC with the structure of the case in which it
was seen (annual 1714-1805, log, d=1, MA(1), mean): a random walk in logs
with drift 1.65 %, sigma 0.11, numpy default_rng(3), with a rise of 27 % in
1781 and 14 % in 1782. Event: 1781, declared permanent.

    python3 bugs/BUG-0272-repro/repro.py   # exits 1 while open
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
f = os.path.join(d, "SYN_m00.inp")
shutil.copy(os.path.join(HERE, "SYN_m00.inp"), f)
t = call("guided_intervention", inp_path=f, date="1781", threshold=1.5,
         evento_desde="1781", evento_naturaleza="permanente",
         evento_fuente="synthetic: a rise in 1781 that does not come back")
shutil.rmtree(d, ignore_errors=True)
fila = next((l for l in t.splitlines() if l.startswith("| **1/1781×1**")), "")
lee = "PERMANENTE" in fila
fija1 = "fija la configuración en **1/1781×1**" in t
print(f"x1 row: {fila}")
print(f"x1 read as permanent={lee}  fixes 1/1781x1={fija1}")
if not (lee and fija1):
    print("ABIERTO")
    sys.exit(1)
print("CERRADO")
