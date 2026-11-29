"""BUG-0266: the deterministic trend `trend` exists in the FUE engine and in the
.inp writer, but no MCP tool offers it; to use it the analyst has to edit the
.inp by hand. And compare_versions labels it `trend(?)`.

Fixtures (annual, n=67, 1730-1796): log of the relative price New Spain /
London in silver, AR(1) with mean, plus a linear trend written two ways:
    REL_ramp.inp   deterministic `ramp 1730` (a ramp at the FIRST observation)
    REL_trend.inp  deterministic `trend`
Both fit the same model (same loglik, same slope, same mu): the engine's
`trend` has its origin at the first observation, like the ramp.

Open while
  (A) no MCP tool accepts a trend: neither a parameter of confirm_and_estimate
      / build_model nor a form of the intervention tools mentions `trend`; or
  (B) compare_versions prints the trend as `trend(?)`.
(C) is a check that must keep holding: both fixtures give the same loglik.

    python3 bugs/BUG-0266-repro/repro.py   # exits 1 while open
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

abierto = []

# (A) exposure: look for `trend` in the schemas and descriptions of the tools
# through which a deterministic term can enter a model.
herramientas = {t.name: t for t in asyncio.run(m.mcp.list_tools())}
puertas = ["confirm_and_estimate", "build_model", "guided_intervention",
           "suggest_intervention_form"]
expuesta = []
for nombre in puertas:
    t = herramientas[nombre]
    props = (t.inputSchema or {}).get("properties", {})
    if "trend" in props:
        expuesta.append(f"{nombre}: parámetro trend")
    # an intervention form "trend" would appear in the description of `form`
    for k in ("form",):
        if k in props and "trend" in str(props[k]).lower():
            expuesta.append(f"{nombre}: forma trend")
print("(A) herramientas que ofrecen trend:", expuesta or "ninguna")
if not expuesta:
    abierto.append("A: ninguna herramienta MCP ofrece la tendencia `trend`")

# (B) + (C) compare_versions on the two fixtures (copied to a temp dir).
d = tempfile.mkdtemp()
a = os.path.join(d, "REL_ramp.inp")
b = os.path.join(d, "REL_trend.inp")
shutil.copy(os.path.join(HERE, "REL_ramp.inp"), a)
shutil.copy(os.path.join(HERE, "REL_trend.inp"), b)
out = asyncio.run(m.mcp.call_tool("compare_versions",
                                  {"inp_path_a": a, "inp_path_b": b,
                                   "lam_a": 0.0, "lam_b": 0.0}))
items = out[0] if isinstance(out, tuple) else out
texto = "\n".join(getattr(c, "text", "") for c in items)
linea = next((l for l in texto.splitlines() if "Cambios" in l), "")
print("(B)", linea.strip())
if "trend(?)" in texto:
    abierto.append("B: compare_versions rotula la tendencia como trend(?)")

ll = [l for l in texto.splitlines() if l.strip().startswith("| loglik")]
print("(C)", ll[0].strip() if ll else "sin fila loglik")
if ll:
    celdas = [c.strip() for c in ll[0].split("|") if c.strip()]
    if len(celdas) >= 3 and celdas[1] != celdas[2]:
        print("(C) FALLA: rampa en la primera observación y trend dan loglik distintos")
        abierto.append("C: la equivalencia rampa-trend se ha roto")

shutil.rmtree(d, ignore_errors=True)
if abierto:
    print("ABIERTO:", "; ".join(abierto))
    sys.exit(1)
print("CERRADO")
