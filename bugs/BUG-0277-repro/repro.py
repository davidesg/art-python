"""BUG-0277: generate_forecast(output_fuf_path="X.out") writes X.out.inp:
_fuf_path appends .inp to any name not in .inp or .pre. The .out is what
fuf would write from that file, so its extension should be replaced. Found
by the use test of atsw (docs/ESTUDIO-prueba-de-uso.md §3, finding 3).

    python3 bugs/BUG-0277-repro/repro.py   # exits 1 while open
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "src"))
os.environ["ART_NO_VIEWER"] = "1"
import art.mcp_server as m  # noqa: E402

got = m._fuf_path(os.path.join("d", "Buffalo_f.out"))
want = os.path.join("d", "Buffalo_f.inp")
print(f"_fuf_path('d/Buffalo_f.out') = {got!r}; expected {want!r}")
sys.exit(0 if got == want else 1)
