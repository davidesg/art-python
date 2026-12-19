"""EXPERIMENTO temporal: ¿se cuelga un servidor MCP por stdio en Windows al
importar scipy.linalg DENTRO de una herramienta, y no si lo importa al arrancar?

    python experimento_dll.py            # el cliente
    python experimento_dll.py servidor perezoso|al_arrancar
"""
import asyncio
import sys
import time
from datetime import timedelta

if len(sys.argv) > 2 and sys.argv[1] == "servidor":
    if sys.argv[2] == "al_arrancar":
        import scipy.linalg  # noqa: F401
    from mcp.server.fastmcp import FastMCP
    app = FastMCP("experimento")

    @app.tool()
    def importa() -> str:
        import scipy.linalg  # noqa: F401
        return "importado"

    app.run()
    sys.exit(0)

from mcp import ClientSession, StdioServerParameters  # noqa: E402
from mcp.client.stdio import stdio_client  # noqa: E402


async def prueba(modo):
    p = StdioServerParameters(command=sys.executable, args=[__file__, "servidor", modo])
    t0 = time.time()
    try:
        async with stdio_client(p) as (r, w):
            async with ClientSession(r, w) as s:
                await s.initialize()
                res = await s.call_tool("importa", {}, read_timeout_seconds=timedelta(seconds=90))
                print(f"{modo}: {res.content[0].text} en {time.time() - t0:.1f} s", flush=True)
    except BaseException as e:  # noqa: BLE001
        print(f"{modo}: FALLA tras {time.time() - t0:.1f} s — {type(e).__name__}", flush=True)


async def main():
    for modo in ("al_arrancar", "perezoso"):
        await prueba(modo)

asyncio.run(main())
