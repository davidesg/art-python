"""BUG-0276: art's MCP server announces the version of the mcp library
(serverInfo.version = 1.30.0) instead of its own. Found by the use test of
atsw (docs/ESTUDIO-prueba-de-uso.md §3, finding 1).

    python3 bugs/BUG-0276-repro/repro.py   # exits 1 while open
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "src"))
os.environ["ART_NO_VIEWER"] = "1"
import art                 # noqa: E402
import art.mcp_server as m  # noqa: E402

v = m.mcp._mcp_server.create_initialization_options().server_version
print(f"serverInfo.version = {v}; art.__version__ = {art.__version__}")
sys.exit(0 if v == art.__version__ else 1)
