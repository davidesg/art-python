"""Sections 1-3 of atsw-check: the installation, the engines, the assistants.

They were the first half of the preflight's pruebas.py (art-python,
atsw-suite/preflight), which now calls this.
"""
from __future__ import annotations

import asyncio
import importlib
import os
import shutil
import subprocess
import sysconfig
from importlib.metadata import PackageNotFoundError, distribution, requires, version

from . import PACKAGES

# Alpine (musllinux): drvec has no binary wheel there, so its C is not asked for
NO_C_DRVEC = os.path.exists("/etc/alpine-release")


def _wheel(dist: str) -> tuple[str, bool]:
    """The tags of the installed wheel and whether it is a binary one."""
    w = distribution(dist).read_text("WHEEL") or ""
    tags = [l.split(":", 1)[1].strip() for l in w.splitlines() if l.startswith("Tag:")]
    pure = "Root-Is-Purelib: true" in w or not tags or "none-any" in tags[0]
    return ", ".join(tags) or "?", not pure


def run(k, wheels: str | None = None):
    k.start("1. Installation")
    from packaging.requirements import Requirement
    site = os.path.realpath(sysconfig.get_paths()["purelib"])
    plat = os.path.realpath(sysconfig.get_paths()["platlib"])
    expected = {}
    if wheels:                     # the version of each package, from its wheel's name
        for w in os.listdir(wheels):
            if w.endswith(".whl"):
                dist, v = w.split("-")[:2]
                expected[dist.replace("_", "-").lower()] = v
        for dist in PACKAGES:
            k.check(f"wheel of {dist} built", dist in expected)
    for dist, mod in PACKAGES.items():
        try:
            v = version(dist)
        except PackageNotFoundError:
            k.check(f"{dist} installed", False, "not installed")
            continue
        k.components.setdefault(dist, {})["version"] = v
        if dist in expected:
            k.check(f"{dist} {expected[dist]}", v == expected[dist], f"installed {v}")
        else:
            k.check(f"{dist} {v} installed", True)
        try:
            f = os.path.realpath(importlib.import_module(mod).__file__)
            k.check(f"{mod} imported from this environment", f.startswith((site, plat)), f)
        except Exception as e:                                   # noqa: BLE001
            k.check(f"{mod} imports", False, f"{type(e).__name__}: {e}"[:120])
        if dist in ("fue", "drvarma", "drvec"):
            tags, binary = _wheel(dist)
            k.components[dist]["wheel"] = (tags.split(",")[0] if binary else "PURE: " + tags)
        else:
            k.components[dist]["wheel"] = "pure Python (by design)"
    for spec in requires("atsw") or []:
        r = Requirement(spec)
        # An extra's requirement (`extra == "validation"`) is not the suite's:
        # it is checked only if that extra is what the user installed.
        if r.marker and not r.marker.evaluate({"extra": ""}):
            continue
        try:
            k.check(f"atsw requires {r}", r.specifier.contains(version(r.name), prereleases=True),
                    f"installed {version(r.name)}")
        except PackageNotFoundError:
            k.check(f"atsw requires {r}", False, "not installed")

    k.start("2. Compiled engines")
    try:
        import fue._engine as FE
        import drvarma._engine as DE
        for name, E in (("fue", FE), ("drvarma", DE)):
            b = E.engine_backend()
            k.components.setdefault(name, {})["engine"] = "C" if b == "c" else f"{b} (no C)"
            k.check(f"{name}: its C engine loads", b == "c",
                    f"{b} {E.engine_load_error() or ''}".strip(), warn=True)
    except Exception as e:                                       # noqa: BLE001
        k.check("fue and drvarma engines", False, f"{type(e).__name__}: {e}"[:120])
    try:
        from drvec import c_engine as VE
        if NO_C_DRVEC:
            k.components.setdefault("drvec", {})["engine"] = "Python (no C on musllinux)"
            k.info("drvec: no C on musllinux (Alpine); the bootstraps run in Python")
        else:
            try:
                b = VE.find()
                ok = b.source == "bundled" and b.version == VE.C_VERSION
                k.components.setdefault("drvec", {})["engine"] = f"C {b.version} ({b.source})"
                k.check("drvec: the C of its wheel", ok, f"{b.source} {b.version} {b.path}",
                        warn=True)
            except VE.CEngineUnavailable as e:
                k.components.setdefault("drvec", {})["engine"] = "Python (no C)"
                k.check("drvec: the C of its wheel", False, str(e)[:120], warn=True)
    except Exception as e:                                       # noqa: BLE001
        k.check("drvec engine", False, f"{type(e).__name__}: {e}"[:120])
    for dist in ("fue", "drvarma") + (() if NO_C_DRVEC else ("drvec",)):
        try:
            tags, binary = _wheel(dist)
            k.check(f"{dist}: binary wheel for this platform", binary, tags, warn=True)
        except Exception as e:                                   # noqa: BLE001
            k.check(f"{dist}: wheel", False, str(e)[:120])

    k.start("3. Assistants")
    for mod, least in (("art.mcp_server", 30), ("drtran.mcp_server", 10),
                       ("sima.mcp_server", 20), ("janus_tseries.mcp_server", 17)):
        try:
            n = len(asyncio.run(importlib.import_module(mod).mcp.list_tools()))
            k.check(f"{mod}: {n} tools", n >= least, f"at least {least}")
        except Exception as e:                                   # noqa: BLE001
            k.check(f"{mod}: tools", False, f"{type(e).__name__}: {e}"[:120])
    # the environment's commands, not whatever another installation put in the PATH
    scripts = sysconfig.get_paths()["scripts"]
    for cmd, dist in ((["art-mcp", "--version"], "art-tseries"), (["mtram", "--version"], "drtran"),
                      (["sima", "--version"], "sima-tseries"),
                      (["janus", "--version"], "janus-tseries"),
                      (["atsw-mcp", "--help"], None), (["atsw-check", "--help"], None)):
        exe = shutil.which(cmd[0], path=scripts)
        if exe is None:
            k.check(" ".join(cmd), False, f"not in {scripts}")
            continue
        try:
            p = subprocess.run([exe, cmd[1]], capture_output=True, text=True, timeout=120)
            out = (p.stdout or p.stderr).strip()
            ok = p.returncode == 0 and (dist is None or version(dist) in out)
            k.check(" ".join(cmd), ok, out.splitlines()[0][:70] if out else f"rc={p.returncode}")
        except Exception as e:                                   # noqa: BLE001
            k.check(" ".join(cmd), False, f"{exe}: {e}"[:120])
