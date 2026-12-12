"""BUG-0268: when no rung of the Ockham ladder is adequate, the ladder falls
back to the scalar reading of the residual signature (`1a`, step) even when
that rung FAILS Treadway and the other scalar rung (`1b`, impulse) PASSES it,
and even when rung 2's own gain test says the event is transitory.

Fixture: AGPROD_rw_1730-1796.inp — log silver production of New Spain, annual
1730-1796 (n=67), ARIMA(0,1,0) with no intervention. The model as a whole is
inadequate for a reason unrelated to the event (residual ACF −0.37 at lag 1,
~+0.3 at lags 4 and 8: missing ARMA). The event is 1739: −41 % in the level and
+25 % back in 1740, i.e. a one-year drop.

Observed (guided_intervention(date="1739", escalera=True)):
    1a  step     vecino anómalo: después (1740, z=+2.11)   adecuado ✗
    1b  impulse  vecino anómalo: ninguno                    adecuado ✗
    2   1739×2   ganancia ω(1) p=0.272 → TRANSITORIO        adecuado ✗
    «Se lee `1a`» … «y aun así se recomienda `1a`»

Open while the ladder recommends `1a` although `1a` leaves a Treadway
neighbour and `1b` does not (or although rung 2 says transitory).

    python3 bugs/BUG-0268-repro/repro.py   # exits 1 while open
"""
import asyncio
import os
import re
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


d = tempfile.mkdtemp()
inp = os.path.join(d, "AGPROD_rw_1730-1796.inp")
shutil.copy(os.path.join(HERE, "AGPROD_rw_1730-1796.inp"), inp)
txt = call("guided_intervention", inp_path=inp, date="1739", escalera=True)
shutil.rmtree(d, ignore_errors=True)


def fila(nivel):
    m_ = re.search(rf"\|\s*\*\*{re.escape(nivel)}\*\*\s*\|([^\n]*)", txt)
    return m_.group(1) if m_ else ""


f1a, f1b = fila("1a"), fila("1b")
vecino_1a = "ninguno" not in f1a and bool(f1a)
vecino_1b = "ninguno" not in f1b and bool(f1b)
rec = re.search(r"se recomienda `(\w+)`", txt) or re.search(r"Se lee `(\w+)`", txt)
recomendado = rec.group(1) if rec else None
transitorio_2 = bool(re.search(r"efecto es \*\*TRANSITORIO\*\*", txt))
print("1a leaves a Treadway neighbour:", vecino_1a, "| 1b:", vecino_1b)
print("rung 2 says transitory:", transitorio_2, "| recommended:", recomendado)

abierto = []
if recomendado == "1a" and vecino_1a and not vecino_1b:
    abierto.append("recomienda 1a, que falla Treadway, frente a 1b, que lo pasa")

# Second manifestation: Call 2 with the event declared TRANSITORY fixes, by the
# date alone, the configuration 1/1739×1 (a permanent step, out of band) and
# closes saying the extramuestral information identifies «un escalón».
d = tempfile.mkdtemp()
inp = os.path.join(d, "AGPROD_rw_1730-1796.inp")
shutil.copy(os.path.join(HERE, "AGPROD_rw_1730-1796.inp"), inp)
txt2 = call("guided_intervention", inp_path=inp, date="1739", evento_desde="1739",
            evento_naturaleza="transitorio", aportada_por="repro",
            evento_fuente="caída de un año y vuelta al siguiente (declarado transitorio)")
shutil.rmtree(d, ignore_errors=True)
fija_x1 = "fija la configuración en **1/1739×1**" in txt2
final_escalon = bool(re.search(r"extramuestral sí: \*\*un escalón", txt2))
print("transitory declared → fixes 1/1739×1:", fija_x1, "| final line says step:", final_escalon)
if fija_x1 or final_escalon:
    abierto.append("con naturaleza transitoria declarada, lo extramuestral fija un escalón por la fecha")

# Third manifestation (11 Dec 2026, reopened). Found on the ordinary non-mining
# revenue of New Spain 1714-1805; the fixture is SYNTHETIC with the same
# structure (SYN_m03.inp: a random walk in logs, n=92, sigma 0.16, seed 4, with
# a step in 1781, an impulse in 1787 and a two-year excess in 1797-98; the
# model has the step and the impulse). Event of 1797-98 declared TRANSITORY.
# With the default active threshold the mechanism builds ONE configuration,
# 1/1797x1 (a permanent step), and the declared date "fixes" it without saying
# that a step contradicts what was declared. With umbral_activo=0.5 it fixes
# 1/1797x3, transitory.
d = tempfile.mkdtemp()
inp = os.path.join(d, "SYN_m03.inp")
shutil.copy(os.path.join(HERE, "SYN_m03.inp"), inp)
txt3 = call("guided_intervention", inp_path=inp, date="1797", threshold=2.5,
            evento_desde="1797", evento_naturaleza="transitorio", aportada_por="repro",
            evento_fuente="ingresos anómalos de 1797-98 (declarado transitorio)")
shutil.rmtree(d, ignore_errors=True)
fija_x1_1797 = "fija la configuración en **1/1797×1**" in txt3
print("SYN, transitory declared, only 1797x1 in the set → fixes the step:", fija_x1_1797)
if fija_x1_1797:
    abierto.append("sin ninguna configuración transitoria en el conjunto, lo declarado "
                   "transitorio fija un escalón (1/1797×1) y no lo dice")

if abierto:
    print("ABIERTO:", "; ".join(abierto))
    sys.exit(1)
print("CERRADO")
