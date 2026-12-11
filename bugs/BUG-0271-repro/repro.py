"""BUG-0271: a TRANSITORY event of known DURATION cannot be declared. With
evento_naturaleza="transitorio" the Call 2 of guided_intervention fixes the
SHORTEST transitory configuration at the declared date (1743x2, one year),
even when the analyst knows the excess lasted two years (1743-44) and the
data put that configuration out of the AIC band with an anomalous neighbour,
while the two-year one (1743x3) is the data's best. There is no
`evento_hasta` (or duration) to say so.

Fixture: ACT_m02.inp (annual, log, d=1, impulse in 1726), the core series of
non-mining revenue of New Spain 1714-1805. Event: 1743-44.

    python3 bugs/BUG-0271-repro/repro.py   # exits 1 while open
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
    try:
        out = asyncio.run(m.mcp.call_tool(tool, kw))
    except Exception as e:          # unknown argument, validation error
        return f"ERROR: {e}"
    items = out[0] if isinstance(out, tuple) else out
    return "\n".join(getattr(c, "text", "") for c in items)


d = tempfile.mkdtemp()
f = os.path.join(d, "ACT_m02.inp")
shutil.copy(os.path.join(HERE, "ACT_m02.inp"), f)
t = call("guided_intervention", inp_path=f, date="1743", umbral_activo=0.5,
         evento_desde="1743", evento_hasta="1744", evento_naturaleza="transitorio",
         evento_fuente="exceso de dos años, 1743-44, que revierte en 1745")
shutil.rmtree(d, ignore_errors=True)
acepta = not t.startswith("ERROR")
fija3 = "fija la configuración en **1/1743×3**" in t
print(f"evento_hasta accepted={acepta}  fixes 1/1743x3={fija3}")
if not (acepta and fija3):
    print("ABIERTO")
    sys.exit(1)
print("CERRADO")
