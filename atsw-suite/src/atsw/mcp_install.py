"""Register the suite's four MCP assistants in one command.

WHY THIS EXISTS, AND WHAT IT IS NOT. In MCP a server cannot install or register
other servers: the client starts the processes, and only the client's own
configuration decides which. So there is no "umbrella MCP" in the literal sense,
and this is not one — it is a setup command that writes the four entries for
you, so the user runs one thing instead of four.

WHY NOT ONE MERGED SERVER. It is technically possible to mount all three into a
single server, and it would be worse. An MCP client already shows every
connected server at once, so routing is not a missing capability; what merging
would actually merge is the three INSTRUCTION blocks, and those contradict each
other on purpose. `art` and `sima` open with "guided or autonomous?", `mtram`
opens with "which series is the output?". More to the point, the three make
different claims about the world — `mtram` declares and TESTS exogeneity, `sima`
assumes everything is endogenous — and an assistant that would discuss both in
the same breath is one that has blurred the distinction the suite exists to
keep. Three servers, one ladder, and each one knows when to hand over.
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys

# name -> (console script, what it is for)
SERVERS = {
    "art":   ("art-mcp", "one series: ARIMA + interventions (engine: fue)"),
    "mtram": ("mtram",   "transfer functions and networks, a DAG (engine: drtran)"),
    "sima":  ("sima",    "simultaneous VARMA and VEC (engines: drvarma, drvec)"),
    "janus": ("janus",   "forecasting and tracking: reads what the engines write"),
}


def _resolve(exe: str) -> str | None:
    """Absolute path of a suite console script, or None if it is not installed.

    Looks NEXT TO THE RUNNING INTERPRETER first, then on PATH. The order
    matters, and getting it wrong is not hypothetical: console scripts live in
    the same `bin/` as the `python` that runs this one, and that directory is on
    PATH only while the environment is *activated*. Invoked by absolute path —
    `/path/to/venv/bin/atsw-mcp`, which is exactly how a user tries a fresh
    install — a plain `shutil.which` finds nothing and this command reports its
    own siblings as missing.

    Returning the resolved path rather than a bare name also matters for what
    gets registered: Claude Code launches the command itself, and it is not
    running inside the user's virtualenv. A bare `mtram` only works if the
    environment happens to be active; the absolute path always works.
    """
    here = os.path.dirname(os.path.abspath(sys.executable))
    for cand in (os.path.join(here, exe), os.path.join(here, exe + ".exe")):
        if os.path.isfile(cand) and os.access(cand, os.X_OK):
            return cand
    return shutil.which(exe)


def _installed(exe: str) -> bool:
    return _resolve(exe) is not None


def _registered() -> set[str]:
    """Names already known to the Claude CLI (empty if it cannot be asked)."""
    try:
        p = subprocess.run(["claude", "mcp", "list"], capture_output=True,
                           text=True, timeout=60)
    except Exception:                                      # noqa: BLE001
        return set()
    if p.returncode != 0:
        return set()
    out = set()
    for line in p.stdout.splitlines():
        if ":" in line:
            out.add(line.split(":", 1)[0].strip())
    return out


def _config_json() -> str:
    """The equivalent config, for clients that are not Claude Code."""
    return json.dumps(
        {"mcpServers": {n: {"command": _resolve(exe), "args": []}
                        for n, (exe, _) in SERVERS.items()
                        if _installed(exe)}},
        indent=2)



_UNINSTALL_HELP = """Removing the suite completely
=============================

There are two separate things, and forgetting the second is what leaves a
half-removed setup behind:

1. UNREGISTER the assistants from your MCP client:

       atsw-mcp --remove

   (Add --scope project or --scope local if that is how you registered them.
   The scope has to match: an entry registered at project scope is not removed
   by a user-scope command.)

2. UNINSTALL the packages. `pip uninstall atsw` removes ONLY the umbrella —
   it is a meta-package with no code of its own, so the seven components stay:

       pip uninstall atsw fue pyfug art-tseries drtran drvarma drvec sima-tseries janus-tseries

   If you installed into a dedicated virtualenv, which is the arrangement this
   command is happiest with, the whole of step 2 is:

       rm -rf ~/.venvs/atsw

   That is the real argument for the venv: starting from zero is one command,
   and nothing of the suite can be left behind anywhere else.

To start over:  atsw-mcp --remove ; rm -rf ~/.venvs/atsw
then            python3 -m venv ~/.venvs/atsw && ~/.venvs/atsw/bin/pip install atsw
                ~/.venvs/atsw/bin/atsw-mcp
"""


def _remove(scope: str, dry_run: bool) -> int:
    """Unregister the four assistants, plus the legacy `multiart` name."""
    known = set() if dry_run else _registered()
    # `multiart` was sima's name before the suite settled its naming; an install
    # that predates the rename leaves it pointing at a command that no longer
    # exists, and a dead entry reads as "the assistant is broken" rather than
    # "this is a leftover".
    targets = list(SERVERS) + ["multiart"]
    removed, absent = [], []
    for name in targets:
        if not dry_run and name not in known:
            absent.append(name)
            continue
        cmd = ["claude", "mcp", "remove", "--scope", scope, name]
        if dry_run:
            print(" ".join(cmd))
            continue
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
        (removed if p.returncode == 0 else absent).append(name)
    if dry_run:
        return 0
    for n in removed:
        print("unregistered %s" % n)
    if absent:
        print("not registered at %s scope: %s" % (scope, ", ".join(absent)))
    print("\nThe PACKAGES are still installed. `atsw-mcp --uninstall-help` "
          "says how to remove those too.")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(
        prog="atsw-mcp",
        description="Register art, mtram, sima and janus with Claude Code in one step.",
        epilog="Not an MCP server itself: MCP has no mechanism for one server to "
               "register another. This writes the four entries for you.")
    ap.add_argument("--scope", default="user", choices=["user", "project", "local"],
                    help="Claude Code scope for the registration (default: user)")
    ap.add_argument("--print-config", action="store_true",
                    help="print the equivalent mcpServers JSON and exit, for "
                         "clients other than Claude Code")
    ap.add_argument("--dry-run", action="store_true",
                    help="show the commands without running them")
    ap.add_argument("--remove", action="store_true",
                    help="UNREGISTER the four assistants (and the legacy "
                         "`multiart` name) instead of registering them. Does "
                         "not uninstall anything: see --uninstall-help.")
    ap.add_argument("--uninstall-help", action="store_true",
                    help="print how to remove the suite completely and exit")
    a = ap.parse_args(argv)

    if a.uninstall_help:
        print(_UNINSTALL_HELP)
        return 0

    if a.remove:
        return _remove(a.scope, a.dry_run)

    if a.print_config:
        print(_config_json())
        return 0

    missing = [n for n, (exe, _) in SERVERS.items() if not _installed(exe)]
    if missing:
        print("These assistants are not installed: %s\n"
              "  pip install atsw            (the whole suite)\n"
              "  pip install 'drtran[mcp]'   (mtram alone)\n"
              "  pip install 'sima-tseries[raw]'  (sima alone)\n"
              "  pip install 'janus-tseries[mcp]' (janus alone)"
              % ", ".join(missing), file=sys.stderr)

    if not a.dry_run and shutil.which("claude") is None:
        print("The `claude` CLI is not on PATH, so nothing was registered.\n"
              "Use --print-config and paste the result into your client's "
              "configuration.", file=sys.stderr)
        return 1

    already = set() if a.dry_run else _registered()

    # `sima` was called `multiart` until the suite settled its names. A client
    # that still has the old entry keeps talking to whatever `multiart` resolves
    # to, which after an upgrade is nothing at all — and a dead server reads as
    # "the assistant is not there" rather than "the name changed".
    if "multiart" in already:
        print("NOTE: `multiart` is still registered. That was sima's old name.\n"
              "      Remove it once sima answers:  claude mcp remove multiart",
              file=sys.stderr)
    done, skipped = [], []
    for name, (exe, what) in SERVERS.items():
        if not _installed(exe):
            continue
        if name in already:
            skipped.append(name)
            continue
        cmd = ["claude", "mcp", "add", "--scope", a.scope, name, "--",
               _resolve(exe)]
        if a.dry_run:
            print(" ".join(cmd))
            continue
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
        if p.returncode == 0:
            done.append(name)
        else:
            print("could not register %s: %s"
                  % (name, (p.stderr or p.stdout).strip()[:200]), file=sys.stderr)

    if a.dry_run:
        return 0

    for name in done:
        print("registered %-6s — %s" % (name, SERVERS[name][1]))
    for name in skipped:
        print("already there: %s" % name)
    if done or skipped:
        print("\nRestart Claude Code so it picks them up. The ladder:\n"
              "  art    build each series on its own, it writes a .pre\n"
              "  mtram  how X moves Y: transfer functions and networks\n"
              "  sima   everything moves everything: simultaneous VARMA, or a VEC\n"
              "mtram starts from art's .pre files, and hands over to sima when the\n"
              "network it proposes contains a cycle — that is a test, not a taste.\n"
              "And across the three:\n"
              "  janus  is the larger model kept? By its out-of-sample forecasts.\n"
              "         And the tracking of a service: each new datum against its\n"
              "         one-step forecast.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
