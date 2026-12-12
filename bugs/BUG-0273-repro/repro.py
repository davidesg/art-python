"""BUG-0273: the MCP tools accept arguments that do not exist, in silence. A
misspelt or invented parameter is dropped before the tool runs and the answer
comes back as if it had been taken.

Seen in the session of 11 Dec 2026: the repro of BUG-0271 calls
guided_intervention with `evento_hasta`, which does not exist, and the tool
answers normally; so an analyst (or an agent) who writes the duration of an
event in a parameter of that name believes it was used.

No fixture: the unknown argument is dropped before any file is read, so a tool
without arguments shows it.

    python3 bugs/BUG-0273-repro/repro.py   # exits 1 while open
"""
import asyncio
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "src"))
os.environ["ART_NO_VIEWER"] = "1"
import art.mcp_server as m   # noqa: E402


def call(tool, **kw):
    try:
        out = asyncio.run(m.mcp.call_tool(tool, kw))
    except Exception as e:
        return f"ERROR: {e}"
    items = out[0] if isinstance(out, tuple) else out
    return "\n".join(getattr(c, "text", "") for c in items)


bien = call("protocolo_autonomo")
mal = call("protocolo_autonomo", argumento_que_no_existe="x")
rechaza = mal.startswith("ERROR") or "argumento_que_no_existe" in mal
print("known call answers:", not bien.startswith("ERROR"))
print("unknown argument refused or named in the answer:", rechaza,
      "| same answer as without it:", mal == bien)
if not rechaza:
    print("ABIERTO: un argumento que no existe se descarta sin decirlo")
    sys.exit(1)
print("CERRADO")
