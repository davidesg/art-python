"""BUG-0275: the LR of a nested pair (the test of an intervention: the model
without it against the model with it) is computed by compare_versions but
never reaches the guion. Its `guion_path` is "unused currently, reserved",
and no other tool writes a row in the `contrastes` field for an
intervention: only formal_tests and ar_factorization use
_resultados_al_guion. So the case of a series, written from the guion,
cannot cite the LR of a step that was tested and rejected; it ends in free
text (the `callejón` of an abandoned version) or nowhere.

Seen on 17 Dec 2026, reviewing an annual revenue series whose case says
"needs no step in 1781" with [MISSING: statistic]: the step has to be
tested and the LR recorded AS A CONTRAST.

Fixture: SYN_m00.inp of BUG-0272 (synthetic, annual 1714-1805, log, d=1,
MA(1), mean; rise of 27 % in 1781) and SYN_m01.inp, the same with a step in
1781 (one omega).

    python3 bugs/BUG-0275-repro/repro.py   # exits 1 while open
"""
import asyncio
import json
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
g = os.path.join(d, "guion.json")
for n in ("SYN_m00", "SYN_m01"):
    shutil.copy(os.path.join(HERE, n + ".inp"), os.path.join(d, n + ".inp"))
    call("estimate_and_diagnose", inp_path=os.path.join(d, n + ".inp"),
         output_path=os.path.join(d, n.replace("SYN_", "") + ".inp"),
         base_pre_path=(os.path.join(d, "m00.pre") if n == "SYN_m01" else ""),
         guion_path=g, guion_name=n, guion_decision="repro BUG-0275")
a, b = os.path.join(d, "m00.inp"), os.path.join(d, "m01.inp")
t = call("compare_versions", inp_path_a=a, inp_path_b=b, guion_path=g)
lr = next((l for l in t.splitlines() if l.startswith("LR = ")), "")
filas = []
if os.path.exists(g):
    raw = json.load(open(g))
    ents = raw if isinstance(raw, list) else (raw.get("entries")
                                               or raw.get("versions") or [])
    for e in ents:
        if isinstance(e, dict):
            filas += e.get("contrastes") or []
shutil.rmtree(d, ignore_errors=True)
print("compare_versions LR line:", lr or "(none)")
print("rows in `contrastes` of the guion:", len(filas))
if lr and not filas:
    print("ABIERTO: el LR se calcula y no queda en el guion")
    sys.exit(1)
if not lr:
    print("NO REPRODUCE: compare_versions no dio LR (revisar el fixture)")
    sys.exit(2)
print("CERRADO")
