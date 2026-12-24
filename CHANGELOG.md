# Changelog — art-tseries / atsw

This monorepo ships **art-tseries** (Box-Jenkins-Treadway toolkit + MCP server, at
the repo root) and **atsw** (the umbrella meta-package, in `atsw-suite/`). See
`bugs/` for the full reports. Release tags: `art-v*` (art-tseries), `atsw-v*` (atsw).

## art-tseries — unreleased

**The server announces its own version (BUG-0276).** `serverInfo.version` in
the `initialize` was the version of the `mcp` library (1.30.0): a client
showed «ART 1.30.0». Now it is art-tseries's.

**`generate_forecast` with a `.out` name writes `X.inp` (BUG-0277).** The fuf
file it writes is fuf's INPUT; a name in `.out` got `.inp` appended
(`Buffalo_f.out.inp`). Now the extension is replaced, and the tool's
documentation and its reply say that the fuf report janus reads, `X.out`, is
written by `fuf-py X` on that file.

Both found by the use test of the suite (docs/ESTUDIO-prueba-de-uso.md §3,
findings 1 and 3).

## atsw 2.2.2 — 2026-12-24

**The exact likelihood by default in the multivariate engines.** Since
drvarma_v.01 the line that sets AS 311's XITOL was inverted: the default
option truncated the Ξ sequence at 1e-3, and the exact one had to be asked
for. The design, fue and the univariate engines use the exact one by default;
now drvarma and drvec do too:
- drvarma 0.5.0 (the C 5.0) and drvec 0.2.0 (the C 0.14), with the pins
  raised: `drvarma>=0.5.0`, `drvec>=0.2.0`;
- sima-tseries 0.2.7 (`sima-tseries[raw]>=0.2.7`), whose example caches are
  rebuilt with these engines. Not one figure of them moves.

What changes: in a model with an MA part the reported logL is now the exact
one. At the same parameter point the truncated value was up to 7e-6 off. An
optimum on the MA wall can move, and these points depend on the platform:
- Lütkepohl and Poskitt's unrestricted (1, 1, 1): logL −658.93 and log|Σ̃|
  4.736, with the three own MAs outside the unit circle. The approximate
  likelihood gave −660.00 and 4.760.
- The VARMA(1,1) of WTI and CPI in atsw-validate: an optimum on the wall,
  with Φ close to Θ.

**The figures published before this version** for a VARMA or VEC with an MA
part are those of the approximate likelihood.


**`atsw-check`: test the installed suite with one command.** A user runs
`atsw-check` (about 5 minutes) or `atsw-check --quick` (15 s), and the suite
tests itself in a temporary folder:
- the provenance and versions of every package;
- the C engines from binary wheels;
- the four assistants;
- reference results: Lütkepohl and Poskitt's VAR(1), logL −669.129921, and
  the VEC of Lütkepohl's E1, logL 750.524709;
- a whole analysis through the MCP protocol, from art to janus, and every
  engine's command.

It prints a table of package, version, wheel and engine, writes a report to
attach to an issue, and exits with 1 on a failure.

It is the release preflight's two scripts moved into the package (`atsw.check`):
- `pruebas.py` is now `install.py` and `reference.py`;
- `uso.py` is now `use.py`;
- their data are in `atsw/check/data`.

The preflight and `distros.sh` call it with `--ci`, which requires binary wheels
and a PATH without compilers and runs the walk with LF and with CRLF data. CI
and the user run the same code. The servers' stderr goes to a log in the work
folder, not to the terminal.

**`atsw-validate`: the numbers against external oracles.** Install it with
`pip install "atsw[validation]"`; it takes under a minute and can write
`VALIDATION.md` (design: `atsw-suite/docs/ESTUDIO-atsw-validate.md`). Two
tables, about 7 minutes:

**The oracles** (38 rows, `--only oracles`, under a minute):
- **Box and Jenkins' series G:** both estimates the book prints are
  reproduced to every printed digit. Their own least squares (an
  approximation without the determinant) gives θ 0.40 and Θ 0.61; the exact
  likelihood gives θ 0.4018 and Θ 0.5569.
- **statsmodels SARIMAX**, live, agrees on θ to 2e-6. It needs a tight BFGS
  (`gtol=1e-10`): its default stopping is 2e-4 short.
- **R's `arima`** (stored) agrees on the logL to 3e-8, on the differenced
  series. With the differences inside the model, R's diffuse start adds 3e-3.
- **statsmodels VARMAX:** at drvarma's parameter point the exact logL agrees
  to 1e-7, on WTI–CPI and on simulated VAR and VARMA models with k = 2 and 3.
- **A diagonal VARMA** equals the sum of its univariate fue models.
- **Lütkepohl's E1 VEC** is close to Johansen (statsmodels and R `urca`): β
  within 1e-2. Johansen is conditional, drvec exact.
- **R's MTS::VMAe**, the only exact multivariate estimator in R, stops short:
  its point is 7e-4 lower in exact logL.
- **TASTE:** compared privately.

**The replications** of published results, through sima's worked examples:
- **Tiao and Box (1981):** M(l) of Table 12, to the printed digit; the AR(6),
  the spurious feedback at AR(2) (Table 14) and the restricted AR(6) (5.7).
- **Lütkepohl and Poskitt (1996):** the indices (Table 1), and the restricted
  VAR(1) and MA(1) of Table 2. Their (I + M₁B) is translated to (I − ΘB).
- **Jenkins and Alavi (1981):** the univariate V(l) of Table VIII.
- **Johansen and Juselius (1990):** the money demand relation.
- **Tiao and Tsay (1989):** the root of the flour contrast.
- **Martín Manjón and Treadway (1997):** μ = −0.89 % of R3.
- **`--full`** adds the ranks by bootstrap: E1 and Martín Manjón and
  Treadway give r̂ = 1, as the papers do.

A published estimate counts as reproduced within a quarter of the paper's
standard error. Where an example documents why a figure differs, the row says
*differs* and does not fail; there are 13 such rows. Among them are the
bivariate V(l) of Jenkins and Alavi and the rank of Johansen and Juselius,
which the bootstrap does not confirm.

Every number is also checked against the value atsw recorded
(`data/recorded.json`, within 1e-4). The engines' goldens, port against C,
stay in their repositories.

Found on the way: with an MA part, drvarma's reported logL was AS 311 with
its Ξ sequence truncated at XITOL = 1e-3, up to 7e-6 off the exact value.
That was an inverted line, not Mauricio's default. It is fixed in this
version (above): the reported logL agrees with VARMAX to 1e-7.

## atsw 2.2.1 — 2026-12-19

**The suite works on Windows with an MCP client.** On Windows, mtram and sima
hung in their first call, and janus's tools that run fuf answered "not the
program fuf": a DLL loaded, or a child started, while the server reads stdin
from the client's pipe waits forever. Every server now loads what its tools
load when it starts, and its children get no stdin. Found by the use test of
the suite, new in the preflight (`atsw-suite/preflight/uso.py`, the jobs `uso`
and `uso-musl` with `origen = pypi`; docs/ESTUDIO-prueba-de-uso.md).

**The floors.** drtran >= 0.2.9 (BUG-91), sima-tseries >= 0.2.6 (BUG-0022),
janus-tseries >= 0.2.1 (BUG-0001); the rest as in 2.2.0.

## atsw 2.2.0 — 2026-12-19

**janus joins the suite.** `pip install atsw` now brings `janus-tseries`, the
assistant of forecasting and tracking: it computes no forecast, it reads the
files the engines write, judges a larger model by its out-of-sample forecasts,
keeps the tracking of a service and checks the written case of a series
against its sheets and its guion. `atsw-mcp` registers it with the other
three (art, mtram, sima). The preflight installs it, asks it for its version,
starts its server and runs a comparison of two evaluations; its battery runs
with the other seven against what pip installed.

**The floors, the releases of this version.** fue >= 0.1.23, pyfug >= 2.1.1,
art-tseries >= 0.2.7, drtran >= 0.2.8, drvarma >= 0.4.0, drvec >= 0.1.3,
sima-tseries >= 0.2.5, janus-tseries >= 0.2.0; each with its reason in
`atsw-suite/pyproject.toml`. With the old ones, `pip install -U atsw` would not
bring them to who already has atsw.

## art-tseries 0.2.7 — 2026-12-18

**Extra-sample information declares the duration of an event (BUG-0271).**
`guided_intervention` and `incident_configurations` take `evento_hasta`, the
last period altered in the level. With it Call 2 fixes the configuration of
that length at the declared date: L periods from `desde` to `hasta` are L + 1
steps for a transitory event (the return included) and L for a permanent one.
Without it, among the transitory configurations at the date the one in the
AIC band, then the one without an anomalous neighbour, come before the
shortest; the permanent rule of BUG-0268 does not change. Call 2's verdict and
its next call use the configuration extra-sample information fixes, not the
best AIC. On ACT 1743 (an excess in 1743-44) the declared duration fixes
`1/1743×3`, the data's best, instead of `1/1743×2`.

**The warning «Forma sin pasar por la escalera» no longer fires on the forms
art itself proposed (BUG-0267, part D).** The key of the forms art proposed
normalises the date ("1803", "1/1803" and "01/1803" are one period), Call 2
registers the start of every configuration it builds, not only the date it
received, and a step whose gain test proposes the reduction registers the
impulse on the model before it.

**A tool called with an argument it does not have is refused (BUG-0273).** A
misspelt or invented parameter (`umbral_activos`, a duration given in a
parameter that did not exist) was dropped before the tool ran and the answer
came back as if it had been used. Now the call is an error that names the
argument and lists the ones the tool takes; nothing runs. It covers the 52
tools. A call with the right arguments answers as before.

**The LR of two nested models stays in the guion as a test (BUG-0275).**
`compare_versions` computed the LR of a model against the one that restricts
it (the test of an intervention, of one more parameter) and only printed it;
it ended in free text, copied by hand from two rounded likelihoods, or
nowhere. It now writes a row in `contrastes` of the entry of the richer
model: hypothesis, statistic, degrees of freedom, critical values, verdict
and the model it is a restriction of. Its last line says whether it is on
record. Without `guion_path` the guion of the model's folder is used.

**A new annual series starts its axis at the decade.** The second field of
the header of an annual `.inp` is not a period: fue (C) reads it as the number
of years it adds before the first observation on the time axis of its graphs.
art wrote 1 there. A series loaded for the first time now carries the value
that takes the axis to the decade (4 for a series that starts in 1714, so the
axis starts in 1710). A file that already exists keeps the value it was read
with (it needs fue with BUG-0034 fixed; with an older fue it is written as 1,
as before). The estimation does not read the field.

**A guion can be replicated: `guion_replicar` recovers the evidence by
estimating again.** Guiones written before the fields `contrastes` and
`factorizacion` hold only prose, and new ones lack the numbers of the models
nobody tested. The new tool walks the model entries of a guion (all, or
`versiones`, or `solo_adoptados`) and, for each, estimates it AGAIN FROM ITS
`.inp` — the specification with its starting values, not the `.pre`, which is
the optimum: started there the search may not iterate and the covariance may
not be adequate. The estimate is done in memory; the `.inp`/`.pre`/`.out` of
the analysis are not rewritten. The result is compared with the record:
log-likelihood and sigma_a against the entry's `stats` (1e-4 relative, the same
number of observations) and each estimated parameter against the `.pre` on
record, the one with the entry's `pre_sha` (1e-4 on max(1, |θ|); a `.pre` keeps
four decimals). A replicated model gets its formal tests (`run_meg` off by
default) and its AR factorisation appended to its entry as a new `corrida`,
marked `origen: "guion_replicar"` and `partida: "inp"`. A model that moved is
reported with what moved and records nothing. Only when the `.inp` is missing,
or is no longer the entry's (its specification differs from the recorded one),
the tool starts from the recorded `.pre` and says so on the line (`partida:
"pre"`); with neither, the entry is not replicable. One call, one save, a table
with one line per model. No computation changes: the tests come from
`describe_formal_tests` and the factors from the body of `ar_factorization`,
now the shared helper `_factores_del_ar`.

**The guion keeps the numbers of the formal tests, written by the tool.**
`formal_tests` printed each statistic and its critical value to the assistant,
and what reached the guion was the assistant's prose: the verdict without the
figure. When the model is an entry of the guion (`guion_path`, or the guion in
the model's folder; the entry is matched by the fingerprint of its `.pre`), each
test actually run is now recorded in the entry's new field `contrastes`:
`contraste`, `hipotesis`, `estadistico`, `critico` (5 %) and `criticos`,
`veredicto`, `fecha`, and `gl` / `factor` / `frecuencia` where they apply.
`ar_factorization` records its factors the same way in `factorizacion`
(modulus, damping, period and their SE). Append-only: a second run adds a new
dated `corrida`. A model that is not in the guion records nothing and the tool
says so in one line; guiones written before these fields load as before. No
computation changes. `guion.entradas_del_modelo`, `guion.registra_resultados`.

**With d = 2 and an isolated extreme the tools say there is no step
configuration instead of raising (BUG-0270).** `guided_intervention` (Call 2)
and `incident_configurations` returned a Python traceback (`max() iterable
argument is empty`) when the episode admits no configuration of level steps
(E − d + 1 = 0). They now say why and what to check.

**The ladder judges the form by the event, not by the model's adequacy
(BUG-0268, point a).** A rung of the Ockham ladder holds if it resolves the
event: it absorbs its date and leaves no anomalous neighbour. Q and JB belong
to the model; they are reported apart («El suceso y el modelo, por separado»)
and no longer disqualify a form or count as a reason to climb, so a Q that
fails because the ARMA is missing does not change the verdict on the event.
And two steps at the event date whose gain is not distinct from zero are
recommended as one impulse (`1b`), the same form with one parameter less. On
4,983 simulated events with known truth the right form goes from 63.8 % to
77.4 % and the contrary reading (permanent for transitory) stays at 12 %.
`Escalera.falta_estructura`, `Escalera.reduccion`.

**Which interventions stay: the influence analysis and the reason of each one.**
art closed the intervention node on significance (t, Wald, Treadway). In the
school a term of intervention stays if it has an extra-sample explanation or
if it is influential, and significance does not decide it.
`test_interventions(..., influencia=True)` removes each intervention (and, as
a block, those at contiguous dates; pairs and triples with `grupos`),
re-estimates in memory and reports whether a unit-root test (Shin-Fuller, DCD)
changes and whether another parameter moves by more than one standard
deviation; then the final table: date, type, ω̂, ĝ, the extra-sample source,
influential or not, and what follows, plus the extremes left without an
intervention. The source the analyst gives at Call 2 of `guided_intervention`
(`evento_fuente`) is now written in the guion's `intervenciones` node, where
that table reads it. Nothing is removed and no file is touched: the analyst
decides. In the autonomous lane the rule is stated: an intervention stays if
it is influential or the user supplied the event. New module `art.influencia`.

**The ladder does not recommend the scalar rung that fails Treadway
(BUG-0268).** With no rung holding (a model short of ARMA structure that has
nothing to do with the event), the ladder fell back on the reading of the
residual's signature even when that rung left an anomalous neighbour, the
other scalar rung did not, and the gain test of rung 2 said transitory: a
one-year fall came out as a PERMANENT step. In that fallback the rung that
passes Treadway is now preferred, unless rung 2's gain test contradicts it,
and the output says why. And extra-sample information no longer fixes a
configuration by the date alone: within the declared date, the declared nature
(transitory / permanent) chooses, and a fixed configuration out of the AIC band
is said.
**The linear trend the engine has, offered (BUG-0266).** fue has a
deterministic linear trend and art wrote, drew and recorded it, but no tool
offered it: the analyst used a ramp at the first observation or edited the
`.inp`. `confirm_and_estimate(..., trend=True)` adds it, like `easter`, with
d=0 and D=0 (with a difference it is the mean of the differenced series, and
the call says so). `compare_versions` labels it `+trend`, not `+trend(?)`, and
the forecast warning covers it without the Zivot-Andrews paragraph, which is
for a date chosen on the data.
**The figures of the nodes stay with the guion (BUG-0269).** The figure of a
model was copied to `figs/`, beside the guion; the ones the analyst looks at to
decide λ, d, the seasonal route and the orders (Box-Cox, the series at a d, the
ACF/PACF) went only to the temporary directory, the node carried no reference,
and `guion_evidencia` refused a node. Now `guided_identification` keeps each
step's figure with the node it leaves pending, and `guion_evidencia` on a node
version returns what was decided, its evidence and that figure, redrawn from
the `.inp` (and saying so) when the file is gone. The HTML guion shows it.

**The form of an intervention has one source, the ladder (BUG-0267).** The
diagnosis named a form from the residuals (isolated extreme → pulse), the old
adjacency rule the intervention tools had replaced with the Ockham ladder, and
backwards with differences: a step in the level leaves ONE isolated extreme.
Option A repeated it as «forma sugerida», and its `suggest_intervention_form`
call had no `output_path`, so it failed as written. Now the diagnosis gives the
dates without a form, option A's call is complete, and a Call 3 of
`guided_intervention` whose form did not come from Call 2 or the ladder says so
before estimating. Found in a guided session (silver production of New Spain,
1803: art's ladder gave a step; the agent built the suggested pulse).

**The autonomous lane holds for the whole series (BUG-0265).** Only six tools
take `modo`; the others that draw (intervention_analysis,
incident_configurations, ar_factorization, ...) returned their figures and
opened them on the desktop in the middle of an autonomous run, and even the
six opened the viewer before their images were taken out. The lane is now
remembered per series folder: a tool with `modo` sets it (also "guiado", its
default, so the guided lane resets the folder at once); a tool without `modo`
follows it. In the autonomous lane no window opens and the figures are saved
next to the model; in the guided lane nothing changes.

**The autonomous lane asks art for an intervention's form (BUG-0264).** Node 7
of the autonomous protocol now says the form comes from
`suggest_intervention_form`, which specifies in LEVELS (a spike in the
differences is a step in the level, not an impulse), and that the agent may
depart from it only with its reason written in the guion, never without
asking for it. Text only. Found in sima's autonomous trial run, where an agent
fixed a step by hand.

**The autonomous lane, lighter and with its protocol in reach (BUG-0262,
BUG-0263).** `guided_identification` takes `modo="autonomo"`: its figures are
saved next to the model and not returned as images, as the estimation and
intervention tools already did; nothing else in the tool changes with the
lane. A new tool, `protocolo_autonomo()`, returns the autonomous lane's
section of the server instructions, and the first lines of the instructions
name it: a client that delivers only the beginning of the instructions left
the model without the protocol. Found measuring an autonomous univariate for
sima's route V; the rest of what that run found is in
`docs/ESTUDIO-carril-autonomo-para-sima.md`.

**A guion saved in September 2026 exports again (BUG-0107).** Decision nodes
were then stored with `"spec": null`, and the per-version section of
`export_guion_html` read their spec table without checking: the export died
with `AttributeError`. It now reads it as empty; nodes written today carry
`{}` and were not affected. A regression test fixes the old format.

**The repros say what they should.** The audit of the 121 repros of `bugs/`
(each run from outside its folder, with the private data present) found 16
that did not match their report: stale repros that checked the original
proposal instead of the fix that was made (0094, 0103, 0105, 0108, 0113,
0207), broken repro code (0030, 0032, 0103 on numpy 2), witnesses that no
longer show the defect (0054, 0060: exit 2), an invariant tested the wrong way
(0067, 0090 under fdhess), files read relative to the current folder (0006,
0007, 0082, 0087), and two bugs without `repro.py` (0206, 0241). All match
now: 112 fixed bugs exit 0, the open ones 1.

**No personal paths in what ships.** The 0.2.6 wheel carries the bug register
(`art/material/bugs`, which the MCP serves), and eight of its reports named
folders of the author's machine, some of them private; so did `guion.py`,
two tests and the LTF harness. The reports now say "the analyst's notes /
files, not in the repository"; the pass-through test reads its data from
`ART_PASSTHROUGH_CSV` and skips without it. `tests/test_sin_rutas_personales.py`
keeps the paths of personal folders out of everything that ships.
Nothing a user runs changes.

## atsw 2.1.3 — 2026-11-17

**Lo que quedaba de la regla de escala.**

| paquete | antes | ahora | por qué |
|---|---|---|---|
| `art-tseries` | >=0.2.5 | **>=0.2.6** | `compare_versions` compara λ y factores distintos en unidades de la serie (BUG-0260) |
| `drvarma` | >=0.3.3 | **>=0.3.4** | la página HTML de previsión, sin ×100 en niveles (BUG-0026) |
| `sima-tseries[raw]` | >=0.2.3 | **>=0.2.4** | α y su restricción en unidades de cada serie (BUG-0014); las cachés de los ejemplos para drvarma 0.3.4 |

fue, drvec, drtran y pyfug no cambian.

## art-tseries 0.2.6 — 2026-11-16

**compare_versions compares models of different lambda or rescaling factor,
in the units of the series (BUG-0260).** Neither changes the dependent
variable, only its units: with the same differencing operator and the same
sample, the log-likelihood in the units of y,
`l + n·ln(factor) + (lambda − 1)·Σ ln y` (`fue.scale.loglik_y`, the Jacobian of
`factor·BoxCox_lambda`), compares them, and so do AIC, BIC and the LR built on
it. Until now the Delta was suppressed, and between factors the analyst was
told to re-estimate "the same model badly labelled" — since 0.2.5 a factor
other than 100 can be the right one (BUG-0257). Between different `d`, `D` or
`ifadf` the Delta is still suppressed (BUG-0051). σ̂ₐ is shown as the equation
shows it (BUG-0258). The guion map keeps its columns (they are the stored,
engine-unit figures) and now says which groups `compare_versions` can compare.

## atsw 2.1.2 — 2026-11-16

**El factor de reescala, con una sola regla en toda la suite.** Del estudio de
la escala y la auditoría de la escalera completa (atsw-gui,
`docs/ESTUDIO-escala.md`): 100 sigue siendo la convención; lo que se lee va en
las unidades de cada serie, por la regla de los GUI de atsw-gui; cada asistente
comprueba la banda que el optimizador necesita y avisa de factores distintos en
un sistema. Los motores no cambian: mismas estimaciones, misma verosimilitud.

**Las cotas:**

| paquete | antes | ahora | por qué |
|---|---|---|---|
| `fue` | >=0.1.20 | **>=0.1.22** | `fue.scale`, la regla común; el factor se escribe sin perderlo; la página de previsión sin ×100 en niveles (BUG-0028) |
| `art-tseries` | >=0.2.4 | **>=0.2.5** | el factor y su presentación (BUG-0257, 0258, 0259) |
| `drtran[mcp]` | >=0.2.6 | **>=0.2.7** | la comprobación de escala al derecho (BUG-68), el R² (BUG-69), la presentación en unidades de cada serie (BUG-70) |
| `drvarma` | >=0.3.2 | **>=0.3.3** | la tabla de previsión de la escalera (BUG-0025, con el C) |
| `drvec` | >=0.1.1 | **>=0.1.2** | el aviso de factores distintos, como el C |
| `sima-tseries[raw]` | >=0.2.2 | **>=0.2.3** | la búsqueda que no arranca (BUG-0011), unidades de cada serie (BUG-0012), el rótulo del hessiano (BUG-0013), y las cachés de los ejemplos para estos motores |

pyfug no cambia.

## art-tseries 0.2.5 — 2026-11-16

**El factor de reescala, con la regla única de la suite (`fue.scale`; fue ≥ 0.1.22).**
Del estudio de la escala y la auditoría de la escalera completa (atsw-gui,
`docs/ESTUDIO-escala.md`).

- **BUG-0259 (alto): la semilla de μ usa la Box-Cox de fue.** Con λ fuera de
  {0, 1} y d = 0 la semilla caía en otro espacio y fue acababa en el óptimo
  degenerado de BUG-0001: φ = 1.0000 y 26-31 puntos de ℓ por debajo, con
  `converged=True`.
- **BUG-0258: la ecuación dice lo mismo venga el fichero con el factor que
  venga.** μ, los armónicos y la media residual salían en la escala del motor
  al lado de un σ̂ₐ ya convertido (μ = 9959 para una serie de 100), y la regla
  miraba la magnitud del factor: con 10 o 1000, σ̂ₐ salía 0.11 % u 11 % para
  un 1.1 %. Ahora todo pasa por `fue.scale.display_scale`. Con logaritmos y
  factor 100 no cambia nada de lo que se leía.
- **BUG-0257: 100 salvo que no valga.** art mide lo que recibirá el
  optimizador al construir el modelo; si con 100 la dispersión de la serie
  estacionaria cae fuera de [0.1, 1000] elige otra potencia de 10, y hereda
  el factor del fichero base mientras sirva. La ecuación avisa cuando la
  escala del fichero queda fuera de la banda o cuando el nivel es más de un
  millón de veces la dispersión. El factor se escribe sin perderlo.

## atsw 2.1.1 — 2026-11-15

**Los motores en todo Mac desde macOS 11, Apple silicon e Intel, y los arreglos
de art, sima y pyfug.** Hasta ahora la única rueda de macOS de fue, drvarma y
drvec era `macosx_14_0_arm64`: un Mac Intel, o uno anterior a macOS 14,
recibía las ruedas puras, y la suite corría allí sin sus motores compilados.
GitHub retiró el runner macos-14 el 2 de noviembre de 2026, y las ruedas se
construyen ahora en macos-15 y macos-15-intel para macOS 11, el mismo suelo que
los .dmg de atsw-gui.

**Las cotas:**

| paquete | antes | ahora | por qué |
|---|---|---|---|
| `fue` | >=0.1.18 | **>=0.1.20** | las ruedas de macOS 11, arm64 e Intel |
| `drvarma` | >=0.3.0 | **>=0.3.2** | las ruedas de macOS 11, arm64 e Intel |
| `drvec` | >=0.1.0 | **>=0.1.1** | las ruedas de macOS 11, con el C de drvec para los bootstraps |
| `pyfug` | >=2.0.2 | **>=2.0.3** | importar `pyfug.graphics` ya no cambia el backend de matplotlib del proceso (BUG-0009) |
| `art-tseries` | >=0.2.3 | **>=0.2.4** | con λ = 1 los ω de las intervenciones salían ×100 junto a σ̂ₐ (BUG-0253) |
| `sima-tseries[raw]` | >=0.2.0 | **>=0.2.2** | el pliegue de un MA(1) propio ya no se da por convergido (BUG-0008), los `.pre` de la ruta U (BUG-0007), el nivel exacto con la libc (BUG-0009), y las cachés de los ejemplos para estos motores |

drtran no cambia: su único arreglo desde 0.2.6 es de sus pruebas (BUG-65).

## art-tseries 0.2.4 — 2026-11-15

**With λ = 1 the intervention ω are shown in the series' units (BUG-0253).**
The suite estimates with `refactor=100`; with λ = 1 the scaled residual is the
series' units ×100, and since BUG-0033 σ̂ₐ is divided back, but the ω were
not: the same equation showed σ̂ₐ in the series' units and the ω a hundred
times larger (the Fed Funds rate, 1985–1995: `(81.710 − 45.000·B)` for a
0.82 jump). `interventions.escala_omega(model)` applies σ̂ₐ's rule to the ω
when they are PRESENTED: `test_intervention`, `net_gain`, the configuration
table, the ladder, `describe`'s equation, the ramp warning and
`guided_intervention`'s figure. The `.pre` and the engine keep their scale;
the t, p and Wald statistics are ratios and do not change, and with λ = 0 (or
`refactor` < 10) nothing changes.

**Tests that failed only outside the development machine**, found by the clean
install test of atsw 2.1.0 in ten distributions and by the suites on macOS and
Windows (`preflight-atsw.yml`):

- **BUG-0254:** the test of the instrument's version required git and a
  checkout; with art installed and without git it now skips.
- **BUG-0255:** `docs/TOOLS.md` depended on the Python version (from 3.13 the
  compiler strips the docstrings' indentation). `tools/gen_tools_md.py`
  normalises them with `inspect.cleandoc`; the page is the same on every
  interpreter.
- **BUG-0256:** the MEG false-positive marker pinned `[1, 6]` on both sides,
  and f = 1 is on the edge (its MA_f converges to −0.99999994; another libm
  makes it deterministic). f = 1 is now marked as a boundary, not pinned
  either way; the rest is still compared with `[6]`. The MEG does not change.
- On Windows, the `show_fig` tests fix `sys.platform` (they replace the
  xdg-open/open path, which Windows does not take), and the line-endings test
  skips a Windows checkout, which has CRLF by design.

## atsw 2.1.0 — 2026-10-28

**sima modela sistemas cointegrados, y la suite trae un motor nuevo: drvec**, el
porte del programa drvec en C (el VARMA-VEC por verosimilitud exacta). sima
0.2.0 lo usa para el nodo N1c (la pregunta de la cointegración), el rango por
bootstrap paramétrico, el VEC y su largo plazo, y la previsión del VEC en
niveles por el previsor de drvarma. Los bootstraps corren en el C de drvec, que
viaja dentro de su rueda de plataforma.

**Las cotas:**

| paquete | antes | ahora | por qué |
|---|---|---|---|
| `fue` | >=0.1.17 | **>=0.1.18** | el componente determinista por una sola rutina de la suite (lib/fuedet), como lo construye el C de drvec; la piden drvec 0.1.0 y sima 0.2.0 |
| `drvarma` | >=0.2.0 | **>=0.3.0** | la previsión desde parámetros dados con raíces unitarias (`forecast_given`) y los autovalores de GSL desde el motor; la piden drvec 0.1.0 y sima 0.2.0 |
| `drvec` | — | **>=0.1.0** | nuevo: el motor del VEC, explícito como fue y drvarma |
| `sima-tseries[raw]` | >=0.1.0 | **>=0.2.0** | los sistemas cointegrados |

pyfug, art-tseries y drtran no cambian.

**La publicación** (`docs/PUBLISHING.md`) lista ya los ocho paquetes con su
orden, `fue → pyfug → drvarma → drvec → art-tseries → drtran → sima-tseries →
atsw`, y el *Preflight atsw* construye y prueba drvec como tercer motor
compilado: su C encontrado en la rueda, un bootstrap pequeño por él, y el VEC de
r = 1 del E1 de Lütkepohl por sima. En Alpine drvec va con su rueda pura.

## art-tseries 0.2.3 — 2026-10-15

### The differencing contrasts: the AR bounded, the LR checked (BUG-0224, 0232, 0235, 0236, 0242, 0243)

- The subdifferencing DCD bounds the restricted model's dominant AR root at
  ρₘ = 1 − 4/n: under θ = 1 a free AR no longer rebuilds the cancelled ∇ and
  takes the test's power away (Rc: «d−1 was enough» with θ̂ = −0.06 → the ∇
  is genuine, LR 2.69). The verdict reads θ̂ and the AR, not only the LR
  (BUG-0224).
- A non-finite LR is no longer a verdict: it is «no calculable». Salamanca and
  Chamartín (LR = −inf from an AR root at exactly 1) now give a finite LR with
  the ∇ genuine. The closing no longer says «adecuado» while the lower
  boundary does not close (BUG-0232).
- From d = 2 no ∇³ candidate is built and Shin-Fuller does not propose d = 3.
  New `formal_tests(..., modelo_d_menos_1=)`: the d−1/d boundary pair across
  two models, with its truth table (Villaverde: ambiguous) (BUG-0235).
- A negative LR or a negative witness refits the free model from the
  restricted one; what still is not a statistic is «no calculable». «θ→+1 …
  d confirmado ✓» only with the witness in the band of +1 (BUG-0236).
- Shin-Fuller by over-fitting with a negative real root no longer stays
  silent: it gives its φ̂, says the AR side does not support d+1, and the
  closing reads it (BUG-0242).
- The subdifferencing witness is the real MA(q) root nearest +1, not an MA(1)
  added beside it (Moncloa: θ̂ 0.85). Overdifferencing keeps an MA(q ≥ 2)
  next to the witness (BUG-0243).

### Identification (BUG-0223, 0233, 0239, 0246)

- With d = 0, step 3 of `guided_identification` also tests seasonality (on
  ∇y, valid whether the levels are stationary or not) and decides A/B1 with the
  test in front; it used to say «Decisión A» without running it (BXE, F-HAC
  9.58) (BUG-0223).
- `guided_identification` with `pre_path` reads the seasonal route from the
  `.pre`: a Decisión A is no longer written as «D=0 (B1, armónicos
  deterministas)» nor duplicates the seasonality node (BUG-0246).
- Step 4 declares ambiguous the tie of the card —the 0.04 band of the first
  place— not «the first two of the list», which can come from different bands
  (Salamanca: (1,1,1)/(1,1,2)/(2,1,1), not (1,1,1)/(3,1,0)); the list says by
  which criterion it is ordered (BUG-0233).
- ΔAICc leaves the candidates' list (it marks only `[empate]`; the order does
  not change). When the best model by AICc is a persistent mixed one, a
  warning says the integration order may be open and points to `formal_tests`
  (BUG-0239).

### Chaining from a .pre (BUG-0244, 0245, 0252) and the guion (BUG-0234)

- Chaining (`confirm_and_estimate` with `base_pre_path`) takes `p` as a list
  of factors, as the fresh mode: `p=[1, 2]` over-fits AR(1)·AR(2) keeping
  interventions and harmonics. It used to die in a TypeError (BUG-0244).
- Chaining with `n_harmonics`/`seasonal` no longer ignores them: it rebuilds
  the harmonic block over the `.pre`'s (those already there keep their ω, new
  ones start at 0) and the output says what changed. `n_harmonics` defaults to
  `None`: 5 in a fresh model, inherited when chaining. Refused on a D = 1
  `.pre` (BUG-0245).
- Chaining with `ar_f_freqs` adds the fixed-frequency AR(2) factors the `.pre`
  lacks; those it carries are structure (BUG-0034) and stay. It used to drop
  the argument in silence (BUG-0252).
- `guion_node(..., conclusion=True)` declares that a node concludes on models
  already estimated (e.g. «d = ambiguo» hanging from the adopted one);
  `guion_map` marks it «∎ conclusión» and stops counting it as a «decisión sin
  modelo estimado detrás». It must hang from a model (BUG-0234).

### What the run of sima's lutkepohl_poskitt example found (BUG-0247–0251)

- Box-Cox: a fork (horquilla) and «ambigua» no longer print together; the
  fork is the domain's to decide, and the next step is d (BUG-0247).
- Five texts that did not match the model: the AR(2) note only for a complex
  AR factor; «procede a la identificación ARMA» not on a chosen white noise;
  no standard-error warning without parameters; fue's fixed AR placeholder is
  not «the model's AR» (BUG-0248).
- `intervention_analysis` call 1 also calibrates the model's own ARMA lags on
  the series without it: «Este modelo ya tiene AR(1)» says whether the order
  may be fabricated by the event (Minneapolis: marginal, the 12/1973–01/1974
  pair makes 33 % of r(1)). Call 2 explains the legend's scale factor
  (BUG-0249).
- Chaining with p = q = 0 removes the base's AR (BUG-0250).
- Adopting another model of a tie records `coincide = "empate"` and says
  «elegido dentro del empate (la propuesta era …)»; `guion_map` marks it
  «⇄ dentro del empate» (BUG-0251).

### fue >= 0.1.17

The finite-difference Hessian's standard errors and their method
(`se_method`, fue/BUG-0015), which art reads to decide whether its BFGS-path
defences apply, and the engine in the guion's seal (fue/BUG-0024).

### d moves one step at a time, from where it stands (BUG-0226, BUG-0227)

- From d only d+1 is proposed, never a value below the confirmed d; from
  d ≥ 1 the next difference needs both ADF and KPSS to see a unit root at d.
  One rule (`policy._un_paso_desde`) for step 2, step 3 and the autonomous lane.
- Step 3 tabulates only rows d and d+1. With seasonality detected it says why
  the question of another difference is deferred (untreated seasonality takes
  the power of the tests).
- The `d` node records the d the text recommends, not the raw table's.
  Test: `tests/test_bug_0225_0231_guiado_ipc_es.py`.

### Identification: no AICc before estimation except to break ties

- Mixed ARMA candidates (p≤3, q≤2) all enter the list and are placed by the
  similarity of their searched template, like the pure ones; the AICc gate
  (best four) is gone. Same mean accuracy on the ARIMA and three-engine
  batteries (`ART_18/tests/results_*_gate_{aicc,similitud}.txt`); the ARMA(1,1)
  .95/.7 rises from 64/90 % to 72/100 % top-1/top-3. `ART_MIXTOS_POR=aicc`
  restores the old gate.
- Step 4 shows ΔAICc only for the candidates tied in similarity for first
  place, the one place where it decides. The tie-break itself stays: between
  candidates of equal size, both pure, the AICc picks (without it Series G's
  airline loses first place, `test_bug_0192`).

### guion_adopt reads an ARMA(0,0) as ARMA(0,0) (BUG-0241)

- The `.inp` filler of a random walk (an AR(1) fixed at zero) no longer closes
  the pending `ordenes` node as ARMA(1,0): a factor whose flags are all fixed is
  not an estimated order. Test: `tests/test_bug_0241_adopt_arma00.py`.

### Guided lane: wording, ties, over-fitting and the Q (BUG-0225, 0229–0231)

- Box-Cox quotes both correlations with their sign (BUG-0225).
- A declared tie of orders leaves the `ordenes` node pending until
  `guion_adopt` or `guion_node` closes it; `guion_node` closes a pending node
  instead of appending another (BUG-0229).
- A model whose last AR/MA coefficient is not significant is not offered for
  adoption; "sobreparametrizar" estimates p+1 and q+1 (BUG-0230).
- The diagnosis quotes Q at s, 2s and 3s next to the deciding 3s+3 (BUG-0231).
- BUG-0228 retracted: exact ML confirms art's ΔAICc.

### The guided lane writes its own guion (BUG-0207)

- `guided_identification(guion_path=…)` writes each node (λ, d, seasonality,
  orders) pending with the tool's proposal; the next call confirms it, and
  `coincide` compares values. Call 1 writes the `dominio` node, or asks for
  its `expectativas`. `confirm_and_estimate` closes the orders node.
- A model that passes Q(3s+3) and rejects at s or 2s is drawn `Q⚠(12,24)`,
  not Q✓, and its conclusion says so.
- The diagnosis findings go to `problems_found` of their own version.
  New `guion_annotate` appends to a recorded entry.
- `parent=` in `confirm_and_estimate` and `record_version`.
- New `guion_adopt`: ✓ without duplicating the entry.
- The instrument warning of `guion_map` ignores decision nodes.
  Test: `tests/test_bug_0207_el_guion_del_carril_guiado.py`.

### guion_node compares values, not strings (BUG-0217)

- «λ=0» and «0 (logaritmos)» are the same decision; an incomparable pair
  is left unrecorded instead of counted as a correction.
- `coincide="parcial"` is accepted.
- `parent=-1` skips abandoned entries.
  Test: `tests/test_bug_0217_coincide_y_parent.py`.

### guion_map: "sin estimar" only for real specifications (BUG-0221)

- A trailing node that specifies nothing (forecast, conclusion) is no
  longer reported as a model specified and not estimated.
  Test: `tests/test_bug_0221_especificada_sin_estimar.py`.

### The autonomous lane saves its figures next to the model instead of returning them (BUG-0208)

- With `modo="autonomo"`, `estimate_and_diagnose`, `confirm_and_estimate`,
  `guided_intervention` and `suggest_intervention_form` write each figure as
  `<stem>__<hash>.png` next to the `.inp/.out/.pre`. They return one line with
  the path instead of the image: about 58 KB less context per call. The guided
  lane is unchanged, and `con_figuras=True` returns the images in autonomous
  mode too. Test: `tests/test_bug_0208_figuras_del_autonomo.py`.

### `get_out_report(resumen=True)`: the .out in ~1 KB for the autonomous lane (BUG-0222)

- The full `.out` is ~40 KB, and the autonomous lane read it dozens of times
  for a few numbers. `resumen=True` returns parameters with s.e. and t,
  σ̂ₐ, ℓ/AIC/BIC, high correlations, roots, Q at 12/24/36/39 with d.f. and
  p, JB and dated outliers: 1.2 KB against 39–42 KB on the P02 series. The
  default is still the verbatim `.out`.
- The `.out` reader took the residual count from the date ("from 2/2011"
  gave n = 2); fixed. Test: `tests/test_bug_0222_get_out_report_resumido.py`.

### Step 4 respects step 3's "no seasonality" (BUG-0209)

- With D=0 and no seasonality detected, `guided_identification` step 4 no longer
  lists seasonal (P,0,Q)_s candidates or suggests `n_harmonics=5`. It repeats
  step 3's test and passes `estacional=` to `describe_identification`. Test:
  `tests/test_bug_0209_sin_estacionalidad_sin_candidatos_estacionales.py`.

### The d node no longer says "consenso" over an ambiguous row (BUG-0210)

- The unit-root summary reads the verdict of its row: an ambiguous row says
  which test disagrees and where the consensus is. The ADF sentence of the
  seasonality support reads its own p. Test:
  `tests/test_bug_0210_ambiguo_no_es_consenso.py`.
- Step 2 gives the d the analysis starts from, and when the trend rule sets it,
  it says so: the trend in the plot decides, and the ADF has no power there.

### No % on a log level; the residual histogram is a density (BUG-0219)

- The step 2/3 series figure no longer shows the mean of ln y (or of an
  unlogged series) in % ("w̄ = 429,39 %"). The residual histogram's axis is
  "densidad", not "%", through pyfug 2.0.2's `percent=` and `density=`
  (pyfug BUG-0008), in every series and residual figure. Requires
  `pyfug>=2.0.2`. Test: `tests/test_bug_0219_escalas_y_rotulos.py`.

### The latent outlier scan gives one verdict (BUG-0212)

- A lag changes verdict only if it crosses the band by a margin: from
  |r| > 1.25·band to |r| < 0.75·band, one standard error of r(k). Smaller
  crossings are named but decide nothing. Only the lags that identify the
  model decide: 1–12 and, with seasonality, s, 2s, 3s. The verdict names
  that window.
- The distortion level is reconciled with the calibration: "leve" never
  goes with "cambia la identificación", "fuerte" never with "no cambia".
  The scan's band is 2/√n, the calibration's.
- With ARMA already estimated the latent line no longer says "NO fijes p y
  q". Test: `tests/test_bug_0212_el_escaneo_latente_no_se_contradice.py`.

### formal_tests: the root's sign, the pair's closing (BUG-0215)

- Shin-Fuller only tests a positive real AR root, the one closest to +1. A
  root near −1 (frequency π) was read as one near +1 and gave "considerar
  d+1". With no positive real root there is no statistic: in f=0 the DCD
  decides alone, and the closing says it is one-sided.
- The f=0 pair says which side says what in both directions, and the
  closing reads it: a discrepant pair no longer ends in "El modelo es
  adecuado".
- No "Ningún contraste aplicable" after a printed DCD. The DCD states that
  the base model's AR stays in its candidate. Test:
  `tests/test_bug_0215_formal_tests_raiz_negativa_y_cierres.py`.

### The diagnosis says one thing, about the model it estimated (BUG-0211, 0213, 0214, 0216, 0218, 0220)

- The diagnosis verdict, the §3 conclusion and the §4 reformulation read one predicate (`clean`): a REVISAR caused by the residual mean or by residual seasonality no longer ends in «No procede reformular: el modelo se sostiene» (BUG-0211). Test: `tests/test_bug_0211_veredictos_contradictorios.py`.
- The reformulation alternative is chosen by the out-of-band residual ACF/PACF bars, not by the lag of the rejecting Q (which accumulates 1…k): ES_CORE m01 now proposes the regular part (BUG-0213). Test: `tests/test_bug_0213_la_q_de_12_no_es_el_retardo_12.py`.
- One Jarque-Bera everywhere: fue used ⌊n/6⌋ (copied from the old C) and now uses n/6 like the current C, scipy, pyfug and art (fue BUG-0026), so the diagnosis and the `.out` agree (BUG-0214). Test: `tests/test_bug_0214_el_jb_de_la_diagnosis_y_el_del_out.py`.
- Equations are the estimated model: no «(1 − 0·B)» for the (0,d,0) AR placeholder, no phantom φ(B) in the guion's form, and record_version shows the coefficients with their standard errors, read from the `.out` (BUG-0216). Test: `tests/test_bug_0216_ecuaciones_que_no_son_el_modelo.py`.
- The diagnosis's extreme residuals carry their date and the .out's z (population SD): «11/2008 (obs 82, z=-5.50)»; the date does not move with d (BUG-0218). Test: `tests/test_bug_0218_anomalos_con_fecha.py`.
- guion_map warns when its versions differ in d, D, λ or ifadf and groups them: logL/AIC/BIC compare only within a group (BUG-0220; compare_versions already did, BUG-0051). Test: `tests/test_bug_0220_aic_entre_d_distintos.py`.

### The seasonality test: the HAC F to identify, the OLS F on residuals (BUG-0206)

- A size-and-power study (`research/seasonal_test`) of six tests, under 16
  ARMA dynamics and three sample sizes. No test dominates. The HAC F has
  more power and is liberal on white-noise or MA differences.
- Identification keeps the HAC F: it is a screening step, and a false
  positive is pruned later in the model.
- `detect_seasonality(..., test="ols")`, and the residual diagnosis uses it.
  There H0 is white noise, where the HAC F gave 18% false alarms at n=216
  (30% at n=120) and stopped models from coming out "clean". Test:
  `tests/test_bug_0206_contraste_estacional.py`.

### `art-mcp --help` and `--version` answer and exit (drvarma BUG-0014)

- They used to start the stdio server, so the command seemed to hang.
  Test: `tests/test_cli_help.py`.

### The f=0 DCD caveats say what was measured (BUG-0011)

- The over-differencing DCD at f=0 is the regular MA(1) DCD. Its candidate
  drops the mean and keeps the harmonics, which do not resonate at f=0: the
  5 % critical value is ≈2.15 at n=216 (exact engine, 4000 replications),
  not the resonance collapse the caveat implied.
- fue's ℓ(θ=1) agrees with the exact banded likelihood: in 500 simulations
  under H0 and on the real IPC_ES (LR 18.638 with both). The caveat about
  fue's boundary jump is replaced by what the number means: θ̂ near 1 but
  invertible is real persistence.
- Validation script: `research/sf_meg/validate_f0_boundary.py`.

### The guion says which fue engine estimated (fue BUG-0024)

- `version_instrumento()` appends fue's version and its engine, for example
  «art 0.2.3 @abc · fue 0.1.17 (motor C)». It says «(motor Python)» when
  the C extension did not load and fue fell back to its Python port.
- With fue < 0.1.17, which does not expose the engine, the seal carries only
  fue's version.

### No more fue.plots

`model_detection.py`, `seasonal_detection.py` and `mcp_server.py` take their
axes-level pieces from pyfug (`pyfug.graphics.panels`,
`pyfug.statistics.acf_pacf_max`). `describe._rejilla_estacional` uses pyfug's
`seasonal_lags` instead of a copy of `fue.plots._draw_acf_panel`. art no
longer imports `fue.plots`.

### One graphics engine: the identification and diagnosis figures are pyfug's

- The HTML identification report (`save_identification_report`,
  `save_listing`) drew its own listing and Box-Cox figures, with its own
  geometry and a year axis that followed none of fug's rules. Each row of
  the listing is now pyfug's `plot_combined`, the figure of fug -c and of the
  guided lane, and `plot_boxcox_selection` is pyfug's m-dt pair. The internal
  `_listing_figure`, `_draw_series_standardized` and `_plot_mdt` are gone.
- `plot_diagnosis` and `plot_diagnosis_histogram` no longer go through
  `fue.plots`. With a fitted model they are `figura_residuos` and pyfug's
  histogram; without one, pyfug draws the undated residuals.
  `identification.py` and `diagnosis.py` stop importing `fue.plots`.
- The guided identification figure (`_plot_series_at_d`) and
  `describe_identification` pass pyfug the series' original start, with the
  lost observations in `timeout`, so the year axis starts where fug C starts
  it. They also pass fug C's lag rule (BUG-0190); the guided figure used
  pyfug's default.

### With form="auto", the ladder's rung 2 is built whole (BUG-0204)

- When the Ockham ladder chose rung 2 (N steps), `suggest_intervention_form`
  built one step with a single ω. `n_omega=0` was normalised to 1 before it
  was read as «requested», so the BUG-0079 override always fired. On WTI
  12/2014: chosen AIC 1482.95, built 1497.90.
- The request is now read first. An explicit `n_omega` still wins.

### The mean line cites the measure that decides (BUG-0203)

- With μ in the base model, `guided_identification` decided by that μ but
  printed the t of the differenced series: «t=+0.83 → Sí». It now cites the
  base's μ̂, SE and t, and gives the series' drift as context on its own
  line.

### No covariance warning on a model with no parameters (BUG-0202)

- An ARIMA(0,1,0) without μ, the base model of any analysis, came out with
  «TODOS los errores típicos de arriba NO son válidos» over an empty table.
  `covariance_is_degenerate` now returns False when there are no parameters.

### The Ockham ladder judges the scalar rungs at the event date (BUG-0201)

- Aligned with the mechanism's configuration (BUG-0156), the ladder put
  rungs 1a and 1b at the configuration's start. `suggest_intervention_form`
  then built the chosen scalar intervention at the requested date. The
  reported AIC and ω, and the domain warning, belonged to another model:
  on the 09/2012 VAT rise in Spain's CPI, a «permanent fall» was reported
  for a rise.
- `escalera_de_ockham(at_simple=, fecha_simple=)` puts the scalar rungs at
  the event: the requested date, or the episode's first extreme by default.
  Rung 2 stays the configuration. The report states both dates.

### The seasonal plot is in calendar order (BUG-0200)

- `detect_seasonality` returned the effects in sample order, and the plot
  labelled them Jan…Dec. A series starting in February came out one month
  off. The effects are now rotated to calendar order from `ts.start`.
- The title says what the bars are: the seasonal effect on the level (in
  100·ln y), estimated on ∇^d. The means of ∇ by month are the differences
  between consecutive bars.

### Chaining from a .pre applies the requested d (BUG-0199)

- `confirm_and_estimate` with `base_pre_path` used to keep the `.pre`'s d while
  the header printed the requested one. Now `lam`, `d` and `D` default to
  `None`, which means inherit when chaining and the old defaults on a fresh
  model.
- A different d is applied, with the deterministic terms kept and the mean not
  inherited. The output says so.
- A different λ or D is refused: that is a reformulation.
- The header, the scan and the guion read d and D from the estimated model.

### The guion records where the analyst corrected the assistant (BUG-0110)

- Each node carries `propuesta` (what the assistant proposed) and `coincide`
  (whether the decision took it); the lane goes once in the guion's header
  (`carril`). `guion_node(propuesta=, coincide=)`.
- `guion_map` marks corrected nodes with ✎ and counts them; the HTML says so.
- The guided protocol asks for the proposal at every node. Old guiones load
  with `coincide = None`.

### Every figure says where it is (BUG-0147)

- `_cita_figuras` cites each figure's path in the envelope's text, before the
  end-of-turn marker. The six tools that composed their envelope by hand
  return through it; the frontier test passes across the MCP boundary.

### One list of seed-contaminated standard errors (BUG-0124, BUG-0151)

- `diagnosis.seed_contaminated_indices` joins the exact seed, the near seed
  and the ROTATED seed (`seed_directions`: covariance eigenvalues at 2/n; the
  parameters loading on them). The warning's count, the equation's ✗ marks and
  the correlation tool's warning all come from it, so they agree.
- With fdhess (fue 0.1.17) the list is empty. On the BFGS fallback it is what
  catches the partial degeneracy (RATIO_m50: four, not one) and the rotated one
  (ITCER fase 1).
- The root of BUG-0151 is fue 0.1.17's fdhess. Re-estimated, the report's ITCER
  models meet its validation: ω s.e. 2.32 and 2.18, block correlation ≤ 0.11.

### The domain in the orders node (docs/DISENO-dominio-en-los-ordenes.md)

- The procedure of the design study, with its decisions of 2026-09-30:
  - `art.dinamica`: the card of implied dynamics — ψ, roots and periods,
    forecast weights on the levels (finite, infinite, alternating), Σψ, the
    reading of each (∇, MA) pair (a stochastic mean with 1 − θ; θ < 0
    alternates; an MA root near 1 sends the question back to d or D) and the
    materiality (the largest forecast difference to H = 2s in σ; under 0.25 σ
    the choice is interpretative). It reproduces the study's PGAS example.
  - On a GENUINE tie — the identifier's first-place band (BUG-0198) holds more
    than one candidate — the identification listing carries the card by
    itself, with how to use it.
  - `guion_node(nodo="dominio")` requires `expectativas`: the dynamics the
    theory expects for the class, declared before the candidates are seen.
    `criterio` ("estadístico" | "dominio" | "uso") records how a tie was
    decided; "dominio" requires a declared expectation. The docstring carries
    the fixed decision format.
  - The protocol: the dominio node before call 1 (guided) and as node 1
    (autonomous) asks for the expectations; the AR(1)/MA(1) rule becomes the
    worked example of the procedure.

### The identifier finds the AR(2) with complex roots (BUG-0198)

- The candidates' templates are searched again, as in ART_18 (Yule-Walker for
  a pure AR; the grid and the fitted coefficients for models with an MA): the
  single representative AR(2) had real roots and could not oscillate, so a
  cycle — what the school looks for in monthly CPI — ranked behind the AR(1).
  A complex AR(2) now comes first in 12 of 12 simulated series (1 before), and
  the muskrat's AR(2) first.
- The C's stationarity guard (Σ|φ| ≥ 0.99 rescaled to 0.95), which flattened
  exactly those AR(2), is replaced by a contraction that keeps the period.
- The order is the pattern's; ties within 0.04 go to fewer parameters, then
  pure before mixed, then the lower AICc. Every candidate carries its AICc
  and Akaike weight as information.
- The theoretical ψ weights run on `scipy.signal.lfilter` (same numbers,
  ~150× faster).

### Annual data have no seasonality to test (BUG-0196)

- With freq = 1 node 3 no longer publishes a HAC F with zero numerator
  degrees of freedom, an empty figure and the B1/B2 routes: «datos anuales:
  D = 0 por construcción», and a cycle of several years is left to the AR
  (`describe_seasonality` answers so for every caller, `run_full` included).
  The identification listing no longer recommends harmonics for annual data
  (nor for Decision A without saying so), and says ARIMA, not SARIMA.
- The Q that decides keeps at least 2 degrees of freedom: when the
  convention leaves fewer (annual data, long models), the lag moves up to
  n_arma + 2; the residual figure takes the same lags.

### Node 3 says one thing about d (BUG-0197)

- «Considera d=2», «Punto de partida recomendado: d = 1, no 2» and «Reentra
  con d=2» came out together. Now one decision: another difference is
  invited only when both tests at the current d see a unit root; when they
  disagree (the muskrat: ADF p = 0.14, KPSS accepts) it stays at d with the
  caveat that Shin-Fuller and the DCD decide on the estimated model.

### Identification can propose a high-order AR (BUG-0194)

- An AR of order 4 or more could never enter the list: `p_max` was 3, the
  cut on three quiet lags swallowed the s/2 lag, and the representative AR
  template (0.5/(i+1)) is not stationary from p = 4 on, so those candidates
  vanished in silence. Now `p_max` = max(3, s/2) (6 in monthly); an AR of
  order s/k >= 4 (monthly: 6, f=2; 4, f=3) enters when the PACF bar there is
  ISOLATED (the lags from 4 up to it inside the band) — typically HYBRID
  seasonality badly represented by a regular AR, which the MEG then settles —,
  so a block of significant lags — persistence, as in an
  under-differenced series — does not open it; a complete AR of order >= 4 is
  templated by Yule-Walker on the empirical ACF. MA orders are capped at
  q <= 2, Q <= 1.
  On HICP_ES_m01's residuals (PACF bars at 1 and 6) the AR(6) is now listed.

### One Q of the residuals, one label (BUG-0195)

- The residual scan reported a Ljung-Box without discounting the ARMA
  parameters, under the diagnosis' label: on HICP_ES_m02 it said "pasa"
  (p 0.179) where the diagnosis said "falla" (p 0.043). Both now publish the
  same Q, labelled with the lag AND the degrees of freedom:
  «Q(39 retardos, 32 g.l.)».

### art without statsmodels

- **The theoretical ACF/PACF is ART's C simulator**, ported in
  `art._acf_teorica` (ARMA.c: ψ weights truncated at 2000 terms,
  autocovariances, Durbin-Levinson), in the Box-Jenkins convention by
  construction, so BUG-0192 cannot come back. One deliberate difference with
  the C: in mixed models the MA is the full multiplicative product (the C's
  mixed branch drops the θΘ cross term; its pure-MA branch has it).
- **ADF and KPSS are written from the literature** in `art._raiz_unitaria`
  (MacKinnon 1994/2010; KPSS 1992 with Hobijn et al. 1998), not ported from
  the C, whose ADF p-value comes from a Student t and whose KPSS "5 %" value
  switches columns by n. They reproduce what art called before
  (statsmodels' `adfuller(autolag="AIC")` and `kpss(regression="c",
  nlags="auto")`): on 308 series, the same lag, the same verdict at 5 %, the
  statistic to 3e-10 and the p-value to 4e-13.
- statsmodels moves to the `dev` extra, where `tests/test_sin_statsmodels.py`
  pins the agreement. pyfug drops it too (its ACF, PACF and Ljung-Box).

### Identification proposes the airline on series G (BUG-0192)

- **The MA template had its sign inverted by the port.** ART's C builds the
  theoretical ACF in the Box-Jenkins convention, (1 − θB)(1 − ΘBˢ); the port
  passed the C's θ, Θ > 0 to statsmodels' `ArmaProcess`, which reads them as
  (1 + θB)(1 + ΘBˢ). Every MA added moved the template away from a series with
  negative bars: on ∇∇₁₂ ln of Box-Jenkins' series G the airline came fourth.
  It is now first (0.879). On Spain's CPI 2002–2019 the regular part stays
  ambiguous between AR(1) and MA(1), a known property of that series.

### formal_tests runs the DCD of the seasonal MA (BUG-0193)

- The test existed (`dcd_s`, BUG-0039) but only the autonomous lane used it.
  The formal-tests report now has its section, with the DCD Table 3.2 law and
  the verdict (the ∇ₛ is genuine, or superfluous: back to B1), and a Θ on the
  wall enters «Reformulación necesaria». Airline, series G: Θ̂ = 0.557,
  LR = 30.6 against 2.31.

### Standard errors: art checks which Hessian fue used (fue/BUG-0015)

*In English from here on.*

- **What changed in fue.** fue 0.1.17 computes standard errors
  from the finite-difference Hessian at the optimum and says so in
  `FitResult.se_method` (`"fdhess"`, `"bfgs (fdhess: …)"`, `"none (…)"`) and
  in the `.out` (`Standard errors: <method>`).
- **art's defences now apply only when the method is not fdhess.** These
  defences were built around the BFGS-path problem:
  - the seed and near-seed detectors, the ✗ marks and the warnings of
    BUG-0027, 0041, 0060, 0090 and 0168;
  - the refusal of `estimar()` on a `.pre` (BUG-0159).

  They stay in force with an earlier fue (no `se_method`) and when fue falls
  back to BFGS, so art still works with fue 0.1.16.
- **With fdhess, `estimar()` accepts a `.pre`.** Its SEs equal the `.inp`'s,
  so the reason for refusing is gone.
- **When there are no SEs** (`"none"`), art says so instead of blaming the
  BFGS seed.
- **An old `.out`** (no `Standard errors:` line) is still read as the record
  of what was published. `get_out_report` and `guion_evidencia` add that its
  SEs come from the BFGS path and can be recomputed from the `.pre`, with the
  same estimates.
- **Rule 1 of the file convention** in the MCP instructions now describes
  the three cases.
- **Fix to the `.out` reader** (`lee_out`). It split the covariance matrix
  on spaces. fue writes each term as `%13.9f` with no separator, so a value
  of 100 or more merged with the previous one. Terms are now separated by
  their nine decimals.

## art-tseries 0.2.2 — 2026-09-25

Por el criterio de la 0.2.1 —en la línea 0.2.x sólo entran defectos que
comprometen el uso—, y los de esta versión lo hacen: **tres herramientas no
funcionaban en ninguna instalación limpia**, y dos figuras y un texto publicaban
números incorrectos. Exige **fue ≥ 0.1.16** y **pyfug ≥ 2.0.1**.

### Las dependencias — BUG-0191 (crítico)

`generate_forecast`, `update_and_forecast` y `sps_dashboard` fallaban en toda
instalación limpia con `write_forecast_report requires jinja2`: el informe de
previsión es de fue y necesita su extra `report`, y art dependía de `fue` a
secas. **La 0.2.1 publicada lo tiene.** Nadie lo vio porque en los entornos de
desarrollo jinja2 estaba por otra vía. Ahora `fue[report]`, y además `pandas` y
`openpyxl` —la lectura de Excel de `load_data`—, que llegaban de rebote por
pyfug. Una prueba exige que todo lo que art importa esté declarado.

Se encontró probando las ruedas en un entorno limpio antes de publicar, y ese
paso entra en el procedimiento: `docs/PUBLISHING.md` §5.

### Una sola figura de residuos, con la Q bien rotulada — BUG-0165, BUG-0190

Había dos figuras de residuos + ACF/PACF para el mismo modelo. El carril guiado
dibujaba con pyfug; `record_version`, `build_model`, `full_report` y
`save_diagnosis_report`, con `fue.plots`, que rotulaba **Q(28) donde el test
tiene 39 grados de libertad** —restaba también los armónicos— y fechaba mal el
primer residuo. `build_model` además enseñaba una y guardaba en el guion la
otra. BUG-0165 se había aplazado como «un número correcto mal presentado»; no lo
era, y se reclasificó.

La de pyfug tampoco rotulaba bien: con `npar=0` el paréntesis eran los retardos
(Q(39) donde son 38). La identificación sobre los residuos de un `.pre` salía
×100. Y el recuento de ARMA del **texto** no contaba los factores de frecuencia
fija que introduce el MEG: en un modelo reformulado, la Q tenía un grado de
libertad de más por factor — **su p-valor cambia, y con él puede cambiar el
veredicto**.

Ahora `diagnosis.figura_residuos` es el único constructor, para las seis vías, y
el conocimiento del modelo —ARMA estimados, desfase de la diferenciación, regla
de retardos de fug C— vive en `fue.diagnostics` (fue/BUG-0023): art delega.

### El `.inp` que escribe art — BUG-0187, BUG-0188, BUG-0189

* **0187** — `_write_inp` no escribía la columna de datos de los deterministas no
  estándar: un regresor externo volvía idénticamente cero.
* **0188** — los datos de la serie se escribían con `.6f`, truncados.
* **0189** — la media se leía de `model.mu`, que no existe (es `mu0`): el guion
  registraba μ = 0 siempre, y los clones de la escalera perdían la semilla.

### Documentación

* `docs/DISENO-dominio-en-los-ordenes.md` — el dominio en la elección de los
  órdenes ARIMA como procedimiento y no como una regla por disyuntiva. Diseño
  para la 0.3; no hay nada implementado.
* `TODO.md` — para la 0.3: la figura de un modelo dibujada por fue con pyfug como
  extra opcional, y el estudio para retirar statsmodels de pyfug y de art.

### Lo que no entra, aunque estaba en la lista de la 0.2.2

El README de PyPI todavía describe mal el carril autónomo, `DEEPSEEK_MCP_SETUP.md`
promete de más, y los demás puntos de «PARA 0.2.2» en `TODO.md` siguen abiertos.

## art-tseries 0.2.1 — 2026-09-12  ·  congelada el 11, validada el 12

La 0.2.0 estaba en PyPI con defectos que la corrida guiada de ITCER destapó y sin
funcionar en Windows. La decisión del analista fue **no subir de versión hasta
depurar la que hay**: saltar a una 0.3 sobre una base que no funciona no tiene
sentido. Ésta es esa depuración.

**A partir de aquí sólo entran defectos MUY GRAVES que comprometan el uso de la
herramienta.** Lo demás espera a la 0.3.

### El nodo de intervención, depurado — 16 defectos

Es la diferencia entre la 0.1 y la 0.2, y era lo que había que arreglar antes de
seguir. Todos salieron de corridas guiadas reales —ITCER y FOOD de la UEM, que
cubren el covid y Ucrania— y de un estudio de campo sobre 75 modelos guiados y
173 intervenciones.

**Lo que el nodo no sabía hacer, y ahora sabe**

* **La ganancia NETA de un episodio repartido** (0157). Un suceso con vuelta
  diferida —la caída y la recuperación separadas por períodos tranquilos— no cabe
  en una sola intervención. `test_interventions(..., ganancia_neta=[i, j])`
  contrasta H₀ Σᵢωᵢ(1)=0 y da TRES lecturas, no dos: vuelve, vuelve EN PARTE,
  no vuelve. La del medio es la que el catálogo no sabía nombrar.
* **Reformular** (0162). `rehacer=True` retira la intervención del suceso y pone
  la nueva en su lugar. Antes había que volver a mano al `.pre` anterior, y
  apuntar al fichero equivocado la dejaba dos veces sobre el mismo suceso.
* **El denominador δ(B)** (0161, 0163). Estaba cableado de punta a punta y no
  tenía grifo: 0 de 216 `.inp` del corpus llevaban un δ. `n_delta` abre la forma
  racional ω₀/(1−δB) —dos parámetros donde N escalones gastan N— con la semilla
  en 0.0 (medido: 0,9 da un óptimo espurio 248 puntos de AIC peor) y con δ
  entrando en el control de admisibilidad, porque una raíz dentro del círculo es
  una respuesta explosiva que la diagnosis no delata.
* **Reducir, no sólo quitar** (0123). Un escalón con ganancia nula es un impulso
  de un orden menos: la fórmula estaba escrita en un comentario y nunca llegó a
  ser comportamiento. Medido, la reducción devuelve ΔAIC = −2,00 exactos.

**Lo que el nodo afirmaba y no podía**

* **0157** — el aviso «la explicación no concuerda con el contraste» se daba
  sobre un contraste que **sitúa** la vuelta en vez de buscarla. Con
  `transitorio` declarado, la discrepancia no se puede establecer nunca.
* **0155** — `evento_naturaleza` admitía dos lecturas y el analista necesitaba
  una tercera. Ahora son tres, el enum **viaja en el esquema** (un `Literal`, no
  prosa que el cliente recorta) y declarar la tercera manda al instrumento que
  la mide.
* **0156** — la llamada 2 daba DOS recomendaciones sin jerarquía, y encima desde
  fechas distintas. La escalera se alinea con el arranque del mecanismo, y cuando
  discrepan se dice que el mecanismo acota la FORMA y la navaja la SOFISTICACIÓN.
* **0152, 0153, 0154** — la misma pantalla: un rótulo que tomaba como sujeto la
  banda cuando la decisión es del modelo; un pie de figura que contradecía al
  veredicto; y el veredicto impreso tres veces.

**El convenio de ficheros, que era una costumbre**

* **0159** — «nunca se estima desde un `.pre`» se sostenía con un
  `RuntimeWarning` que ningún carril lee y un alias que escondía la operación.
  Ahora `estimar` se NIEGA, y dice por dónde salir.
* **0158** — `compare_versions` reestimaba teniendo el `.out` delante. Y su
  primer arreglo **nació muerto**, tragado por un `except` mudo; lo destapó una
  prueba que altera el `logelf` a un centinela, porque el dato tiene que VIAJAR.
* **0160** — cinco avisos del método vivían dentro de `except Exception: pass`.
* **0164** — y al negar el `.pre` se cerraron las cuatro puertas del carril
  guiado para el encadenado, que es su modo normal. La regla queda enunciada
  bien: *quien imprime las SE **del modelo que carga** necesita `estimar`; quien
  sólo toma de él estructura, serie o residuos necesita `mirar`.*

**Lo demás**: 0149 (la superposición dibujaba en el nivel sobre residuos en ∇),
0150 (las configuraciones tiraban las intervenciones del base).

### Después de congelar: lo que entró por la tabla — 20 defectos

Congelada la versión, sólo entraba lo que cumpliera la tabla —no arranca,
publica un número incorrecto y calla, cierra una puerta de uso normal, pierde o
corrompe datos—. Entraron veinte, todos de corridas reales: el run 3 de SF_MEG y
los runs 4 a 9 de IPC_ES, uno en Windows y uno con DeepSeek.

**El carril autónomo, rehecho** — el cambio de fondo de la versión.

* **Autónomo es el LLM haciendo de analista** (0180, crítico). El estudio con
  varios LLM de la 0.1.x —31 series, 283 nodos decididos por el LLM— nunca se
  consolidó: sus reglas vivían en el enunciado de cada ejercicio y el protocolo
  mandaba el autónomo a `build_model`. Sin enunciado, el autónomo era un
  auto-ARIMA con las paradas del guiado. Ahora el protocolo tiene su carril —los
  mismos nodos que el guiado, uno por vez, cada uno firmado con
  `decidido_por="LLM"`— y `build_model` se presenta como lo que es, un atajo.
* **Ninguna estimación para en ⏸ en autónomo** (0181, 0179). `modo` en
  `confirm_and_estimate`, `estimate_and_diagnose`, `build_model`,
  `suggest_intervention_form` y `guided_intervention`; por defecto, guiado.
* **La rampa, instrumento de usuario avanzado** (0182): se rechaza en autónomo y
  en guiado avisa con la cifra de lo que le hace a la previsión a largo plazo.
* **Lo que el analista declara no se pierde en silencio**: el dominio (0178) y
  el objetivo (0183) son listas cerradas y lo desconocido se rechaza.

**Números que salían mal y callaban**

* La **Q** restaba los deterministas de sus grados de libertad (0166): decide
  `lags = 3f+3` con `df = lags − (p+q+P+Q)`.
* `load_data` leía un índice mensual como **anual** (0169).
* **Treadway** (0172), la alternativa **«intervenir»** y el **eje de la figura
  de diagnosis** (0185) no contaban las raíces estacionales del desfase: con una
  raíz interior la fecha salía dos meses pronto.
* El DCD de subdiferenciación comparaba modelos desiguales (0167), y un aviso
  publicaba un sesgo de las SE que nadie calcula (0168).

**El guion como registro**

* El linaje es un **contenido**, no una ruta (0175, y su regresión 0184).
* Una reinscripción ya no se cuelga de la última entrada (0176), y cada entrada
  guarda **sobre cuántos datos** se estimó (0177).

**Puertas que faltaban**

* `extend_sample` (0173) y `verify_optimum` (0174); `easter` al encadenar
  (0170); la fecha extramuestral ya no se compara como texto (0171).

**Validada** con runs reales sin enunciado: run7 (autónomo, Linux), run8
(Windows, guiado y autónomo) y run9 (autónomo), que además detectó un error en
los datos del usuario.

### Lo que queda dicho y NO hecho

* art sabe **construir** la forma racional pero no **proponerla**: compite con el
  peldaño 2 de la escalera y pide un peldaño nuevo con su criterio de subida.
* `incident_configurations` no busca la vuelta **hacia delante**; encadenar dos
  intervenciones y juntarlas con la ganancia neta ya funciona, pero a mano.
* La lista de objetivos la sigue componiendo el asistente (0186, para 0.3), y el
  autónomo no siempre documenta los nodos. Lo que queda para 0.2.2, en `TODO.md`.
* Abiertos: 0110, 0116, 0124, 0147, 0151, 0165, 0186.

Suite: **2058 pasan**, 124 saltadas, 4 xfail, 0 fallos.

## art-tseries 0.2.0 — 2026-09-07

El árbol pasó por `0.2.0.dev0` mientras el analista conducía los dos carriles a
mano. Probados, se quita el sufijo: **esto es la 0.2.0**.

Requiere **fue >= 0.1.14**, y no por gusto: dos defectos de `fue` que `art`
vigila desde sus propias pruebas —la previsión daba efecto nulo a `compimp`,
`easter` y `trend`, y un óptimo con media absurda pasaba por convergido— hacen
fallar la suite con una versión anterior. Correctamente, porque el defecto está
ahí.

### Lo que trae, además de lo de abajo

**El carril guiado pregunta.** Su salida son cuatro secciones —MODELO ESTIMADO,
DIAGNOSIS, CONCLUSIONES, DECISIÓN— y termina en «⏸ Tu decisión. No sigo hasta que
me digas.» Las conclusiones las escribe la herramienta y no el LLM, y las
alternativas salen de la diagnosis en el orden de Treadway, **cada una con la
llamada exacta que la ejecuta**. El carril autónomo no cambia: allí no hay a
quién preguntar y la salida es el registro.

**La iteración existe como entidad.** Un modelo estimado cierra una iteración y
los nodos que lo preceden son su etapa 1. Sobre el corpus, la pregunta «¿cuántas
iteraciones tuvo este análisis?» pasa de tener tres respuestas defendibles a
tener una: 656.

**El registro se sabe incompleto.** `guion_map` reconcilia el guion con su
carpeta y dice qué modelos se estimaron sin registrar, y qué entradas contradicen
a su propio `.inp`.

**Nunca se capa un AR sin factorizar y contrastar antes.** `ar_factorization`
avisa cuando los módulos casi iguales podrían tomarse por un operador en B^N —la
igualdad es la hipótesis, no el hallazgo— y `confirm_and_estimate` acepta ahora
`p` como lista de órdenes por factor y `ar_f_freqs`, de modo que el procedimiento
completo es transitable en vez de tener que imponer la restricción.

### Al actualizar desde 0.1.12

Sigue valiendo el aviso de abajo: los veredictos cambian. Y se añade que **los
errores típicos de un modelo reestimado desde su `.pre` ya no se publican sin
decir que no son fiables** — hasta 4,23× optimistas, sin cota conocida.

## art-tseries 0.2.0 (borrador) — 2026-09-05

**El nodo de intervención por episodios, que es lo que 0.1.12 declaró pendiente.**
Con él se cierra el ciclo que aquella versión abrió, y por eso ésta es el cambio
mayor que allí se anunció.

14 defectos cerrados (BUG-0079…0092, más BUG-0089 documentado como falencia),
cada uno con repro determinista, arreglo y test. La suite pasa de 1.192 a 1.303.

> ### ⚠ Al actualizar desde 0.1.12, los VEREDICTOS CAMBIAN
>
> No son correcciones silenciosas. Un análisis reejecutado puede llegar a otra
> forma de intervención y a otro modelo final.
>
> | qué cambia | antes | ahora | por qué |
> |---|---|---|---|
> | umbral del vecino (Treadway) | 3.0 | **2.0** | es el contraste al 5%: sin ARMA el residuo del vecino ES el estadístico de puntuación de un ω más. Con 3.0 la potencia era la mitad — 36% frente a 75%, sobre 200 réplicas (BUG-0087) |
> | lectura escalar de la escalera | por AIC | por la firma del residuo | `1a` y `1b` no están anidadas y cuestan lo mismo: el AIC no puede compararlas (BUG-0086) |
> | R² de `intervention_plot` | sobre la ventana | sobre el suceso | el ruido de la ventana ponía un techo al R² por perfecto que fuera el ajuste. Sobre FOOD_UEM 12/2004: 0.419 → 0.876 (BUG-0084 §2) |
> | configuraciones del incidente | marcha sólo hacia atrás | simétrica | un suceso con la cola bajo el umbral no generaba nunca la configuración larga (BUG-0083) |
> | AIC de las configuraciones | escala 1 | escala 100 | el clonador perdía el factor de reescala: 1994 puntos de AIC entre el modelo base y las configuraciones que salen de él (BUG-0085) |
> | λ en el carril guiado | sólo la regla índice | las cuatro categorías | la copia de la regla implementaba una de cuatro, así que `multiplicative` y `ratio` no llegaban ni declarándolas (BUG-0080) |
> | `get_out_report` | reestimaba | **lee el `.out`** | es el registro, no una reestimación. Con un `.pre` devolvía un informe 247% desviado del fichero de al lado (BUG-0091) |
> | `estimate_and_diagnose` | `.pre` + `.out` | + `.inp` + guion | la terna quedaba rota y el guion apuntaba al vacío (BUG-0088, BUG-0092) |
>
> Y **un guion escrito por 0.2.0 no se abre con 0.1.12**: lleva tres campos
> nuevos (`out_path`, `hist_path`, `refactor`). Al revés sí.

### El nodo de intervención, cerrado

`guided_intervention` es la puerta que faltaba, paralela a
`guided_identification`. El nodo tenía nueve instrumentos —el que más de toda la
suite— y era el único sin entrada secuenciada: ninguno remitía a otro, y tres
contestaban «¿qué forma?» con criterios distintos y sin árbitro.

* **Llamada 1** — ¿hay que intervenir? Calibra el correlograma omitiendo los
  anómalos y dice si la identificación cambia. Si no cambia, avisa de que
  intervenir ahí es sobre-intervenir, y dice por qué la escalada no se detiene
  sola: cada intervención encoge σ̂ y promueve al siguiente residuo.
* **Llamada 2** — ¿qué forma admite el dato? Episodio, configuraciones y escalera
  de Ockham en una respuesta, con el árbitro dicho: `incident_configurations`
  gobierna sobre `residual_episodes` para la forma.
* **Llamada 3** — construye, estima y verifica Treadway y la ganancia.

**La FLT ya se puede construir.** `suggest_intervention_form` acepta `n_omega`, y
con eso el contraste de ganancia nula —el que separa transitorio de permanente—
deja de ser inalcanzable desde el carril guiado (BUG-0079). Sobre FOOD_UEM la
vía MCP alcanza ahora ℓ=27.88 / AIC=−25.75, el mismo óptimo que antes había que
escribir a mano.

**El convenio de signo, cableado donde se usa.** fue guarda ω(B) = ω₀ − ω₁B − ⋯,
y esa resta se falla: está en tres docstrings y se falló igual dos veces en una
sesión. Ahora, donde entra o sale un ω, aparece al lado el **camino del nivel**
que producen. Un signo cambiado se ve antes de estimar.

### El contrato de ficheros, hecho cumplir

Las instrucciones ya decían la regla —*«los parámetros y sus errores típicos se
leen del `.out`, NUNCA de reejecutar un `.pre`»*— y el código la incumplía en
varios sitios. La covarianza no es una propiedad del óptimo: es un subproducto
del **camino** del optimizador, así que un fichero que sólo guarda el óptimo no
puede llevarla. Medido: las SE de un `.pre` van entre **0.46× y 3.47×**, en las
dos direcciones; las del `.out`, exactas.

* `_load_fitted` sella el origen y avisa **donde se imprime una SE**, no donde se
  carga el fichero: así el aviso responde su propia pregunta (BUG-0090).
* Tres operaciones con contratos distintos: `estimar(inp)` promete SE válidas,
  `mirar(inp|pre)` no las promete **y no avisa**, `outfile.lee_out` lee el
  registro sin tocar el motor.
* **`art/outfile.py`** — el lector que faltaba. art apuntaba al `.out` en sus
  propios avisos y no tenía con qué leerlo.

### El guion, navegable

`guion_evidencia(guion, version)` devuelve la evidencia de un nodo **sin
reestimar**: la ecuación con sus errores típicos leídos del `.out`, la diagnosis
registrada, y las figuras. Es la pareja de `guion_map`: el mapa dice a dónde
volver, la evidencia dice qué hay allí. Antes, ver el último modelo para decidir
el camino siguiente costaba una reestimación dirigida por el LLM.

El guion guarda además el `.out` y el histograma como artefactos de primera
clase, y el mapa avisa cuando un nodo no se puede releer: otra versión del
instrumento, otra escala de ℓ/AIC, o sus ficheros ausentes.

### Higiene

* Las figuras se discriminan por el CONTENIDO, no por el pid: dos series por los
  mismos nodos ya no se pisan el fichero (BUG-0081).
* La suite deja de sembrar `/tmp` de PNG en blanco indistinguibles del producto
  (BUG-0082).
* `_INSTRUCTIONS` cubre las 46 herramientas. Medido antes: **23 no aparecían**,
  entre ellas las dos que esta versión añade. Hay una prueba que lo mantiene.

### Documentos

`docs/ESTUDIO-contrato-de-ficheros-y-semillas.md`,
`docs/REVISION-antes-de-0.2.0.md`,
`docs/DISENO-arquitectura-del-nodo-de-intervencion.md`, y §2ter de
`docs/DISENO-nodo-intervencion.md` con la derivación del umbral de Treadway.

---

## art-tseries 0.1.12 — 2026-09-02

**50 defectos cerrados (BUG-0021…0070), cada uno con repro determinista, arreglo
y test.** La suite pasa de 787 a 929 tests.

> ### ⚠ Al actualizar desde 0.1.11, los VEREDICTOS CAMBIAN
>
> Esto no es una versión de correcciones silenciosas. **BUG-0065 rehace la nula
> del contraste de Shin-Fuller**, que es el que cierra el orden de integración, y
> un modelo que antes recibía «Estacionario ✓» puede recibir ahora «raíz unitaria
> → d+1». Medido sobre un caso real: Φ̂₁ᵤ pasa de 25.746 a 0.298 y el veredicto se
> invierte.
>
> Cambian además la **fecha** de una intervención auto-detectada en cualquier
> modelo diferenciado (BUG-0067, caía un período antes) y el **signo** con que se
> dibuja ω(B) (BUG-0066, dos coeficientes que se suman parecían cancelarse).
>
> Quien tenga análisis cerrados con 0.1.11 y los reejecute debe esperar
> conclusiones distintas sobre `d`, y son las nuevas las que valen. El tamaño de
> la versión —187 ficheros, +24.481 líneas, 4.366 de ellas en `src/`— dice lo
> mismo: por alcance esto habría merecido un 0.2.0.

> ### Esta versión es un escalón, no un destino
>
> **0.1.12 queda EN PRUEBAS.** El ciclo que abre no está cerrado: falta el nodo
> de intervención por episodios, que es la palanca de mayor valor medido del
> proyecto —entre 7 y 15 puntos de AIC, y sólo una de ocho corridas de la réplica
> encontró la segunda intervención del episodio 2008-09 (ver
> `docs/TODO-interventions.md`, prioridad máxima).
>
> **Cuando ese nodo esté, el ciclo se completa y la versión sube a 0.2.0**, con
> el cambio mayor que el conjunto merece. Hasta entonces 0.1.12 se usa y se
> observa: es la que hay, no la que cierra.

Salieron de replicar un TFM de econometría por tres caminos independientes: el
modo guiado, y dos LLM distintos trabajando en chats sin contexto previo sobre
las mismas tres series. **Seis los encontraron esos analistas**, y uno de ellos
era un agujero en un arreglo anterior.

### Lo que cambia de comportamiento

* **`objetivo` como entrada del carril autónomo** (`univariante` |
  `multivariante` | `estructural`). Decide la ruta estacional cuando los
  contrastes no la deciden solos: en multivariante veta la ruta D=1, porque las
  series de un sistema necesitan el mismo tratamiento o sus órdenes de
  integración no son comparables. Lo aceptan `build_model`, `batch_build` y
  `guided_identification` (BUG-0046).
* **El ruido blanco entra en la lista de candidatos por su propio contraste**, la
  Q de Ljung-Box, en vez de sin filtro (BUG-0048). Era una regresión introducida
  al arreglar BUG-0044.
* **`P` y `Q` funcionan con `D=0`.** La documentación decía «D=1 only» y era
  falso; creerla llevaba a la ruta que el objetivo multivariante prohíbe
  (BUG-0050).
* **`loglik`/`AIC`/`BIC` ya no se comparan entre modelos con diferenciación
  distinta.** `ifadf` se caía del spec, así que la transformación era invisible
  en la ecuación, en el diff y en la detección de anidamiento — y el LR llegaba a
  salir negativo (BUG-0051).
* **La cascada de abandono conserva las razones ya escritas** y no barre ramas
  que dejaron de descender del callejón (BUG-0058).
* **Valores críticos DCD para el MA estacional** (Davis-Chen-Dunsmuir), que antes
  se contrastaba con la ley equivocada.

### Lo que cambia de lo que se lee

Nueve de los 44 son la misma familia: **el contenido correcto existía y la forma
de presentarlo lo contradecía**. Ninguno tenía un estadístico mal calculado.

* Un titular que el propio bloque retiraba tres párrafos después (BUG-0055).
* La capa de evidencia hablando con voz de política — «Usa d=2» — saltándose el
  tope que BUG-0016 y BUG-0023 pusieron aguas abajo (BUG-0056).
* El Box-Cox imprimiendo el módulo y perdiendo el signo, con lo que
  sobretransformación e infratransformación quedaban indistinguibles (BUG-0059).
* **Errores típicos que son la semilla del BFGS, impresos con el mismo formato
  que los válidos**: `t = −4.64` donde el honesto es `−2.43`. Ahora se marcan
  dentro del bloque y, cuando es calculable, se da el correcto (BUG-0060).
* **La misma covarianza inválida leída como correlaciones no infla un número:
  PIERDE pares.** Tres se convertían en dos, y el que desaparecía era el menos
  visible (BUG-0061).
* **Operadores fuera de la región admisible** —un MA estacional con Θ₄ = −2.0989,
  no invertible— presentados como cualquier otro resultado. Se distingue «dentro
  del círculo» de «en la frontera», que se arreglan de forma distinta (BUG-0062).
* `guion_map` volcaba los textos enteros y se truncaba a fichero justo en la
  serie con más ramas: 52.921 bytes → 9.868, con el recorte anunciado y
  `detalle=True` para lo entero (BUG-0064).

### Convenio de ficheros

La regla 1 —«los parámetros se leen del `.out`, nunca de reejecutar un `.pre`»—
se amplía de «errores típicos» a **toda la covarianza**, con el caso medido. Y se
añade la regla de recorrido: **con varias series, una detrás de otra, nunca en
paralelo**, con el mecanismo y lo que cuesta.

### El orden de integración, revisado a fondo (BUG-0065…0070)

Una conjetura del analista sobre un modelo del RUN 4 —«factoriza el AR(2) y
contrasta el AR(1)»— resultó ser **la construcción del propio paper** (Shin &
Fuller 1998, ec. 2.2-2.3) y destapó que la nula implementada no era la suya.

* **BUG-0065.** La nula imponía ρₘ en el primer coeficiente de **cada** factor y
  anulaba el resto. Tres consecuencias: el contraste **no era invariante a la
  parametrización** —el mismo modelo daba Φ̂₁ᵤ = 25.746 o 7.632 según cómo se
  escribiera el AR—, medía «¿el AR completo ajusta mejor que un AR(1) en ρₘ?» en
  vez de «¿la raíz dominante es 1?», y **no tenía dirección**: un paseo aleatorio
  puro salía «estacionario». Ahora se aísla **una** raíz real con el resto libre
  (df=1) y `Φ̂₁ᵤ = 0` cuando ρ̂ > ρₘ, que es la ecuación (3.5) literal.
  Con raíces **complejas** la reparametrización no existe y el contraste se
  declara no aplicable: forzarla deflactaba por una raíz compleja y `float()`
  descartaba la parte imaginaria **en silencio**.
* **BUG-0068.** Y como eso deja al par sin su lado AR, se recupera sobreajustando
  a AR(p+1) y contrastando el AR(1) que aparece al factorizar — **rama de
  diagnóstico, nunca un modelo candidato**. Medido: tamaño 0/77, potencia 88-91 %,
  y el ΔAIC del propio sobreajuste dice si la raíz añadida es espuria.
* **BUG-0069, 0070.** Al arreglarlo se apagaron dos avisos de otros contrastes,
  porque vivían dentro de un `if` que no era el suyo: el de «testigo fuera del eje
  f=0» estaba atado a la discrepancia del par, y la cota inferior de `d` al bloque
  del par. Además, «Shin-Fuller no aplica» daba una razón **falsa** —«no tiene AR
  regular libre»— sobre modelos con AR(2).
* **BUG-0024.** La banda de cuasi-cancelación se afirmaba por la **discrepancia**,
  sin mirar nunca la **distancia** del testigo a la frontera, y el rótulo nombra
  una banda concreta (r≈0.90–0.95). Ahora se exige ≤ 0.10.

### El nodo de intervención (BUG-0066, 0067)

* **BUG-0067.** El auto-select mapeaba el índice del **residuo** como si fuera el
  de la **serie**: sobre un modelo diferenciado colocaba la intervención en el
  período equivocado —Q3/2008 en vez de Q4/2008 en la réplica de Bolivia—
  mientras el escaneo de anómalos mostraba, bien, la fecha correcta. Eran **tres**
  usos del mismo desajuste, y uno afectaba también a la rama de fecha manual.
* **BUG-0066.** El polinomio ω(B) se imprimía con el signo **crudo**, pero el
  motor lo resta (`nu[j] = Σδ·nu[j−i] − ω[j]`, `calcnu()` en `fue_api.c`). Sobre
  `ITCER_m10`, ω = [−8.9851, +8.9352] se dibujaba como si los términos se
  cancelaran cuando la respuesta real es [−8.9851, −8.9352] — **se suman**, y la
  ganancia pasa de un aparente −0.05 a **−17.92**. Un signo invertido no da una
  lectura peor: da la contraria.

### Tests

Los que fijan un comportamiento sobre un caso real leen la ruta de los datos de
`ART_TEST_DATA` en vez de tenerla escrita. Sin esa variable hacen `skip`: antes
eran dieciséis ficheros que sólo podían ejecutarse en una máquina y aun así
viajaban en el sdist.

Y una lección que costó una tarde: **un test no debe atar su premisa al veredicto
de otro módulo.** Uno exigía `shin_fuller(m).stationary is True` sobre una serie
I(1) por construcción, o sea que fijaba como premisa el error que BUG-0065 vino a
corregir, y defendió ese error hasta que se reescribió.

## art-tseries 0.1.11 — 2026-08-13

**Compatibilidad con fue 0.1.10, y no es cosmética.** En esa versión
`FitResult.converged` deja de significar «el motor no reventó» (`ifault == 0`) y
pasa a exigir que el optimizador haya parado por el criterio del gradiente.

`formal_tests._fit_py` abortaba con `RuntimeError` cuando `converged` era falso.
Con la semántica nueva eso alcanzaba a ajustes perfectamente utilizables: **18
errores en el banco RV_M15**, en modelos restringidos que paran por criterio de
paso precisamente porque la restricción los deja en una cresta.

Ahora lo que aborta es `ifault != 0`, que es el fallo del motor; un ajuste que
existe pero no es máximo emite `RuntimeWarning` y sigue, porque **eso no es un
fallo de estimación: es información**, y quien la necesita es el contraste, que
compara dos verosimilitudes y debe poder decir que una de las dos es dudosa.
La dependencia sube a `fue>=0.1.10`.


**BUG-0011 — el par confirmatorio de f=0 se reportaba partido**, así que sobre
IPC_ES el informe emitía «considerar d+1» como si fuera una conclusión.

Shin-Fuller y el DCD de sobrediferenciación tienen nulas **opuestas** y acotan la
banda de cuasi-cancelación: su desacuerdo no es una contradicción que resolver
eligiendo uno, **es el diagnóstico** (SF_MEG, `tab:compare`). Sobre este modelo el
lado AR da Φ̂₁ᵤ=37.5 («d basta») y el lado MA LR=4.220 («d+1») con el testigo en
θ̂=0.9709 — a tres centésimas de la frontera, literalmente la columna r≈0.95 de la
tabla del paper. Los dos tienen razón, y en esa banda las dos representaciones son
equivalentes en previsión.

Ahora el informe lleva un bloque «Par confirmatorio en f=0», etiqueta la
discrepancia como lo que es, y **la recomendación dice que NO se cambie `d` con
esta evidencia** — que se decida por parsimonia o comparando previsiones fuera de
muestra. Se imprimen además los dos avisos que el paper documenta y que sólo
muerden aquí: que el crítico usado es el de la ley desnuda s=1 mientras el modelo
lleva deterministas **resonantes** con la raíz unitaria de f=0 (el paper mide
pile-up 0.927 frente a 0.6575), y que con θ̂<1 la ℓ(θ=1) se evalúa justo donde el
perfil de fue da un salto errático.

Quedan abiertas las dos partes de calibración —verosimilitud exacta de frontera y
crítico corregido por resonancia—, que tocan los valores críticos del paper.

**BUG-0012 — los factores `ifadf` se imprimían fuera del paréntesis de μ**, así
que la ecuación impresa no era de media cero y por tanto no era el modelo que se
había ajustado. Sólo renderizado: la estimación siempre fue correcta.

```
antes  (1 − 0.4074·B) (1 + B + B²)_f=4 (∇Nₜ − 0.4642) = …
ahora  (1 − 0.4074·B) ((1 + B + B²)_f=4 ∇Nₜ − 0.4642) = …
```

`ifadf` es diferenciación, igual que ∇, así que va dentro: μ es la media de lo
que queda **después de toda** la diferenciación. Leída la forma antigua, la media
de la expresión era `A_f(1)·(m − μ)` = 3·(0.1545 − 0.4642) = −0.93.

Con la colocación correcta la deriva se lee directamente de la ecuación y sale
invariante en las cuatro frecuencias —0.1544, 0.1552, 0.1547 y 0.1545 con
ganancias 1, 2, 3 y 2—, que es la definición funcionando. La forma antigua hacía
que eso pareciera una inconsistencia entre el factor AR regular y el estacional,
y llegó a costar un informe de bug falso.

Doce tests, seis de los cuales fallan contra el código previo, en tres capas: que
el factor esté dentro, que **ningún** operador de diferenciación quede fuera —el
contraste que atrapa la clase entera— y el invariante numérico μ̂ ≈ A_f(1)·m.

**BUG-0009 — el testigo de f=0 se apropiaba de la ranura del de Nyquist.**
`dcd_overdiff_regular` construía su candidato con «reemplaza cualquier MA regular
existente», y esa ranura no siempre está libre: cuando la frecuencia de Nyquist
se ha reformulado a estocástica, el testigo que vive ahí es el suyo. Misma forma
—un MA regular de primer orden— y fronteras opuestas: en el convenio `(1 − θB)`,
θ=+1 cancela `(1−B)` y θ=−1 cancela `(1+B)`. Sólo así cancela cada uno su
diferencia, y por eso compartir ranura no podía funcionar.

Ahora cada frecuencia lleva su testigo y no se comparten: con Nyquist estocástica
el MA existente **no es competencia** —es lo que cancela `(1+B)`— así que se
conserva y el de f=0 va a ranura propia. Donde no hay colisión, el
comportamiento es idéntico al anterior.

- **La dirección del defecto no era la que la ficha predecía.** Se esperaba que
  el testigo borrado empujara a un `d+1` espurio; en el caso medido hizo lo
  contrario — la `(1+B)` huérfana tiraba del testigo de f=0 hacia −1 y el LR caía
  POR DEBAJO del crítico. Lo que importa es que **el veredicto se movía**:
  reformular f=6 no cambia `d`, así que el contraste del orden regular debe dar
  lo mismo. Antes 4.220 → 1.859; ahora 4.220 → 4.257. El test de regresión afirma
  esa invariancia, no el veredicto.
- **Y el error de categoría, dicho:** f=s/2 no lo gobierna `d`. Su orden de
  integración es `ifadf[s/2]`; `d` es el orden en la frecuencia cero.
- **Calibración comprobada primero**, antes de tocar nada: sobre un paseo
  aleatorio con deriva `∇w_t − μ = a_t`, sin armónicos ni ARMA, 25 muestras — 4 %
  de falsos positivos contra un 5 % nominal, y θ̂ exactamente en la frontera en 12
  de 25. La maquinaria del contraste es sana; lo que falla es lo que el candidato
  arrastra.

**BUG-0015 y BUG-0016 — dos decisiones más que la capa guiada tomaba y el
autónomo no tenía por dónde pedir.** La misma forma que BUG-0013, por tercera y
cuarta vez, y **se arreglan juntas porque interactúan**: con λ=1 el IPC_ES no
sobrediferenciaba, así que arreglar la regla índice sola habría hecho que la otra
disparara en más series y pareciera una regresión del arreglo.

- **`decide_domain` es la séptima decisión del protocolo `Policy`**, y cierra el
  hueco general que BUG-0015 identificó: *la política tomaba evidencia pero nunca
  dominio*. La regla índice —λ=0 sobre un índice de precios, cuya base es una
  convención— vivía sólo en `guided_identification`, así que el autónomo partía
  una familia de ocho IPC en 4 logs y 4 niveles por el signo de un gap que nunca
  pasó de 0.304 en valor absoluto. `_INDEX_PREFIXES` aparece ahora **cero veces**
  en `mcp_server.py`: una copia de la regla, no dos.
- **Declarado gana a inferido.** El detector infiere del nombre, que es evidencia
  débil, así que la respuesta se REGISTRA (`PipelineResult.domain`) en vez de
  aplicarse en silencio y `build_model(domain=…)` la declara. El propio caso lo
  justifica: `EMU` es un índice de precios y su nombre no lo dice.
- **`decide_d` recibe la decisión estacional** y topa d en 1 cuando hay
  estacionalidad detectada y sin tratar. El ADF no lleva términos estacionales,
  así que el patrón infla su error típico y sesga hacia no rechazar: las dos
  series que sobrediferenciaban eran exactamente las dos primeras del ranking de
  estacionalidad, con corte limpio en F-HAC ≈ 50. El tope va en la POLÍTICA:
  `recommended_d` sigue diciendo 2 y en la tabla se ve que se topó.
- **Y de d=0 sólo se pasa a d=1, nunca a d=2** (`max_step=1` por defecto), haya
  estacionalidad o no. No es prudencia: la pregunta que se hace desde el nivel no
  es «¿cuántas diferencias?» sino «¿hace falta AL MENOS una?». La estacionalidad
  se lee normalmente sobre una serie ya diferenciada una vez, así que desde d=0
  la pregunta por la SEGUNDA nunca se ha puesto; saltar 0 → 2 responde a algo que
  nadie preguntó. Y lo obvio primero: si d=1 es lo obvio, d=2 no se alcanza de un
  salto. Lo que cierra la objeción de que esto subdiferenciaría una I(2) genuina
  es que **no se pierde nada por empezar bajo**: ADF, KPSS y el gráfico son
  herramientas de especificación INICIAL, y el contraste de verdad sobre el orden
  de integración se hace al FINAL, sobre un modelo adecuado y bien especificado
  —`dcd_overdiff_regular`, Shin-Fuller—, que es donde este flujo ya los pone.
  Desde `current_d=1` la segunda diferencia sí se alcanza, porque para entonces
  la pregunta ya se hizo.

Las ocho series salen ahora en logs y con d=1, y IPC_JP sigue sin media — el
control de BUG-0013 intacto. 23 tests, 20 de los cuales fallan contra el código
previo.

**BUG-0018 — las series anuales (freq=1) no llegaban al final del flujo.** Y el
diagnóstico cambió al medirlo: de los tres defectos que el TODO llevaba anotados
desde el 8-jul, **los tres estaban ya arreglados** —el `alter` espurio por el
guardia `freq >= 2` de BUG-0005, la cabecera de `_write_inp`, y el `x_pad` de
pyfug— y lo que bloqueaba de verdad era un cuarto sin anotar.

- **`detect_seasonality` dividía por cero.** `num_harmonics = s - 1`, que en anual
  es CERO, y el F-test HAC divide por él. No era un resultado degenerado: era una
  excepción lanzada antes de correr ningún contraste, y se llevaba el pipeline
  autónomo entero (`run_full` → `describe_seasonality`) sin haber estimado nada.
  Una serie anual no tiene frecuencias estacionales, así que el contraste **no
  aplica** en vez de fallar: se devuelve pronto un resultado bien formado, que
  `decide_seasonal_structure` lee como decisión "A" con `n_harmonics=0` — lo que
  un modelo anual necesita.
- **`_write_bare_inp` seguía escribiendo el año repetido** en el campo del periodo
  inicial mientras `_write_inp` ya lo hacía bien. El arreglo no viajó de un
  escritor al otro, que es el argumento para unificarlos. La cabecera mal escrita
  no rompía el round-trip —el parser la tolera en anual—, así que era latente.

Con esto una serie anual completa el flujo: identificación, estimación, diagnosis
con figura y contrastes formales. 9 tests nuevos, 6 de los cuales fallan contra el
código previo; los otros 3 son guardias de los defectos ya arreglados.

**BUG-0010 — podar un armónico anulaba el barrido MEG entero, en silencio.** Se
quitaba un par cos/sin no significativo y el MEG no perdía esa frecuencia:
perdía **todas**. `meg()` validaba las frecuencias por adelantado, así que una
irreformulable abortaba el barrido; `describe_formal_tests` la llamaba dentro de
`_try(..., [])`, que hace indistinguible «lanzó» de «no se pidió»; y
`_meg_suitable()` seguía siendo cierto, así que tampoco saltaba el aviso de «MEG
no aplica». La sección desaparecía del informe sin una palabra y la recomendación
pasaba a «El modelo es adecuado» sobre un modelo con f=3 estocástica dentro.

- **El barrido reporta lo que no puede contrastar.** La validación pasa al bucle
  y devuelve `status='skipped'` con la razón. Un skip es un resultado, no una
  ausencia. Barrido y petición explícita se separan: `meg(model)` salta y
  reporta, `meg(model, frequencies=[f])` lanza con el mensaje accionable — que es
  lo que `meg_frequency` necesita y lo que los dos tests de guarda ya afirmaban.
- **El informe no puede callarse.** Las saltadas se imprimen con su razón y
  **entran en la recomendación**, así que ya no puede cerrarse con «adecuado» una
  frecuencia sin mirar. Un fallo inesperado del MEG se anuncia en vez de
  devolver lista vacía.
- **Y la guía, que es lo que llevaba a podar primero.** La nota de
  sobreparametrización avisa cuando el par incluye armónicos estacionales; los
  docstrings de `seasonal_param_analysis` y `test_seasonal_simplification`
  declaran la precondición; y la ETAPA 4 de las instrucciones abre con el orden.
  El argumento, que no es de fontanería: **una t baja en un armónico es evidencia
  A FAVOR de que esa frecuencia sea estocástica**, no de que no exista, así que
  podar por significación borra justo las frecuencias que el MEG necesita mirar.
  En IPC_ES los dos criterios salen casi ortogonales en las dos direcciones a la
  vez: f=5 (|t|=0.29 y 1.27, la primera que cualquier filtro borra) llevaba la
  segunda evidencia más fuerte de estocasticidad, y f=3 (|t|=5.4 y 2.1) es la que
  ES estocástica. La regla general de contrastar sobre un modelo parsimonioso no
  alcanza a los parámetros que SON la hipótesis.



**La media deja de perderse entre el modelo determinista y el ARMA.** Dos
defectos con un solo síntoma: se estimaba un modelo con armónicos y media, y al
añadirle la estructura ARMA volvía sin media.

- **BUG-0014 — el contrato `.pre` se respeta.** `_build_arma_on_model` heredaba
  las intervenciones y el `ifadf` del modelo base pero no la media: con
  `estimate_mu=False` la tiraba (0.154472 → 0) y con `True` la volvía a derivar
  de la serie (0.160085) en vez de llevarla. Once deterministas se heredaban
  idénticos y la media no, en el mismo constructor. Ahora `estimate_mu` tiene
  tres estados y `None` —el de por defecto— hereda `estimate_mu` y `mu0` del
  base. Y **`base_pre_path` pasa de 0 menciones a 4 en las instrucciones**: la
  máquina existía, nada mandaba a usarla, y la Llamada 4 pasaba el `.pre` como
  `inp_path`, que es el modo "desde cero".

- **BUG-0013 — la política decide la media.** No es que `run_full` se olvidara
  de ponerla: **no tenía por dónde pedirla**. El protocolo `Policy` declaraba
  seis decisiones y ninguna era la media, así que toda serie modelada de forma
  autónoma salía con μ clavado en cero. Se añade `decide_mu`, séptima decisión,
  con la regla que el propio informe proponía: la deriva de la serie
  diferenciada contra su error típico, `|t| > 2` (`THRESHOLDS["mu_drift"]`).
  Reproduce las ocho series del informe, **Japón incluido** —la única en que
  `estimate_mu=False` es la respuesta correcta, t=1.08—, que es lo que lo hace
  un contraste y no una regla que siempre dice que sí. `build_model` acepta
  `estimate_mu` con el mismo convenio de `-1` que `lam`/`d`/`p`/`q`.

- **La pregunta de la media se hacía sobre los residuos equivocados.** La
  Llamada 4 medía la media de los residuos de un modelo que YA tenía μ ajustado,
  leía t ≈ 0 y recomendaba `estimate_mu=False` sobre una serie con t=5.40. Ahora
  contrasta siempre la deriva de la diferenciada.

En IPC_FR los residuos pasan de media 0.11 con t ≈ 8.5 —y `APROBADA`— a t=0.00.
La capa 3 (el contraste de media residual en `diagnose`, ya existente) hizo su
trabajo: falló al cambiar la política, porque IPC_ES ya no llega sin deriva. El
test ahora induce el defecto a propósito.

## art-tseries 0.1.10 / atsw 1.2.5 — 2026-08-10

Corrige el silenciado de 0.1.9, que no silenciaba. El aviso de
`pydantic_settings` no salta al IMPORTAR FastMCP sino al CONSTRUIRLO, y el
filtro estaba puesto alrededor del import, dentro de un `catch_warnings` que se
deshacía justo antes de que hiciera falta. Ahora va a nivel de módulo, acotado
por mensaje y por módulo de origen. Comprobado con `-W always`: cero avisos.

## art-tseries 0.1.9 / atsw 1.2.4 — 2026-08-10

Limpieza para una versión estable. Sin cambios en los motores.

- **`__version__` se lee de los metadatos instalados** en vez de ser una
  constante escrita a mano. `art.__version__` decía `0.1.2` con la 0.1.8
  instalada, y `atsw` iba a derivar igual: dos sitios que cambiar es uno de más,
  y el que deriva es siempre el que nadie construye. `drtran` ya lo hacía así.
- **Silenciado el aviso de `pydantic_settings` al arrancar el servidor MCP.**
  `IncompleteFieldDefinitionWarning` sobre el campo `lifespan` sale de la
  interacción entre versiones de dependencias, no de este código, y no toca el
  protocolo --stdout sale limpio--; pero un servidor de stdio que escribe en
  stderr al arrancar puede leerse como un fallo. Silenciado ACOTADO a ese aviso
  y sólo alrededor del import que lo dispara.

## art-tseries 0.1.8 — 2026-08-10

Documentación. Sin cambios en el motor ni en el servidor.

- **`docs/TOOLS.md` se GENERA de los docstrings** (`tools/gen_tools_md.py`), y
  cubre las **35** herramientas: la versión escrita a mano cubría 32. En un
  servidor MCP el docstring es lo que lee el MODELO, así que la referencia y la
  instrucción son ahora el mismo texto por construcción y no pueden divergir.
  El generador lee las herramientas REGISTRADAS, no el código, así que una que
  exista y no esté registrada aparece como ausente también aquí.
- **`docs/ARCHITECTURE.md` traducido al inglés.** Era el único documento que se
  publicaba en español. Corregido de paso su recuento de herramientas.
- `docs/SUITE_DOCUMENTATION_PLAN.md`: el inventario de la documentación de los
  tres servidores y qué hacer con ella.

## art-tseries 0.1.7 — 2026-08-10

Corrige el EMPAQUETADO de 0.1.6, no el código: el motor y el servidor son los
mismos. La 0.1.6 llevaba `recursive-include docs *.md` en su `MANIFEST.in` y eso
metió en el sdist siete documentos INTERNOS --un borrador de email de difusión,
el anuncio, el procedimiento de publicación, las notas de estado y los 18
informes de `bugs/`-- que no son documentación de usuario. **No se expuso
ninguna credencial**: esos ficheros mencionan que existen tokens, nunca sus
valores.

- `docs/email_final.md` eliminado del repositorio.
- El `MANIFEST.in` LISTA los documentos uno a uno y además EXCLUYE
  explícitamente los internos. Las dos cosas hacen falta: `include` sólo añade,
  nunca quita, y el `SOURCES.txt` del `egg-info` anterior arrastra lo que se
  incluyó alguna vez, así que una lista blanca por sí sola no basta --comprobado
  construyendo, no supuesto--.
- El README gana una sección **Documentation** con enlaces ABSOLUTOS. PyPI
  renderiza sólo el README y resuelve los relativos contra la Homepage, así que
  fuera del repositorio se rompen.

Viajan ahora: README, CHANGELOG, TODO, QUICKSTART, TOOLS, ARCHITECTURE y
RESCALING_ARCHITECTURE.

La 0.1.6 sigue descargable con los internos dentro: PyPI no permite reemplazar
una versión ya subida.

## art-tseries 0.1.6 — 2026-08-10

Publica lo que quedó fuera de 0.1.5: el cambio de código llegó DESPUÉS del
empaquetado, así que la 0.1.5 de PyPI no lo lleva. Y arregla los metadatos, que
no declaraban ni una sola URL.

- **BUG-0013, capa 3: la media residual se CONTRASTA, no sólo se resta.**
  `diagnosis` expone `mean` y `mean_t = r̄/(s/√n)`, y el bucle autónomo para con
  `residuals_ok` en vez de con `clean`. La distinción no es cosmética: fundir
  las dos hacía que el guiado añadiera DOS intervenciones persiguiendo una media
  que faltaba, y separarlas deja el veredicto (`clean`) intacto para el analista
  mientras el bucle usa el criterio que le corresponde.
- **Metadatos.** `[project.urls]` con Homepage, Documentation, Issues y
  Changelog —no había ninguna, así que la página de PyPI no llevaba a ningún
  sitio— y un `MANIFEST.in` que mete `docs/`, `CHANGELOG.md` y `bugs/` en el
  sdist, de modo que la documentación se lee sin red.

Batería: 474 pasan, 21 saltados.

## art-tseries 0.1.5 — 2026-08-08

Todo lo de esta versión es lo que Claude LEE. En un servidor MCP las
instrucciones son el producto, y aquí había criterio escrito que no llegaba.

- **El empate AR(1)/MA(1) llega por fin a las instrucciones.** La regla estaba
  razonada y con citas en `policy.py:decide_orders` —incluido el caso IPC_ES,
  ΔAIC=1.12 favoreciendo nominalmente al MA(1) y AR(1) elegido— pero
  `_INSTRUCTIONS` no la mencionaba ni una vez, así que se aplicaba cuando Claude
  abría ese fichero por casualidad. Ahora está en LLAMADA 4 con el argumento
  entero, el alcance estricto (sólo precios/índices, sólo ante empate genuino) y
  la obligación de presentar SIEMPRE las dos opciones: un criterio teórico que
  no se enuncia deja de ser criterio y pasa a ser sesgo.
  El argumento contra el MA(1) va con números: su competidor lleva θ<0, y un
  IMA(1,1) con θ<0 es un EWMA con suavizado (1−θ)>1, fuera de rango, cuyos pesos
  de previsión sobre los NIVELES alternan de signo (θ=−0.7 → 1.700, −1.190,
  +0.833, −0.583…).
- **El aviso de estacionalidad va donde se DETECTA** (LLAMADA 3), no al abrir el
  análisis: preguntar antes pide una decisión sobre algo que aún no se sabe si
  existe. Y dice qué cuesta la elección aguas abajo — determinista para análisis
  multivariante, a veces estocástica para previsión.
- **HSM, y "(experimental)" dicho con precisión.** Las líneas de estacionalidad
  son dos (determinista y estocástica); HSM —Hybrid Seasonal Models, MEG en la
  literatura española— es la forma canónica de Abraham y Box (1978) que las
  anida. La etiqueta es una salvaguardia, no una advertencia sobre el método:
  los modelos son de 1978, la idea está en HEGY, y DCD y Shin-Fuller están
  publicados. Lo nuevo son los valores críticos por Monte Carlo, que difieren
  por un margen marginal de los publicados, y la implementación.
- **BUG-0011: causa establecida.** No es el ARMA, son los armónicos
  deterministas: quitarlos invierte el veredicto (LR 4.220 → 0.193). La
  precondición del docstring nombra al competidor equivocado. Sigue ABIERTO —
  el porqué no está entendido y no se toca hasta que lo esté.
- **BUG-0009 y BUG-0010 verificados y reproducidos**, ambos abiertos.
- TODO: la pregunta del OBJETIVO (multivariante o previsión), analizada y sin
  implementar — el objetivo no manda sobre los datos, y ésa es la parte difícil.

## atsw 2.0.0 — 2026-10-15

**sima es un asistente nuevo, en su propio paquete.** `sima-tseries` sustituye
al servidor que viajaba dentro de drvarma (`drvarma[mcp]`), y drvarma 0.2.0 ya
no lleva servidor: es el motor y entrega números. Los tres asistentes quedan
como art: cada uno su paquete y su comando (`art-mcp`, `mtram`, `sima`), y el
motor aparte.

El sima nuevo sube la escalera desde los `.pre` de art (o desde la tabla cruda,
por la ruta U o la V) y tiene las tres formas de identificación de un VARMA:
- **Jenkins y Alavi**: los univariantes en la diagonal, la dinámica cruzada
  encima, la puerta diagonal que certifica la base;
- **Tiao y Box**: el vector primero, la M(l) por pasos, los univariantes sólo
  como vara de medir;
- **la forma echelon** de Lütkepohl y Poskitt: los índices de Kronecker, la
  búsqueda y la estimación con índices, también sobre los modelos de art.

Cada una con su ejemplo sobre los datos de sus autores (`examples()`), que se
recorre nodo a nodo en el carril guiado.

**Por qué mayor y no menor.** Las herramientas de `sima` son otras
(`characterize_series`, `identify_varma_order`, `confirm_and_estimate`… ya no
existen) y el punto de partida también: los modelos univariantes, no las series
en bruto con un consenso de λ y d. Una conversación o un guion escritos para el
sima viejo no funcionan con el nuevo. El comando sigue siendo `sima`, así que
`atsw-mcp` no cambia el registro.

**Las cotas, todas suben:**

| paquete | antes | ahora | por qué |
|---|---|---|---|
| `fue` | >=0.1.16 | **>=0.1.17** | los errores estándar por el hessiano en diferencias finitas (fue BUG-0015), el reinicio del optimizador que paraba sin anular el gradiente (BUG-0005) y el Jarque-Bera con n/6 (BUG-0026); art 0.2.3 lee el método de los errores estándar |
| `pyfug` | >=2.0.1 | **>=2.0.2** | `percent=` y `density=` (BUG-0008), que art 0.2.3 usa |
| `art-tseries` | >=0.2.2 | **>=0.2.3** | los contrastes de diferenciación contestaban mal en casos reales (LR = −∞ publicado, ∇³ propuesto desde d = 2: BUG-0224, 0232, 0235, 0236, 0242, 0243), y el encadenamiento ignoraba argumentos en silencio (BUG-0245, 0250, 0252) |
| `drtran[mcp]` | >=0.2.5 | **>=0.2.6** | la Ljung-Box por serie descuenta lo que descuenta el C (BUG-57), `mtram --help` contesta y sale, la búsqueda lineal de drvarma 0.2.0 (BUG-0016) |
| `drvarma` | `[mcp]`>=0.1.7 | **>=0.2.0**, sin extra | el motor sin servidor; la escalera, la forma echelon |
| `sima-tseries` | — | **`[raw]`>=0.1.0** | el asistente; `[raw]` trae art para la entrada desde la tabla cruda |

**Quien actualiza desde 1.6.x** con `pip install -U atsw` recibe drvarma 0.2.0
sin servidor y sima-tseries con el comando `sima`. El registro de Claude Code
(`sima` → `sima`) sigue valiendo. Si alguien registró el servidor viejo por
módulo (`python -m drvarma.mcp_server`), deja de arrancar: `atsw-mcp` lo
registra de nuevo.

**La validación** (`publish-atsw.yml`) importa ahora `sima.mcp_server` en vez
de `drvarma.mcp_server`, en Python 3.10–3.13.

**Orden de publicación** —cada uno necesita publicados los de antes—:
fue 0.1.17 → pyfug 2.0.2 → drvarma 0.2.0 → art-tseries 0.2.3, drtran 0.2.6,
sima-tseries 0.1.0 → atsw 2.0.0.

## atsw 1.6.1 — 2026-09-26

Sube `drvarma` a `>=0.1.7`.

En la 0.1.6 **el optimizador se colgaba para siempre con un objetivo NaN o
infinito** (drvarma BUG-0006): la búsqueda lineal no aceptaba ni abandonaba el
paso, sin error ni salida. Es el optimizador del motor de drvarma y también el
de drtran, que usa el mismo `_qnewt`; drtran lo había sufrido con datos reales.

**Por qué parche y no menor**, por la regla de las anteriores: en el uso normal
—valores finitos— no se mueve ningún número. La suite de drvarma y la de drtran
dan los mismos resultados con la 0.1.7; sólo cambia el caso que antes no volvía.

## atsw 1.6.0 — 2026-09-26

Sube `drtran` a `>=0.2.5`.

**`mtram` no arrancaba en Python 3.10 ni 3.11** con la 1.5.0: drtran 0.2.4 usa
sintaxis de f-string que sólo acepta Python 3.12 y declara `>=3.10` (drtran
BUG-51). pip lo instalaba sin avisar y el asistente caía al importarse. Lo
encontró una instalación en frío de atsw 1.5.0 en contenedores limpios de
Python 3.10–3.13; la validación de atsw sólo levantaba art, y sólo en 3.12.

La validación de este paquete (`publish-atsw.yml`) instala ahora lo construido
en Python 3.10, 3.11, 3.12 y 3.13 e importa los TRES asistentes.

**Por qué 1.6.0 y no 1.5.1**, por la regla de las anteriores: drtran 0.2.5 trae
también que la puerta diagonal cuente las raíces de `ifadf` en la muestra
común, y con eso el veredicto de la puerta puede cambiar en modelos con raíces
estacionales. Un menor lo anuncia.

## atsw 1.5.0 — 2026-09-25

Sube `art-tseries` a `>=0.2.2`, `fue` a `>=0.1.16` y `pyfug` a `>=2.0.1`.

**art `>=0.2.2`.** En la 0.2.1, `generate_forecast`, `update_and_forecast` y
`sps_dashboard` fallan en toda instalación limpia —falta jinja2— (BUG-0191), y la
Q del texto cuenta un grado de libertad de más por cada factor de frecuencia
fija (BUG-0190). Detalle en `## art-tseries 0.2.2`.

**fue `>=0.1.16`** y **pyfug `>=2.0.1`** son las cotas que ya exige art 0.2.2: el
paraguas no anuncia menos de lo que necesita su componente. pyfug 2.0.0 rompe con
toda serie anual (pyfug/BUG-0002).

**Por qué 1.5.0 y no 1.4.1**, por la regla de la 1.3.0 y la 1.4.0: el diff son
tres cotas y su comentario, pero lo que las cotas hacen es forzar un salto que
**cambia veredictos** —en un modelo reformulado por el MEG la Q del texto sale
con otro p-valor—. Un menor lo anuncia; la línea `1.4.x` queda como la última
que resuelve art 0.2.1.

## atsw 1.4.0 — 2026-09-12

Sube `art-tseries` a `>=0.2.1` y `fue` a `>=0.1.14`.

**art `>=0.2.1`, por dos razones a la vez.** La 0.2.0 no funciona en Windows, y
donde arranca **contesta mal**, que es la clase de la cota de 1.3.0: la Q con los
grados de libertad equivocados, fechas de Treadway y de la alternativa
«intervenir» desplazadas con raíces estacionales, λ=1 sobre un índice cuando el
dominio no se reconocía, y un carril autónomo que se paraba en cada estimación.
Detalle en `## art-tseries 0.2.1`.

Y la cota hace falta aunque la 0.2.1 ya cumpla la anterior: con `>=0.1.12`,
**quien ya tiene atsw instalado no recibe la 0.2.1** con `pip install -U atsw`,
porque pip no sube una dependencia que ya satisface el mínimo.

**fue `>=0.1.14`** es la cota que ya exige art 0.2.1 (fue/BUG-0014, BUG-0005). El
paraguas no puede anunciar menos de lo que necesita su componente.

**Por qué 1.4.0 y no 1.3.1**, por la misma regla que dio la 1.3.0: el diff de
este paquete son dos cotas y su comentario, así que por contenido propio sería un
parche; pero lo que las cotas HACEN es forzar un salto que **cambia veredictos**
—con los mismos datos y la misma especificación pueden salir otra Q, otra fecha,
otra λ—. Un parche esconde eso; un menor lo anuncia. Y deja la línea `1.3.x` como
la última que resuelve `art 0.2.0`, para quien necesite reproducir un análisis
anterior.

## atsw 1.3.0 — 2026-09-02

Sube `art-tseries` a `>=0.1.12`, y **la razón es de otra clase que las
anteriores**.

Todas las cotas de este paquete han sido hasta ahora «la primera versión que
instala y arranca»: por debajo, el paquete no se importa o su motor C no carga.
**`art 0.1.11` instala y arranca perfectamente.**

Lo que arregla 0.1.12 es peor que no arrancar: **arranca y contesta mal.** La
nula del contraste de Shin-Fuller no era la de Shin-Fuller — imponía ρₘ en cada
factor del AR y anulaba el resto, así que el contraste **no era invariante a la
parametrización**: el mismo modelo ajustado daba Φ̂₁ᵤ = 25.746 o 7.632 según cómo
se escribiera el operador, y un paseo aleatorio puro salía «estacionario». Es el
contraste que cierra el **orden de integración**, o sea el nodo del que dependen
todos los demás; un veredicto equivocado ahí no se corrige aguas abajo, se
hereda.

Con él van dos del nodo de intervención: la fecha auto-detectada caía un período
antes en cualquier modelo diferenciado —tomaba el índice del residuo por el de la
serie— y el polinomio ω(B) se dibujaba con el signo crudo cuando el motor lo
resta, con lo que dos coeficientes que se suman parecían cancelarse.

**Una respuesta equivocada no avisa**, y por eso la cota es dura: un entorno que
resolviera `art 0.1.11` bajo este paraguas correría contrastes que ya sabemos mal
calibrados, sin que nada lo indicara.

**Por qué 1.3.0 y no 1.2.7.** El diff de este paquete son veinticuatro líneas
—la cota y su comentario—, así que por contenido propio sería un parche. Pero lo
que la cota HACE es forzar un salto que **cambia veredictos**: los mismos datos,
con la misma especificación, pueden recibir ahora una `d` distinta. Un parche
esconde eso; un menor lo anuncia. Y deja la línea `1.2.x` como la última que
resuelve `art 0.1.11`, para quien necesite reproducir un análisis anterior.

Detalle en `## art-tseries 0.1.12`, y los informes en `bugs/BUG-0065`, `0066`,
`0067`.

## atsw 1.2.6 — 2026-08-14

Sube las cotas a `fue>=0.1.11` y `art-tseries>=0.1.11`, y no es mantenimiento.

En fue 0.1.10 `FitResult.converged` dejó de significar «ifault == 0» y pasó a
exigir que el optimizador hubiera parado por el criterio del **gradiente**.
`art <=0.1.10` lanzaba `RuntimeError` cuando `converged` era falso, así que la
pareja **(art 0.1.10, fue 0.1.11) instala limpiamente y luego aborta** todo
contraste de razón de verosimilitudes que reestime bajo restricción — 18 errores
en el banco RV_M15, sobre modelos que paran por criterio de paso precisamente
**porque** la restricción los deja en una cresta.

`art 0.1.11` distingue las dos preguntas —el fallo del motor es `ifault`; un
ajuste que no es máximo es información y avisa—, y la cota es lo que impide que
un entorno resuelva la combinación rota. Las cotas de este paquete nunca son
cosméticas: cada una es la primera versión que funciona de verdad.

## atsw 1.1.0 — 2026-07-27

- Adds **drvarma>=0.1.1** to the suite — multivariate VARMA (exact-ML estimation,
  forecasting with bands, impulse responses, FEVD, diagnostics, volatility). So
  `pip install atsw` now pulls the univariate (fue/ART) *and* multivariate (drvarma)
  engines. Description/keywords updated (VARMA, multivariate).

## atsw 1.0.4 — 2026-07-23

- Pins bumped to **fue>=0.1.8** and **art-tseries>=0.1.3** so `pip install atsw`
  pulls the rescaling/forecast fixes and the naming/language pass.
- Description reworked: **"A Time Series Workshop"** — the fue + pyfug + ART suite,
  with the MCP server surfaced for discoverability.

## art-tseries 0.1.3 — 2026-07-23

Requires **fue>=0.1.8**. Rescaling made a single source of truth, seasonal-seed fix,
and a naming/language pass for the (English-majority) audience.

- **Rescaling P1 — `refactor` as single source of truth**
  (`docs/RESCALING_ARCHITECTURE.md`). No file/function hardcodes `100`: `_make_model`
  sets `model.refactor`; `_mu_seed(refactor)` seeds on the already-rescaled series;
  `_build_arma_on_model` forwards the base refactor; `_write_inp` writes
  `model.refactor`. Invariant `in-memory forecast == .pre round-trip forecast` now
  holds (`tests/test_rescaling_invariant.py`).
- **BUG-0006** (seed): the seasonal-AR seed was Yule-Walker'd on the
  harmonic-*containing* differenced series (positive `r(12)`), giving a positive Φ
  seed against the noise's negative Φ → spurious optimum for the US AR(2)×AR(2). Now
  the deterministic harmonics (+ Nyquist alter) are regressed out first; the seed is
  taken on the residual noise. Removes the per-country seed workaround.
- **BUG-0005** (seasonal package): the deterministic seasonal block (harmonic pairs +
  Nyquist alter) is now gated on a `seasonal` flag instead of `n_harmonics>0`, so
  low-frequency seasonal models are handled correctly.
- **Naming:** ART is now glossed **"A Real-Time Time-Series Analysis"** (Box-Jenkins-
  Treadway methodology retained in the description/README body). No package, module,
  or repo rename.
- **Seasonality routes** renamed from the school labels to the working hypothesis:
  **B1 — Deterministic seasonality** (D=0, harmonics), **B2 — Stochastic seasonality**
  (D=1, seasonal differencing).
- **Language:** the MCP server now instructs the assistant to **always respond in the
  user's language** (default English); user-facing route labels are in English.

## art-tseries 0.1.2 — 2026-07-19

Requires **fue>=0.1.7**. Fixes found reviewing the *Joseph's Cycles* models
(`Cycles/bugs_art_fue.md`); an in-repo bug tracker (`art.bugs` + `art-bug`) was
added, mirroring fue's.

- **BUG-0001** (inp-builder): an untransformed series fit with AR(p)+mean came back
  with μ≈0 and a spurious near-unit AR root absorbing the level, because the `.inp`
  hard-coded a ×100 rescaling while μ was seeded at 0. Added `_mu_seed()` =
  `refactor·mean(∇^d∇_s^D BoxCox_λ(y))` and pass it from `_make_model` /
  `_build_arma_on_model`. Validated: GE (λ=1) μ=126.15, GEP (λ=0) μ=6.7555.
- **BUG-0002** (identification): `recommended_d` required the strict consensus
  (ADF rejects AND KPSS doesn't), so a KPSS rejection over-differenced even when
  ADF rejected the unit root decisively. Now ADF governs: smallest d where ADF
  rejects. GEP d2→0, GE d1→0.
- **BUG-0003** (mcp-tools): `estimate_and_diagnose` gained an opt-in `output_path`
  that persists the `.pre`/`.out` trio via `_persist_pre_out` (previously only
  `confirm_and_estimate`, which carried BUG-0001).
- **BUG-0004** (roots): delta-method SEs for a complex AR(2) factor's damping and
  period in `ar_factorization` (ported from `caracterizar_operadores.car_ar2`,
  matching ABTreadway-Dperar2.xls). `d ± SE`, `per ± SE` when the 2×2 coefficient
  covariance is available.

## atsw 1.0.3 — 2026-07-19

- Floor the suite to the fixed engine/toolkit: `fue>=0.1.7`, `art-tseries>=0.1.2`
  (keeps `pyfug>=2.0`).

## Infrastructure — 2026-07-19

- Both packages now publish to PyPI via **trusted publishing** (OIDC) from GitHub
  Actions: `publish-art.yml` (tag `art-v*`) and `publish-atsw.yml` (tag `atsw-v*`).
  Build-only in the publish job (no install-smoke-test — a suite dependency may be
  unpublished at coordinated-release time).
