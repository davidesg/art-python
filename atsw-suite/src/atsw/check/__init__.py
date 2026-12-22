"""atsw-check: test the installed suite, as a user would, with one command.

    atsw-check              everything: the installation, the compiled engines,
                            the four assistants, the reference results and the
                            use walk (a whole analysis through the MCP protocol,
                            and every engine's command), a few minutes
    atsw-check --quick      the installation, the engines and the assistants
                            start, under a minute
    atsw-check --no-use     everything but the use walk

It exits with 1 if anything fails, and it writes a report you can attach to an
issue. It runs in a temporary folder and leaves your files alone.

WHAT IT CHECKS, by section:

  1. installation  every package of the suite is imported from this
                   environment, at a version atsw accepts;
  2. engines       fue and drvarma load their C engine, drvec finds its C, and
                   each came as a binary wheel (a pure wheel works, slower: it is
                   a warning, and a failure under --ci);
  3. assistants    the four MCP servers list their tools, and the commands
                   answer with their versions;
  4. reference     art estimates, mtram estimates a transfer function, sima
                   reproduces the restricted VAR(1) of Lütkepohl and Poskitt
                   (logL -669.129921) by both routes and the r = 1 VEC of
                   Lütkepohl's E1 (logL 750.524709), and janus compares two
                   rolling-origin evaluations;
  5. use           the use walk: each assistant started by the command
                   `atsw-mcp` registers, over stdio, through an analysis from
                   art to janus; then fue-py, fuf-py, pyfug, drtran-py,
                   drvarma, drvec-py and janus-cycle. In a folder with spaces
                   and accents, and with a PATH holding only this environment.

--ci is the release preflight's mode (art-python, preflight-atsw.yml): binary
wheels are required, the expected versions are those of the wheels in
--wheels, the PATH must hold no compiler and no C engine, and the use walk runs
twice, with LF and with CRLF data.
"""
from __future__ import annotations

import argparse
import os
import platform
import sys
import tempfile
import time
import warnings

DATA = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data")

# the suite, in the order of the report: distribution -> module
PACKAGES = {
    "fue": "fue", "pyfug": "pyfug", "drvarma": "drvarma", "drvec": "drvec",
    "art-tseries": "art", "drtran": "drtran", "sima-tseries": "sima",
    "janus-tseries": "janus_tseries", "atsw": "atsw",
}


class Checker:
    """Collects the checks. Each one is OK, WARN or FAIL, printed as it lands."""

    def __init__(self, ci: bool = False):
        self.ci = ci
        self.rows: list[tuple[str, str, str, str]] = []      # section, status, name, detail
        self.section = ""
        self.components: dict[str, dict] = {}                # dist -> what the report shows
        self.t0 = time.time()

    def start(self, title: str):
        self.section = title
        print(f"\n{title}", flush=True)

    def check(self, name: str, ok: bool, detail: str = "", warn: bool = False):
        """`warn`: a failure that only --ci treats as one."""
        status = "OK" if ok else ("WARN" if warn and not self.ci else "FAIL")
        print(f"  [{status}] {name}" + (f" — {detail}" if detail else ""), flush=True)
        self.rows.append((self.section, status, name, detail))
        return ok

    def info(self, name: str, detail: str = ""):
        print(f"  [INFO] {name}" + (f" — {detail}" if detail else ""), flush=True)
        self.rows.append((self.section, "INFO", name, detail))

    @property
    def failures(self):
        return [r for r in self.rows if r[1] == "FAIL"]

    @property
    def warnings(self):
        return [r for r in self.rows if r[1] == "WARN"]

    def report(self) -> str:
        from importlib.metadata import PackageNotFoundError, version
        try:
            atsw_v = version("atsw")
        except PackageNotFoundError:
            atsw_v = "?"
        n = {s: sum(r[1] == s for r in self.rows) for s in ("OK", "WARN", "FAIL")}
        lines = [
            f"atsw-check — atsw {atsw_v}",
            f"Python {platform.python_version()} ({sys.executable})",
            f"{platform.platform()} · {platform.machine()}",
            f"{n['OK']} OK, {n['WARN']} warnings, {n['FAIL']} failures "
            f"in {time.time() - self.t0:.0f} s",
            "",
            f"{'package':<15} {'version':<10} {'wheel':<34} engine",
        ]
        for dist in PACKAGES:
            c = self.components.get(dist, {})
            lines.append(f"{dist:<15} {c.get('version', '-'):<10} "
                         f"{c.get('wheel', '-'):<34} {c.get('engine', '-')}")
        for title, rows in (("FAILURES", self.failures), ("WARNINGS", self.warnings)):
            if rows:
                lines += ["", title]
                lines += [f"  {s}: {nm}" + (f" — {d}" if d else "") for s, _, nm, d in rows]
        lines += ["", "ALL CHECKS"]
        lines += [f"  [{st}] {s}: {nm}" + (f" — {d}" if d else "") for s, st, nm, d in self.rows]
        return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        prog="atsw-check",
        description="Test the installed ATSW suite: installation, compiled engines, "
                    "assistants, reference results and a whole analysis through MCP.")
    g = ap.add_mutually_exclusive_group()
    g.add_argument("--quick", action="store_true",
                   help="only the installation, the engines and the assistants (< 1 min)")
    g.add_argument("--no-use", action="store_true", help="skip the use walk")
    g.add_argument("--only-use", action="store_true", help="only the use walk")
    ap.add_argument("--ci", action="store_true",
                    help="the release preflight's mode: binary wheels required, a bare PATH, "
                         "LF and CRLF data")
    ap.add_argument("--wheels", metavar="DIR",
                    help="the wheels just built: their versions are the expected ones")
    ap.add_argument("--report", metavar="FILE",
                    help="where to write the report (default: in the temporary folder)")
    a = ap.parse_args(argv)

    warnings.filterwarnings("ignore")
    os.environ.setdefault("ART_NO_VIEWER", "1")
    os.environ.setdefault("MPLBACKEND", "Agg")
    work = tempfile.mkdtemp(prefix="atsw-check-")
    k = Checker(ci=a.ci)
    print(f"atsw-check: working in {work}", flush=True)

    from . import install, reference, use
    if not a.only_use:
        install.run(k, wheels=a.wheels)
        if not a.quick:
            reference.run(k, DATA, os.path.join(work, "reference"))
    if not (a.quick or a.no_use):
        use.run(k, DATA, os.path.join(work, "use"),
                endings=("lf", "crlf") if a.ci else ("lf",))

    text = k.report()
    path = a.report or os.path.join(work, "atsw-check-report.txt")
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)
    print("\n" + text.split("\nALL CHECKS")[0])
    print(f"\nReport: {path}")
    print("ALL GOOD" if not k.failures else f"{len(k.failures)} FAILED")
    return 1 if k.failures else 0


if __name__ == "__main__":
    sys.exit(main())
