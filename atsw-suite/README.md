# ATSW — Box-Jenkins-Treadway time series suite

`atsw` is an **umbrella package**: installing it pulls the complete Box-Jenkins-
Treadway time series suite plus the MCP server, in one step.

```bash
pip install atsw
```

It installs the estimation engines, the graphics, and **three MCP assistants**.
Requires Python ≥ 3.10. Every engine has a C implementation with an automatic
pure-Python fallback, so the suite installs everywhere.

| Component | Package | Role |
|-----------|---------|------|
| **FUE** (+ FUF) | `fue` | Exact ML estimation (ARMAX + transfer functions) and forecasting |
| **FUG** | `pyfug` | High-definition graphics for time series analysis |
| **ART** | `art-tseries` | Model building, diagnosis, formal tests + the `art-mcp` server |
| **DRTRAN** | `drtran` | Transfer functions and networks by exact ML + the `mtram` server |
| **DRVARMA** | `drvarma` | Multivariate VARMA by exact ML: the engine of the ladder and the echelon form |
| **DRVEC** | `drvec` | Cointegrated VARMA-VEC by exact ML: the rank by parametric bootstrap, the long run |
| **JANUS** | `janus-tseries` | The `janus` server: forecasting and tracking. Models judged by their out-of-sample forecasts, the bulletin of a service, and the written case of a series checked against its sheets |
| **SIMA** | `sima-tseries` | The `sima` server: Jenkins and Alavi, Tiao and Box, and the echelon form, from art's models or the raw table; the VEC when the series are cointegrated |

## Check your installation

```bash
atsw-check            # the whole suite, as a user would use it (about 5 minutes)
atsw-check --quick    # the installation, the compiled engines and the assistants (15 s)
```

`atsw-check` tests the installed suite in a temporary folder and leaves your
files alone:

1. every package comes from this environment, at a version atsw accepts;
2. fue, drvarma and drvec load their C engines from binary wheels;
3. the four assistants list their tools;
4. reference results are reproduced, among them the restricted VAR(1) of
   Lütkepohl and Poskitt (1996), logL −669.129921, and the cointegrated VEC of
   Lütkepohl's E1, logL 750.524709;
5. a whole analysis runs through the MCP protocol, as a client would drive it:
   art → fuf → mtram → sima (VARMA and VEC) → janus. Then each engine's own
   command runs too: `fue-py`, `fuf-py`, `pyfug`, `drtran-py`, `drvarma`,
   `drvec-py` and `janus-cycle`. The work folder has spaces and accents in its
   name, and the PATH holds only this environment.

It ends with a table of every package, its version, its wheel and its engine,
and writes a report you can attach to an issue. It exits with 1 if anything
fails. A pure-Python wheel where a binary one was expected is a warning: the
suite works, more slowly. The release preflight runs the same code with `--ci`,
where that warning is a failure.

## Validate the numbers

```bash
pip install "atsw[validation]"        # statsmodels and scipy, the live oracles
atsw-validate                         # the two tables, about 7 minutes
atsw-validate --only oracles          # the oracles alone, under a minute
atsw-validate --full                  # also the rank tests by bootstrap
atsw-validate --write VALIDATION.md   # the tables, as markdown
```

`atsw-check` asks whether the installation works. `atsw-validate` asks whether
the numbers are right. Each row prints a number of atsw, its source's number
and the difference:

- **Box and Jenkins' series G, the airline model.** The book's own
  least-squares estimates (θ 0.40, Θ 0.61), and the exact likelihood it prints
  (θ 0.4018, Θ 0.5569, logL 244.7).
- **statsmodels**, run live: SARIMAX on the airline, and VARMAX's exact
  likelihood at drvarma's parameter point on real and simulated VARMA models.
- **R**, stored in the package, so you do not need R: `arima`'s exact
  likelihood, Johansen's estimator (`urca`) on Lütkepohl's E1, and MTS's exact
  VMA.
- **TASTE**, for the transfer functions: compared privately; nothing is
  published.
- **Published papers**, through sima's worked examples: Tiao and Box (1981),
  Lütkepohl and Poskitt (1996), Jenkins and Alavi (1981), Johansen and
  Juselius (1990), Tiao and Tsay (1989) and Martín Manjón and Treadway (1997).
  Each figure is compared at the precision its paper prints, or within a
  quarter of the paper's standard error where the paper's estimator is not
  atsw's. Where an example documents why a figure differs, the row says so
  and does not fail.

**The MA sign.** The suite writes the MA operators as Box and Jenkins do,
θ(B) = 1 − θ₁B − …, and for systems as Tiao and Box do, (I − ΘB). statsmodels
and R write them with a positive sign, so their figures are translated (−θ)
before comparing. The departure is theirs.

Where an oracle estimates something else, the row is *close*, not *equal*, and
says why. Johansen's estimator, for example, is conditional on the first
observations, and drvec's is exact maximum likelihood. It exits with 1 if any
row fails.

## The three assistants, and when to move between them

They are **separate servers on purpose**. An MCP client sees every connected
server at once, so this is not three tools you have to choose between — it is
one ladder with three rungs, and each assistant knows when to hand over.

| Assistant | Question it answers | Engine |
|---|---|---|
| `art` | One series: what ARIMA model, what interventions? | `fue` |
| `mtram` | How does X move Y? Transfer functions, and networks of them (a DAG) | `drtran` |
| `sima` | Everything moves everything: a simultaneous VARMA, or a VEC when the series are cointegrated (`sima-tseries`) | `drvarma`, `drvec` |

`mtram` starts from the `.pre` files `art` writes, so the univariate rung is
already climbed and committed to a file you can read. The handoff to `sima` is
**testable, not a preference**: if the proposed network contains a CYCLE there is
no topological order, the system cannot be written as a triangular VARMA, and it
is therefore simultaneous. `mtram` says so and stops.

## Use with an LLM (recommended)

```bash
claude mcp add art   -- art-mcp     # one series
claude mcp add mtram -- mtram       # transfer functions and networks
claude mcp add sima  -- sima        # simultaneous VARMA and VEC
```

Then ask Claude to analyse a series (attach a CSV/Excel, or point to an `.inp`).
ART offers a **guided** workflow (analyst decides, Claude advises step by step,
with graphs and your confirmation at each decision) or an **autonomous** one
(Claude/heuristic decides every step and presents a final model). The suite
supplies the *evidence* — graphs, tests, numbers; you and/or Claude supply the
*criterion* at each Box-Jenkins decision node.

## Use as a plain Python library (no Claude needed)

```python
import fue
from art.describe import describe_boxcox, describe_identification

ts, _ = fue.inp.load("series.inp")
print(describe_boxcox(ts).summary)          # Box-Cox transformation analysis
print(describe_identification(ts).summary)  # ACF/PACF identification
```

Estimation and forecasting (FUF) live in `fue`; the `fuf` command forecasts from
an estimated model.

## Background — a modern Box-Jenkins-Treadway

The Box-Jenkins analysis was tremendously popular at its launch as a process for
building ARMA models (with extensions). The models themselves are simple, but the
iterative building process is a case of *false simplicity*: in practice the method
worked wonderfully **if you were Box, Jenkins, or one of their disciples**. The
real obstacle is training the analyst to make the decisions the process demands —
decisions often guided by heuristics.

ATSW combines that *criterion* with statistical methods to build the models in a
modern form: AI — with its limitations — supplies the criterion and the
suggestions a trained time series analyst would offer.

The analysis presented here is **not** the canonical Box-Jenkins, but the extended
version of **Arthur B. Treadway** (a disciple of Gwilym Jenkins), which adds
elements and heuristics drawn from his experience producing the Forecasting and
Monitoring Services (SPS) of the Spanish economy.

Forecasting is one of the goals of building an ARMAX model — and perhaps an
unbeatable one — but univariate analysis is also the foundation of more
sophisticated relational analysis. These univariate forecasting models should be
the **measuring stick** for more complex ones: if you cannot beat their forecasts,
your model has a problem and you should rethink it.

## Components on PyPI

Each component is also installable on its own — `atsw` just fixes a compatible
set: [`fue`](https://pypi.org/project/fue/) ·
[`pyfug`](https://pypi.org/project/pyfug/) ·
[`art-tseries`](https://pypi.org/project/art-tseries/). See `art-tseries`'s
`AGENTS.md`, `docs/QUICKSTART.md`, `docs/TOOLS.md` and `docs/ARCHITECTURE.md` for
the full design, the operating guide and the *evidence-vs-criterion* philosophy.

## License

GPL-2.0-or-later. © David E. Guerrero.
