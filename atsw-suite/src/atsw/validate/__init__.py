"""atsw-validate: the suite's numbers against external oracles and published papers.

    pip install atsw[validation]       # statsmodels, scipy
    atsw-validate                      # the oracles (table 1) and the replications
                                       # (table 2) that run in minutes
    atsw-validate --full               # also the bootstrap rank tests
    atsw-validate --write VALIDATION.md

`atsw-check` asks whether the installation works; this asks whether the numbers
are right. Every row compares a number of atsw with its source and prints both
and the difference. A row is one of:

  equal     a live oracle (statsmodels) or a stored one (R): within a numerical
            tolerance, once the oracle's convention is translated;
  printed   a published figure: within half a unit of its last printed digit;
  close     an oracle that estimates something else (a conditional likelihood
            against the exact one): within a stated tolerance, and it says why;
  differs   the source differs and the example documents why: it passes, and
            says so;
  holds     a claim of the source that is not a number (a feedback, a rank):
            it holds or it does not;
  private   compared privately (TASTE): no script and no output published.

Besides its source, every number is checked against the value atsw RECORDED
(data/recorded.json, written by --record): within 1e-4 relative. A failure
there means atsw has moved, not that a paper rounds otherwise.

THE CONVENTION is Box and Jenkins' (theta(B) = 1 - theta_1 B - ...) and, for
systems, Tiao and Box's (I - Theta B). statsmodels and R write the MA with a
positive sign: their figures are translated (-theta) before comparing. The
departure is theirs.

It exits with 1 if any row fails. Design: docs/ESTUDIO-atsw-validate.md.
"""
from __future__ import annotations

import argparse
import json
import os
import platform
import sys
import tempfile
import time
import traceback
import warnings
from dataclasses import asdict, dataclass, field

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(HERE, "data")
EXAMPLES = os.path.join(os.path.dirname(HERE), "examples")


def printed_tol(text: str) -> float:
    """Half a unit of the last printed digit of `text` ("0.61" -> 0.005)."""
    t = text.strip().lower().split("e")[0]
    dec = len(t.split(".")[1]) if "." in t else 0
    tol = 0.5 * 10.0 ** (-dec)
    if "e" in text.lower():
        tol *= 10.0 ** int(text.lower().split("e")[1])
    return tol


@dataclass
class Row:
    table: str          # "oracles" or "replications"
    case: str
    quantity: str
    source: str         # who says the reference number
    ref: float | None
    value: float | None
    kind: str           # equal, printed, close, differs, private
    tol: float = 0.0
    rel: bool = False   # the tolerance is relative
    note: str = ""
    ref_text: str = ""  # the reference as printed
    status: str = ""
    diff: float | None = None
    holds: bool | None = None

    def judge(self):
        if self.kind == "private":
            self.status = "PRIVATE"
            return
        if self.kind == "holds":
            self.status = "OK" if self.holds else "FAIL"
            return
        if self.value is None or self.ref is None:
            self.status = "FAIL"
            return
        self.diff = self.value - self.ref
        scale = abs(self.ref) if self.rel and self.ref else 1.0
        within = abs(self.diff) <= self.tol * scale * (1 + 1e-9)
        if self.kind == "differs":
            self.status = "DIFFERS"
        else:
            self.status = "OK" if within else "FAIL"


REC_TOL = 1e-4


def _recorded() -> dict:
    p = os.path.join(DATA, "recorded.json")
    if not os.path.isfile(p):
        return {}
    with open(p, encoding="utf-8") as f:
        return json.load(f)


@dataclass
class Validator:
    rows: list = field(default_factory=list)
    errors: list = field(default_factory=list)
    t0: float = field(default_factory=time.time)
    table: str = "oracles"
    case: str = ""
    recorded: dict = field(default_factory=_recorded)

    @staticmethod
    def key(r) -> str:
        return f"{r.case} | {r.quantity} | {r.source}"

    def _regression(self, r):
        """The value atsw recorded: a move beyond 1e-4 relative fails the row."""
        old = self.recorded.get(self.key(r))
        if old is None or r.value is None or r.status == "FAIL":
            return
        if abs(r.value - old) > REC_TOL * max(abs(old), 1e-2):
            r.status = "FAIL"
            r.note = (r.note + "; " if r.note else "") + f"atsw moved: recorded {old:.6g}"

    def start(self, table: str, case: str):
        self.table, self.case = table, case
        print(f"\n{case}", flush=True)

    def add(self, quantity, source, ref, value, kind="equal", tol=0.0, rel=False,
            note="", ref_text="", units=1):
        """`units`, for a printed figure: how many half units of its last digit."""
        if kind == "printed":
            ref_text = ref_text or str(ref)
            ref = float(ref_text)
            tol = units * printed_tol(ref_text)
        r = Row(self.table, self.case, quantity, source,
                None if ref is None else float(ref),
                None if value is None else float(value), kind, tol, rel, note, ref_text)
        r.judge()
        self._regression(r)
        self.rows.append(r)
        shown = r.ref_text or _fmt(r.ref)
        d = "" if r.diff is None else f"  Δ {r.diff:+.2e}"
        print(f"  [{r.status}] {quantity}: {source} {shown}, atsw {_fmt(r.value)}{d}"
              + (f" — {r.note}" if r.note else ""), flush=True)
        return r

    def claim(self, quantity, source, holds, detail="", value=None):
        """A claim of the source that is not a number; `value` is recorded if given."""
        r = Row(self.table, self.case, quantity, source, None,
                None if value is None else float(value), "holds", note=detail)
        r.holds = bool(holds)
        r.judge()
        self._regression(r)
        self.rows.append(r)
        print(f"  [{r.status}] {quantity}: {source} — {r.note}", flush=True)
        return r

    def private(self, quantity, source, note):
        r = Row(self.table, self.case, quantity, source, None, None, "private", note=note)
        r.judge()
        self.rows.append(r)
        print(f"  [PRIVATE] {quantity}: {source} — {note}", flush=True)

    def step(self, table, case, f):
        """Run one case; an exception is a failed row, and the rest go on."""
        self.start(table, case)
        try:
            f(self)
        except Exception as e:                       # noqa: BLE001
            self.errors.append((case, "".join(traceback.format_exception(e))))
            r = Row(table, case, "the case runs", "-", None, None, "equal",
                    note=f"{type(e).__name__}: {e}")
            r.judge()
            self.rows.append(r)
            print(f"  [FAIL] the case does not run — {type(e).__name__}: {e}", flush=True)

    @property
    def failures(self):
        return [r for r in self.rows if r.status == "FAIL"]


def _fmt(x):
    if x is None:
        return "-"
    if x == 0 or 1e-3 <= abs(x) < 1e6:
        return f"{x:.6g}"
    return f"{x:.4e}"


def versions() -> dict:
    from importlib.metadata import PackageNotFoundError, version
    out = {}
    for d in ("atsw", "fue", "drvarma", "drvec", "drtran", "art-tseries", "sima-tseries",
              "janus-tseries", "pyfug", "statsmodels", "numpy", "scipy"):
        try:
            out[d] = version(d)
        except PackageNotFoundError:
            out[d] = "-"
    return out


def markdown(v: Validator) -> str:
    """VALIDATION.md: generated, never written by hand."""
    vs = versions()
    lines = [
        "# Validation of the ATSW suite",
        "",
        "*Generated by `atsw-validate`; do not edit by hand.*",
        "",
        f"- Date: {time.strftime('%Y-%m-%d')}",
        f"- Platform: {platform.platform()} · {platform.machine()} · Python "
        f"{platform.python_version()}",
        "- Versions: " + ", ".join(f"{k} {x}" for k, x in vs.items()),
        "",
        "**Convention.** The MA operators are written as Box and Jenkins do, "
        "θ(B) = 1 − θ₁B − …, and for systems as Tiao and Box do, (I − ΘB). "
        "statsmodels and R write them with a positive sign; their figures are "
        "translated (−θ) before comparing.",
        "",
        "**Kinds.** *equal*: an oracle, within a numerical tolerance; *printed*: a "
        "published figure, within half a unit of its last printed digit; *close*: "
        "an oracle that estimates something else, within a stated tolerance; "
        "*differs*: the source differs and the reason is documented; *holds*: a "
        "claim that is not a number; *private*: compared privately, nothing "
        "published. Every number is also checked against the value atsw recorded, "
        "within 1e-4 relative.",
    ]
    for table, title in (("oracles", "Accuracy against external oracles"),
                         ("replications", "Replication of published results")):
        rows = [r for r in v.rows if r.table == table]
        if not rows:
            continue
        lines += ["", f"## {title}", "",
                  "| Case | Quantity | Source | Reference | atsw | Difference | Kind | Status | Note |",
                  "|---|---|---|---|---|---|---|---|---|"]
        for r in rows:
            ref = r.ref_text or _fmt(r.ref)
            d = "" if r.diff is None else f"{r.diff:+.1e}"
            ref = "" if r.kind == "holds" else ref
            tol = ""
            if r.kind in ("equal", "printed", "close"):
                tol = f" ≤ {r.tol:.0e}" + (" rel." if r.rel else "")
            lines.append(f"| {r.case} | {r.quantity} | {r.source} | {ref} | "
                         f"{_fmt(r.value)} | {d} | {r.kind}{tol} | {r.status} | {r.note} |")
    n = {s: sum(r.status == s for r in v.rows) for s in ("OK", "DIFFERS", "PRIVATE", "FAIL")}
    lines += ["", f"{n['OK']} agree, {n['DIFFERS']} differ for a documented reason, "
                  f"{n['PRIVATE']} compared privately, {n['FAIL']} failures.", ""]
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        prog="atsw-validate",
        description="The ATSW suite's numbers against external oracles (statsmodels, "
                    "R) and published papers.")
    ap.add_argument("--full", action="store_true",
                    help="also the bootstrap rank tests (minutes; longer without the C engines)")
    ap.add_argument("--only", choices=("oracles", "replications"),
                    help="only one of the two tables")
    ap.add_argument("--write", metavar="FILE", help="write VALIDATION.md (markdown) to FILE")
    ap.add_argument("--report", metavar="FILE", help="write every row as JSON to FILE")
    ap.add_argument("--record", metavar="FILE",
                    help="write atsw's values as the recorded ones (maintainers: "
                         "data/recorded.json)")
    a = ap.parse_args(argv)

    try:
        import scipy  # noqa: F401
        import statsmodels  # noqa: F401
    except ImportError:
        print("atsw-validate needs statsmodels and scipy: pip install atsw[validation]")
        return 2

    warnings.filterwarnings("ignore")
    os.environ.setdefault("ART_NO_VIEWER", "1")
    os.environ.setdefault("MPLBACKEND", "Agg")
    work = tempfile.mkdtemp(prefix="atsw-validate-")
    print(f"atsw-validate: working in {work}", flush=True)
    v = Validator()

    from . import oracles
    if a.only in (None, "oracles"):
        oracles.run(v, work)
    if a.only in (None, "replications"):
        from . import replications
        replications.run(v, work, full=a.full)

    md = markdown(v)
    if a.write:
        with open(a.write, "w", encoding="utf-8") as f:
            f.write(md)
        print(f"\nWritten: {a.write}")
    if a.report:
        with open(a.report, "w", encoding="utf-8") as f:
            json.dump({"versions": versions(), "rows": [asdict(r) for r in v.rows],
                       "errors": v.errors}, f, indent=1)
    if a.record:
        rec = dict(v.recorded)
        rec.update({Validator.key(r): r.value for r in v.rows if r.value is not None})
        with open(a.record, "w", encoding="utf-8") as f:
            json.dump(dict(sorted(rec.items())), f, indent=1, ensure_ascii=False)
        print(f"Recorded: {a.record}")
    for case, tb in v.errors:
        print(f"\n--- {case}\n{tb}")
    n = {s: sum(r.status == s for r in v.rows) for s in ("OK", "DIFFERS", "PRIVATE", "FAIL")}
    print(f"\n{n['OK']} agree, {n['DIFFERS']} differ (documented), {n['PRIVATE']} private, "
          f"{n['FAIL']} failures in {time.time() - v.t0:.0f} s")
    print("ALL AGREE" if not v.failures else f"{len(v.failures)} FAILED")
    return 1 if v.failures else 0


if __name__ == "__main__":
    sys.exit(main())
