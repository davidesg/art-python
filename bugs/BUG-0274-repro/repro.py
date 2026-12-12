"""BUG-0274: Call 2 of guided_intervention refuses a date the analyst DECLARES
with its extramuestral information (start, nature, source) when the residual
at that date is not beyond `threshold`. The declared event does not govern the
entry: the answer is an error, and the only way in is to lower `threshold` by
hand until the date happens to fall in a detected episode.

Fixture: SYN_m03.inp, SYNTHETIC (the one of BUG-0268: a random walk in logs,
annual 1714-1805, n=92, with a step in 1781 and an impulse in 1787 in the
model, and an excess in 1797-98 left in the residuals; the only residual
beyond 3 is 1797, z=+4.7).

Observed:
    date="1796", event declared from 1796 (the year before the extreme)
        -> «1796 ... no cae en ningún episodio detectado con |z| > 3.
            Los que hay: 1797.»
    date="1798", event declared (the second year of the excess)
        -> the same error.

Open while a call with the event declared returns that error instead of
analysing the declared date.

    python3 bugs/BUG-0274-repro/repro.py   # exits 1 while open
"""
import asyncio
import os
import shutil
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.join(HERE, "..", "..")
sys.path.insert(0, os.path.join(ROOT, "src"))
os.environ["ART_NO_VIEWER"] = "1"
import art.mcp_server as m   # noqa: E402


def call(tool, **kw):
    out = asyncio.run(m.mcp.call_tool(tool, kw))
    items = out[0] if isinstance(out, tuple) else out
    return "\n".join(getattr(c, "text", "") for c in items)


abierto = []
for date, fuente in (("1796", "event documented from 1796, a year before the extreme"),
                     ("1798", "second year of the documented excess of 1797-98")):
    d = tempfile.mkdtemp()
    inp = os.path.join(d, "SYN_m03.inp")
    shutil.copy(os.path.join(HERE, "SYN_m03.inp"), inp)
    txt = call("guided_intervention", inp_path=inp, date=date, evento_desde=date,
               evento_naturaleza="transitorio", aportada_por="repro",
               evento_fuente=fuente)
    shutil.rmtree(d, ignore_errors=True)
    rechaza = "no cae en ningún episodio" in txt or "no hay residuos con |z|" in txt
    print(f"declared event at {date}: refused={rechaza}")
    if rechaza:
        abierto.append(date)

if abierto:
    print("ABIERTO: la Llamada 2 rechaza la fecha declarada:", ", ".join(abierto))
    sys.exit(1)
print("CERRADO")
