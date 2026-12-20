"""BUG-0276 and BUG-0277, found by the use test of atsw
(docs/ESTUDIO-prueba-de-uso.md §3, findings 1 and 3)."""
import asyncio
import os

import pytest

os.environ["ART_NO_VIEWER"] = "1"
import art                  # noqa: E402
import art.mcp_server as m  # noqa: E402

_IPC_ES_M02 = os.path.join(
    os.path.dirname(__file__), "..", "cases", "IPC_ES", "IPC_ES_m02.pre"
)


def test_bug_0276_initialize_announces_arts_version():
    """What a client reads in serverInfo after `initialize`."""
    from mcp.shared.memory import create_connected_server_and_client_session

    async def run():
        async with create_connected_server_and_client_session(m.mcp._mcp_server) as s:
            return await s.initialize()

    info = asyncio.run(run()).serverInfo
    assert info.version == art.__version__


@pytest.mark.parametrize("given, written", [
    ("Buffalo_f.out", "Buffalo_f.inp"),
    ("Buffalo_f.inp", "Buffalo_f.inp"),
    ("Buffalo_f.pre", "Buffalo_f.pre"),
    ("Buffalo_f", "Buffalo_f.inp"),
])
def test_bug_0277_fuf_path(given, written):
    assert m._fuf_path(os.path.join("d", given)) == os.path.join("d", written)


def test_bug_0277_generate_forecast_with_an_out_name(tmp_path):
    if not os.path.exists(_IPC_ES_M02):
        pytest.skip("cases/ not in this tree")
    from art.mcp_server import generate_forecast
    text = generate_forecast(_IPC_ES_M02, horizon=6,
                             output_fuf_path=str(tmp_path / "IPC_ES_f.out"),
                             output_html=str(tmp_path / "f.html"))[0].text
    assert (tmp_path / "IPC_ES_f.inp").exists()
    assert not (tmp_path / "IPC_ES_f.out.inp").exists()
    base = str(tmp_path / "IPC_ES_f")
    assert f"fuf-py {base}" in text and f"{base}.out" in text
