"""
LLM-friendly descriptions of ART analysis results.

Each function runs the corresponding ART computation and returns a
Description with structured markdown text, an optional embedded figure
(base64 PNG), and a recommendation for the analyst's next decision.

These are the building blocks for the MCP server and for any LLM
integration — they are independent of the transport protocol.
"""

from __future__ import annotations

import base64
import io
import math
from dataclasses import dataclass, field

import numpy as np
import numpy as _np
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

import art
from .identification import (
    boxcox_selection, plot_boxcox_selection,
    identification_listing, save_identification_report,
    apply_differences, boxcox_transform, transform_label,
    unit_root_tests, recommended_d, UnitRootResult,
)
from .seasonal_detection import detect_seasonality, plot_seasonality
from .model_detection import suggest_orders
from .diagnosis import diagnose, plot_diagnosis, q_label
from .formal_tests import (dcd, dcd_s, dcd_f, rv, meg, shin_fuller, dcd_overdiff_regular,
                           shin_fuller_sobreajuste,
                            dcd_underdiff_regular, D_MAX_REGULAR)
from .interventions import diagnose_interventions
from .full_report import _meg_suitable, _try

# ── pyfug integration ─────────────────────────────────────────────────────────
# pyfug is the primary graphics engine for standard plots (series+ACF/PACF,
# histogram, mean-deviation). Internal ART matplotlib figures are kept only for
# specialized plots (unit-root coloured table, ACF contribution bars, etc.).
try:
    from pyfug.graphics import plot_combined as _pyfug_combined
    from pyfug.graphics import plot_histogram as _pyfug_histogram
    from pyfug.graphics import plot_mean_deviation_pair as _pyfug_mdt_pair
    from pyfug.core import Tseries as _Tseries
    _PYFUG = True
except ImportError:
    _PYFUG = False



#: BUG-0011. Crítico al 5 % del DCD de sobre-diferenciación en f=0 cuando el
#: candidato lleva los armónicos estacionales y no la media, medido con el
#: motor exacto bandeado del estudio (research/sf_meg/deterministic_effect.py:
#: f=0, n=216, 4000 réplicas; pile-up 0.635, 10/5/1 % = 1.20/2.15/5.08).
_CRIT_ARMONICOS_F0 = 2.15

def _pyfug_ts(data, freq: int, start: tuple, name: str = "") -> "_Tseries":
    """Wrap a numpy array (or fue TimeSeries .data) as a pyfug Tseries."""
    arr = np.asarray(data, dtype=float)
    begyear, begtime = int(start[0]), int(start[1])
    return _Tseries(name=name, freq=freq, nobs=len(arr),
                    begyear=begyear, begtime=begtime, data=arr)


def _num(x: float) -> str:
    return f"{x:.4g}" if abs(x) < 1 else f"{x:.2f}"


def _en_porcentaje(lam: float, d: int = 0, D: int = 0) -> bool:
    """¿Va en % la línea de estadísticos de pyfug? — BUG-0219.

    El convenio de fug C es ×100 y «%», correcto cuando lo dibujado es una TASA:
    100·∇ln y (λ=0 con alguna diferencia). Un nivel en log («w̄ = 429,39 %»
    para ln IPC_ES_SA) o una serie sin log no se dan en %. Para los residuos de
    un modelo basta λ=0: son innovaciones de ln y, en fracción. pyfug ≥ 2.0.2
    (`percent=`, su BUG-0008)."""
    return float(lam) == 0.0 and int(d) + int(D) >= 1


def _pyfug_from_fue(ts) -> "_Tseries":
    """Convert a fue TimeSeries to pyfug Tseries."""
    return _pyfug_ts(ts.data, ts.freq, ts.start, name=ts.name or "")


def _resid_start(model) -> tuple:
    """Compute the correct calendar start for model.residuals.

    fue's TimeSeries.residuals doesn't propagate the series start, so we
    derive it: the first residual corresponds to the first observation of
    the original series that survives the differencing — d regular, D seasonal
    AND the seasonal unit roots of `ifadf` (`desfase_observaciones`).
    """
    s0   = model.series.start
    freq = model.series.freq if model.series.freq > 0 else 1
    # No es `d + D·freq`: las raíces estacionales de `ifadf` también se comen
    # observaciones (2 cada frecuencia interior, 1 la de Nyquist). Contándolas
    # a mano sin ellas, el eje de la figura de diagnosis de un modelo del MEG
    # se corría hacia atrás —en IPC_FR m03, dos raíces, el último residuo se
    # dibujaba en 8/2019 siendo 12/2019— y los escaneos sobre residuos
    # fechaban mal. La cuenta vive en un sitio (BUG-0172, BUG-0185).
    # La cuenta vive en fue desde BUG-0023 de fue: es conocimiento del modelo.
    from fue.diagnostics import residuals_start
    return residuals_start(model)


# ---------------------------------------------------------------------------
# Result type
# ---------------------------------------------------------------------------

@dataclass
class Description:
    """
    LLM-consumable result from an ART analysis step.

    Attributes
    ----------
    summary : str
        Markdown text. Key numbers in **bold**. Concise — 3-10 lines.
    figure_b64 : str | None
        Base64-encoded PNG figure, or None if not applicable.
    recommendation : str
        What the analyst should decide or do next.
    data : dict
        Structured data for programmatic use (key numbers, flags).
    """
    summary: str
    figure_b64: str | None
    recommendation: str
    data: dict = field(default_factory=dict)


# ---------------------------------------------------------------------------
# Box-Cox
# ---------------------------------------------------------------------------

def describe_boxcox(ts) -> Description:
    """Compute Box-Cox selection and recommend lambda."""
    result = boxcox_selection(ts)
    fig = plot_boxcox_selection(ts)     # pyfug's m-dt pair
    b64 = _fig_b64(fig)
    plt.close(fig)

    s = result.name or ts.name or "series"
    n = ts.nobs

    # BUG-0059. Esto devolvía `abs(...)` y el signo se perdía antes de imprimirse.
    # El MÓDULO es el criterio correcto --se elige la escala cuya dependencia
    # media-dispersión está más cerca de cero-- pero el SIGNO es el diagnóstico, y
    # dice cosas opuestas:
    #
    #   corr > 0  la dispersión CRECE con el nivel → INFRA-transformado
    #   corr < 0  la dispersión CAE con el nivel   → SOBRE-transformado
    #
    # Y lo que de verdad se perdía es el caso de signos OPUESTOS. Sobre PGAS,
    # λ=1 da +0.150 y λ=0 da −0.173: una escala se queda corta y la otra se pasa,
    # así que la λ correcta está ENTRE las dos. Impreso en valor absoluto sale
    # «0.150 frente a 0.173, diferencia 0.024, decisión ambigua, las dos son
    # razonables» — que es falso: ninguna de las dos lo es.
    def _corr(mdt):
        x, y = np.array(mdt.means_std), np.array(mdt.stds_std)
        if x.std() < 1e-10 or y.std() < 1e-10:
            return 0.0
        return float(np.corrcoef(x, y)[0, 1])

    corr_raw_s = _corr(result.mdt_raw)      # con signo, para diagnosticar
    corr_log_s = _corr(result.mdt_log)
    corr_raw = abs(corr_raw_s)              # módulo, para decidir
    corr_log = abs(corr_log_s)
    horquilla = (corr_raw_s * corr_log_s < 0
                 and min(abs(corr_raw_s), abs(corr_log_s)) > 0.05)
    gap      = corr_raw - corr_log          # >0 → log mejor
    ambiguous = abs(gap) < 0.10
    prefers_log = corr_log < corr_raw
    rec_lam = 0.0 if prefers_log else 1.0
    rec_str = "log (λ=0)" if prefers_log else "identidad (λ=1)"

    def _lectura(c):
        # BUG-0225: «→ se pasa» no decía QUÉ se pasaba.
        if c > 0.05:
            return "la dispersión CRECE con el nivel → esta escala no la estabiliza"
        if c < -0.05:
            return "la dispersión CAE con el nivel → esta escala transforma de más"
        return "sin dependencia apreciable"

    lines = [
        f"## Box-Cox — {s}  (n={n})",
        f"- Correlación media-std con λ=1 (original): **{corr_raw_s:+.3f}** "
        f"— {_lectura(corr_raw_s)}",
        f"- Correlación media-std con λ=0 (log):      **{corr_log_s:+.3f}** "
        f"— {_lectura(corr_log_s)}",
        f"- Recomendación: **{rec_str}**",
    ]

    if horquilla:
        lines += [
            "",
            "> ⚠ **Los dos signos son OPUESTOS: la λ correcta está ENTRE las "
            f"dos.** Con λ=1 la dispersión crece con el nivel ({corr_raw_s:+.3f}) "
            f"y con λ=0 cae ({corr_log_s:+.3f}): una escala se queda corta y la "
            "otra se pasa. Eso NO es «las dos son razonables» — es que ninguna "
            "de las dos anula la dependencia, y elegir por el módulo más pequeño "
            "es arbitrario.",
            ">",
            "> La suite sólo ofrece λ∈{0, 1}, así que la decisión no la cierra "
            "este estadístico: la cierra el DOMINIO de la serie. Un índice de "
            "precios o una magnitud multiplicativa van a λ=0 aunque el módulo "
            "favorezca marginalmente a λ=1, porque un modelo en niveles no tiene "
            "escala interpretable (ver `policy.decide_lambda` y BUG-0040).",
        ]

    # BUG-0247: con la horquilla el aviso genérico se contradecía con el de
    # arriba («Ambas … son razonables» tras «Eso NO es "las dos son
    # razonables"»). La horquilla ya dice qué hacer: decide el dominio.
    if ambiguous and not horquilla:
        lines += [
            "",
            f"⚠ **Decisión ambigua** — la diferencia entre escalas es pequeña "
            f"(Δcorr={abs(gap):.3f} < 0.10). Ambas transformaciones son razonables.",
            "- λ=0 (log) es preferible si la serie es un índice de precios o magnitud "
            "multiplicativa, porque estabiliza la varianza a largo plazo.",
            "- λ=1 (original) es preferible si la variabilidad no depende del nivel "
            "o si se necesita interpretabilidad directa.",
        ]
    elif prefers_log:
        lines += [
            "",
            f"La escala log reduce la correlación media-std de {corr_raw_s:+.3f} a "
            f"{corr_log_s:+.3f}: la varianza es más homogénea entre períodos.",
            "Esto es habitual en índices de precios y series multiplicativas.",
        ]
    else:
        lines += [
            "",
            # BUG-0225: citaba |corr| sin signo (0.305 con corr = −0,305) y
            # llamaba «homogénea» a cualquier correlación no positiva.
            (f"En la escala original la dispersión no crece con el nivel "
             f"(corr = {corr_raw_s:+.3f}), y el log no la hace más estable "
             f"(corr = {corr_log_s:+.3f}): el gráfico no pide logaritmos. Si el "
             "dominio los pide, decide el dominio."
             if corr_raw_s <= 0.05 else
             f"La escala original deja menos dependencia media-dt "
             f"(corr = {corr_raw_s:+.3f}) que el log (corr = {corr_log_s:+.3f}). "
             "Si el dominio pide logaritmos, decide el dominio."),
        ]

    # BUG-0247: el nodo que sigue a λ es d (la serie transformada y su
    # ACF/PACF a d = 0), no la estacionalidad.
    siguiente = "Siguiente paso: la serie transformada y su ACF/PACF a d = 0, para decidir d."
    if horquilla:
        rec = (
            f"Signos opuestos: la λ correcta está entre 0 y 1, y este estadístico "
            f"no la decide; la decide el dominio. Índice de precios o magnitud "
            f"multiplicativa → λ=0.0 (log). "
            f"{siguiente}"
        )
    elif ambiguous:
        rec = (
            f"Decisión ambigua (Δ={abs(gap):.3f}). "
            f"Si la serie es un índice de precios, confirma λ=0.0 (log) por convención. "
            f"Si no, puedes usar λ=1.0 (original). "
            f"{siguiente}"
        )
    else:
        rec = (
            f"Confirma λ={rec_lam}. "
            f"{siguiente}"
        )

    return Description(
        summary="\n".join(lines),
        figure_b64=b64,
        recommendation=rec,
        data={
            "prefers_log": prefers_log,
            "recommended_lambda": rec_lam,
            "corr_raw": corr_raw,            # módulo: es lo que decide
            "corr_log": corr_log,
            "corr_raw_signed": corr_raw_s,   # signo: es lo que diagnostica
            "corr_log_signed": corr_log_s,
            "horquilla": horquilla,          # signos opuestos → λ entre 0 y 1
            "ambiguous": ambiguous,
            "gap": gap,
        },
    )


# ---------------------------------------------------------------------------
# Seasonal detection
# ---------------------------------------------------------------------------

ANNUAL_SEASONALITY = (
    "**Datos anuales (s = 1): no hay frecuencias estacionales**, así que no hay "
    "contraste de estacionalidad que hacer: **D = 0 por construcción**, sin "
    "armónicos. Un ciclo que se repita cada varios años (poblaciones, ciclos "
    "económicos) no es estacional —su periodo no es fijo ni divide al año—: lo "
    "modela la parte AR con raíces complejas, y `ar_factorization` da su periodo "
    "y su amortiguamiento."
)


def describe_seasonality(ts) -> Description:
    """Run HAC F-test for seasonality and recommend d, D and decision A/B1/B2.

    BUG-0196: with annual data (freq = 1) there are no seasonal frequencies,
    so there is nothing to test — no F with zero numerator degrees of
    freedom, no empty figure, no B1/B2 routes: D = 0 by construction."""
    import numpy as np
    from ._raiz_unitaria import adf as _adf, kpss as _kpss

    if int(getattr(ts, "freq", 1) or 1) <= 1:
        return Description(
            summary=ANNUAL_SEASONALITY,
            figure_b64=None,
            recommendation="Decisión A. D = 0 por construcción (datos anuales), sin armónicos.",
            data={"seasonal_detected": False, "decision": "A", "recommended_D": 0,
                  "annual": True, "freq_results": []},
        )

    result = detect_seasonality(ts)
    fig    = plot_seasonality(result)
    b64    = _fig_b64(fig)
    plt.close(fig)

    s     = ts.name or "series"
    det   = result.seasonal_detected
    freqs = result.freq_results or []

    # ADF and KPSS on the log-differenced series (d=1) to support d recommendation
    try:
        import fue as _fue
        y = np.array(ts.data, dtype=float)
        if any(v <= 0 for v in y):
            y_diff = np.diff(y)
        else:
            y_diff = np.diff(np.log(y))
        adf_stat, adf_p, *_ = _adf(y_diff)
        kpss_stat, kpss_p, *_ = _kpss(y_diff)
        adf_ok   = adf_p  < 0.05   # rejects unit root → stationary
        kpss_ok  = kpss_p > 0.05   # does not reject stationarity
        d_ok     = adf_ok and kpss_ok
        unit_root_text = (
            f"ADF p={adf_p:.4f} ({'rechaza raíz unitaria ✓' if adf_ok else 'no rechaza ✗'}), "
            f"KPSS p={kpss_p:.4f} ({'estacionaria ✓' if kpss_ok else 'no estacionaria ✗'})"
        )
    except Exception:
        d_ok = True
        unit_root_text = "(tests de raíz unitaria no disponibles)"

    sig_freqs = [
        f"f={fr.freq_idx} (χ²={fr.wald_stat:.1f}, p={fr.p_value:.4f})"
        for fr in freqs if fr.p_value < 0.05
    ]

    # Decision A / B1 / B2
    if not det:
        decision = "A"
    else:
        decision = "B1"   # start with D=0 + harmonics; MEG will clarify

    lines = [
        f"## Detección de estacionalidad — {s}",
        f"- F-test HAC conjunto: **F={result.f_stat:.2f}**, p={result.p_value:.4f}",
        f"- Estacionalidad detectada: **{'Sí' if det else 'No'}**",
    ]
    if sig_freqs:
        lines.append(f"- Frecuencias significativas: {', '.join(sig_freqs)}")
    else:
        lines.append("- Ninguna frecuencia armónica significativa.")

    lines += ["", f"**Tests raíz unitaria sobre ∇log(y):** {unit_root_text}"]

    if decision == "A":
        lines += [
            "",
            "**Decisión A — sin estacionalidad.**",
            "- La d confirmada, D=0, sin armónicos cos/sin. Una diferencia más "
            "sólo si en esa d los dos contrastes ven raíz unitaria (un paso cada vez).",
            "- La serie diferenciada es estacionaria: el modelo ARMA sobre ∇y es apropiado.",
        ]
    else:
        lines += [
            "",
            "**Decisión B1 — estacionalidad determinista (punto de partida recomendado).**",
            "- D=0, con armónicos cos/sin en **TODAS** las frecuencias, f=1..s/2.",
            "- Los armónicos absorben el patrón estacional fijo (igual cada año).",
            "- MEG (etapa 3, tras estimar) validará si alguna frecuencia es",
            "  estocástica y conviene pasar a B2.",
            "",
            "⚠ **La lista de frecuencias significativas de arriba es DESCRIPTIVA, no",
            "  una regla de selección.** No se omite el armónico de una frecuencia",
            "  porque el HAC no la marque, y menos aquí:",
            "  - el modelo nulo del MEG en la frecuencia f **es** el armónico",
            "    determinista en f. Si no se pone, esa frecuencia deja de ser una",
            "    pregunta: no se puede contrastar lo que no está;",
            "  - un estadístico bajo en f es evidencia **a favor** de estacionalidad",
            "    estocástica en f — amplitud que vaga y promedia hacia cero—, que es",
            "    justo lo que el MEG viene a decidir;",
            "  - y en este punto no hay nada estimado: el único criterio disponible",
            "    procede de un modelo sin ARMA, cuyos errores estándar están",
            "    inflados por la dinámica sin modelar.",
            "  La poda, si procede, va DESPUÉS del MEG y sobre un modelo adecuado.",
            "",
            "**Decisión B2 — estacionalidad multiplicativa (tradición Box-Jenkins).**",
            "- D=1: diferencia estacional ∇_s elimina el patrón estacional.",
            "- Sin armónicos cos/sin; usar AR_s / MA_s para la estructura seasonal.",
            "- Modelo: SARIMA(p,d,q)(P,1,Q)_s — elegir P, Q en la identificación.",
            "- Adoptar si MEG confirma estacionalidad estocástica, o directamente",
            "  si la tradición B-J original es preferida.",
        ]

    if not d_ok:
        # BUG-0210: «el ADF no rechaza» se decía siempre que fallara ALGUNO de
        # los dos, también con ADF p=0,031 (Salamanca) o p=0,000 (IPC_ES_SA), donde
        # quien discrepa es el KPSS. La frase lee su propio p.
        _ser = "∇log(y)" if all(v > 0 for v in ts.data) else "∇y"
        if not adf_ok:
            _que_dicen = (f"El ADF sobre {_ser} no rechaza la raíz unitaria "
                          f"(p={adf_p:.4f})"
                          + ("" if kpss_ok else
                             f" y el KPSS rechaza la estacionariedad "
                             f"(p={kpss_p:.4f})"))
        else:
            _que_dicen = (f"El ADF sobre {_ser} rechaza la raíz unitaria "
                          f"(p={adf_p:.4f}), pero el KPSS rechaza la "
                          f"estacionariedad (p={kpss_p:.4f})")
        if det:
            # BUG-0023: la estacionalidad acaba de detectarse TRES LÍNEAS más
            # arriba, en este mismo bloque. La regresión del ADF no lleva
            # términos estacionales, así que el patrón cae en su varianza
            # residual, infla el error típico del coeficiente y sesga el
            # contraste hacia NO rechazar la raíz unitaria — que se lee como
            # «vuelve a diferenciar». Emitir «Considera d=2» aquí es tomar la
            # contaminación por evidencia.
            lines += [
                "",
                f"ℹ {_que_dicen}, pero **eso no es evidencia de "
                "d=2 aquí**: la estacionalidad que se acaba de detectar no entra "
                "en las regresiones de los contrastes, cae en su varianza residual "
                "y los sesga hacia «diferencia otra vez». Primero se trata la estacionalidad "
                "(D y/o armónicos); el orden de integración se decide después, y "
                "el contraste que vale sobre el modelo estimado es Shin-Fuller.",
            ]
        elif adf_ok:
            # BUG-0227: con el ADF rechazando, la fila es ambigua y no abre la
            # pregunta de otra diferencia — la regla de un paso exige que los
            # DOS vean raíz unitaria (policy._un_paso_desde).
            lines += [
                "",
                f"ℹ {_que_dicen}: fila ambigua. Con el ADF rechazando no es "
                "evidencia de una diferencia más; si sobra o falta, lo dicen "
                "Shin-Fuller y el DCD sobre el modelo estimado.",
            ]
        else:
            # BUG-0197: this is EVIDENCE, not the decision. The guided node 3
            # asks «one more difference?» with its own table and one verdict;
            # a second instruction here («Considera d=2») contradicted it.
            lines += [
                "",
                f"⚠ {_que_dicen}: queda abierta "
                "la pregunta de una diferencia más. Se contesta con ADF+KPSS en "
                "d+1 y, sobre el modelo estimado, con Shin-Fuller y el DCD de "
                "sobrediferenciación — no con este contraste solo.",
            ]

    if decision == "B1":
        rec = (
            "Decisión B1 por defecto — estacionalidad determinista. Confirma D=0 "
            "con armónicos. MEG validará si alguna frecuencia requiere D=1 más adelante. "
            "Alternativa: pasar a B2 (estacionalidad estocástica, D=1) directamente."
        )
    elif decision == "A":
        rec = "Decisión A. Confirma D=0, sin armónicos."
    else:
        rec = f"Decisión {decision}."
    rec += " Siguiente paso: listado de identificación (p, q)."

    return Description(
        summary="\n".join(lines),
        figure_b64=b64,
        recommendation=rec,
        data={
            "seasonal_detected": det,
            "decision": decision,
            "f_stat": result.f_stat,
            "p_value": result.p_value,
            "recommended_D": 0,
            "multiplicative_available": det,
            "d_stationary": d_ok,
            "significant_frequencies": [fr.freq_idx for fr in freqs if fr.p_value < 0.05],
        },
    )


# ---------------------------------------------------------------------------
# Unit root tests (Bloque L)
# ---------------------------------------------------------------------------

def describe_unit_root(ts, lam: float = 0.0, max_d: int = 2,
                       current_d: int = 0) -> Description:
    """
    Run ADF + KPSS for d=0…max_d and return a coloured summary table.

    Returns a Description with:
      summary      — markdown table of test statistics and verdicts
      figure_b64   — None: esta descripción NO lleva figura (BUG-0127)
      recommendation — recommended d with reasoning
      data         — list of per-level dicts + recommended_d
    """
    # BUG-0227. Un paso cada vez, también en la TABLA. Desde una d ya confirmada
    # la pregunta del nodo es «¿hace falta UNA MÁS?», y se contesta con dos filas:
    # la d actual y d+1. Las filas de abajo reabrían una decisión ya tomada
    # (IPC_ES_SA, paso 3 con d=1: «En d=0 el ADF rechaza… la recomendación de la
    # tabla es d=0, POR DEBAJO de la d=1 confirmada»), y `recommended_d`, que
    # recorre la tabla desde arriba, podía devolver un valor por debajo de la d
    # actual. Con current_d=0 (paso 2, `unit_root_analysis`, carril autónomo)
    # la tabla es la de siempre.
    results = [r for r in unit_root_tests(ts, lam=lam, max_d=max_d)
               if r.d >= int(current_d)]
    rec_d   = recommended_d(results) if results else int(current_d)

    # ¿Cuánto de la serie ES la tendencia? R² de una recta sobre el nivel
    # transformado. Es evidencia, no decisión: la política la usa para dudar de
    # un `recommended_d = 0` sobre una serie que sube (BUG-0016), y la fracción
    # de varianza explicada es lo que corresponde a "observar el gráfico" —
    # una pendiente puede ser significativa y no dominar nada. Medido: las
    # series anuales de precipitación de Cycles, que son I(0), dan 0.076 y
    # 0.035 con pendiente HAC significativa; IPC_ES da 0.910.
    _yv = np.asarray(ts.data, float)
    _z = np.log(np.where(_yv > 0, _yv, np.nan)) if lam == 0.0 else _yv
    trend_r2 = 0.0
    if _z.size >= 3 and np.all(np.isfinite(_z)):
        _t = np.arange(_z.size, dtype=float)
        _fit = np.polyval(np.polyfit(_t, _z, 1), _t)
        _sst = float(((_z - _z.mean()) ** 2).sum())
        if _sst > 0:
            trend_r2 = float(1.0 - ((_z - _fit) ** 2).sum() / _sst)

    _VERDICT_ES = {
        "stationary": "estacionaria ✓",
        "unit_root":  "raíz unitaria ✗",
        "ambiguous":  "ambiguo ⚠",
    }
    _COLOR = {
        "stationary": "#c8e6c9",   # light green
        "unit_root":  "#ffcdd2",   # light red
        "ambiguous":  "#fff9c4",   # light yellow
    }

    # --- markdown summary -----------------------------------------------
    lines = [
        "## Especificación inicial de d — ADF + KPSS",
        "",
        "> Herramientas de especificación exploratorias (al nivel de gráficos y ACF).",
        "> El contraste formal sobre el modelo estimado es Shin-Fuller (1998),",
        "> que se aplica en la fase de contrastes formales tras la estimación.",
        "",
    ]
    lines.append(
        "| d | Serie | n | ADF t | ADF p | ADF | KPSS η | KPSS p | KPSS | Veredicto |"
    )
    lines.append("|---|-------|---|-------|-------|-----|--------|--------|------|-----------|")
    for r in results:
        adf_v  = "✓" if r.adf_rejects  else "✗"
        kpss_v = "✓" if not r.kpss_rejects else "✗"
        lines.append(
            f"| {r.d} | {r.label} | {r.n} |"
            f" {r.adf_stat:+.3f} | {r.adf_pvalue:.4f} | {adf_v} |"
            f" {r.kpss_stat:.3f} | {r.kpss_pvalue:.4f} | {kpss_v} |"
            f" {_VERDICT_ES[r.verdict]} |"
        )

    # BUG-0056. Esta herramienta es la CAPA DE EVIDENCIA y `recommended_d`
    # informa de lo que los contrastes encuentran, en crudo. El tope de la
    # escuela --un paso cada vez, y la estacionalidad acota d-- vive en
    # `policy.decide_d`, y así está por diseño: el `.data` sigue crudo para que
    # la política no lo tope dos veces.
    #
    # Lo que estaba mal es que el TEXTO hablaba con voz de recomendación: «d = 2»
    # y «Usa d=2», sin mencionar el tope ni que la estacionalidad todavía no se
    # ha contrastado. Un analista que llama a esta herramienta directamente
    # --los dos carriles del RUN 3 lo hicieron-- se salta la capa de política sin
    # enterarse, y vuelve a caer en el salto d=0→2 que BUG-0016 y BUG-0023
    # arreglaron aguas abajo. Sobre RATIO: d=0 con raíz unitaria, d=1 AMBIGUO,
    # d=2 estacionaria → recomendaba 2, saltándose la duda entera.
    from art.policy import decide_d as _decide_d, razon_d as _razon_d, THRESHOLDS as _TH
    _ev = {"recommended_d": rec_d, "trend_r2": trend_r2,
           "results": [{"d": r.d, "verdict": r.verdict} for r in results]}
    _rec_pol = _decide_d(_ev, seasonal=None, current_d=int(current_d), max_step=1)
    # BUG-0210 (2): QUÉ regla movió la d, para decir ésa y no otra.
    _razon = _razon_d(_ev, seasonal=None, current_d=int(current_d), max_step=1)

    # BUG-0210. Esto era una plantilla por valor de d: «primera diferencia con
    # consenso» debajo de una fila d=1 marcada «ambiguo ⚠» (Retiro, Salamanca),
    # y «serie ya estacionaria en niveles» con d=0 ambiguo y d=2 la única fila
    # con consenso (IPC_ES_SA). `recommended_d` toma la primera fila en la que el
    # ADF rechaza, diga lo que diga el KPSS (BUG-0002): esa d se mantiene, pero
    # la frase lee el VEREDICTO de su fila y dice dónde está el consenso.
    _fila = next((r for r in results if r.d == rec_d), None)
    if _fila is None or _fila.verdict == "stationary":
        _que_es = ("serie ya estacionaria en niveles" if rec_d == 0 else
                   "primera diferencia con consenso" if rec_d == 1 else
                   f"{rec_d} diferencias hasta el consenso")
    else:
        if _fila.verdict == "ambiguous":
            # Una fila que se contradice no es un hallazgo de estacionariedad:
            # es el aspecto que tiene la falta de potencia.
            _que_es = (
                f"**sin consenso**. En d={rec_d} el ADF rechaza la raíz unitaria "
                f"(p={_fila.adf_pvalue:.4f}) y el KPSS rechaza la estacionariedad "
                f"(p={_fila.kpss_pvalue:.4f}): fila **ambigua**, se contradicen"
                if _fila.adf_rejects else
                f"**sin consenso**. El ADF no rechaza en ningún orden, y en "
                f"d={rec_d}, el último, tampoco el KPSS (p={_fila.adf_pvalue:.4f}, "
                f"p={_fila.kpss_pvalue:.4f}): fila **ambigua**")
        else:
            _que_es = ("**sin consenso**: en ningún orden de la tabla se rechaza "
                       "la raíz unitaria")
        _cons = [r.d for r in results if r.verdict == "stationary"]
        if len(_cons) == 1:
            _que_es += (f"; el único orden con consenso de los dos contrastes "
                        f"es d={_cons[0]}")
        elif _cons:
            _que_es += (f"; los órdenes con consenso de los dos contrastes son "
                        f"d={', '.join(str(c) for c in _cons)}")
        else:
            _que_es += "; ningún orden de la tabla tiene el consenso de los dos"
    lines += [
        "",
        f"**Lo que encuentran los contrastes**: d = {rec_d} ({_que_es})."
        if _fila is None or _fila.verdict == "stationary" else
        f"**Lo que encuentran los contrastes**: {_que_es}.",
    ]
    # BUG-0197: the «starting point» advice answers the question asked FROM
    # THE LEVEL. At d > 0 the caller asks «one more?» and gives the one verdict
    # itself; repeating «d = 1, no 2» there was a second, contradicting voice.
    if _rec_pol != rec_d and current_d == 0 and _razon == "tendencia":
        # BUG-0210. La d=1 la pone la regla de la TENDENCIA, no el tope de un
        # paso: la plantilla de abajo («un paso cada vez», «saltar a d=…», «la
        # estacionalidad sesga el ADF hacia NO rechazar») hablaba de otra cosa,
        # y aquí el ADF ha RECHAZADO. Medido sobre IPC_ES_SA (el IPC desestacionalizado
        # de la P02): ADF con constante p=0,036 en niveles —la serie es cóncava,
        # crece 3,3→1,6→0,7 %/año—, con tendencia p=0,87; una recta explica el
        # 91 % del nivel.
        lines += [
            "",
            f"> ⚠ **Punto de partida: d = {_rec_pol}.** La serie tiene una "
            f"tendencia clara —una recta explica el **{100 * trend_r2:.0f} %** del "
            f"nivel (más del {100 * _TH['trend_dominates']:.0f} %)— y eso, con una "
            f"ACF que decae despacio, es lo que decide d. La tabla es apoyo, y aquí "
            f"el ADF no tiene potencia: su regresión lleva constante pero no "
            f"tendencia, y basta una curvatura —un crecimiento que se frena— para "
            f"que rechace."
            + (" Que ADF y KPSS se contradigan es el aspecto que tiene esa falta "
               "de potencia, no un hallazgo de estacionariedad."
               if _fila is not None and _fila.verdict == "ambiguous" else ""),
            ">",
            "> No se pierde nada empezando en d=1: esto es especificación INICIAL. "
            "Si sobra la diferencia, lo dirá el DCD de sobrediferenciación sobre "
            "el modelo estimado, en `formal_tests`.",
        ]
    elif _rec_pol != rec_d and current_d == 0:
        _salto = [r.verdict for r in results if 0 < r.d < rec_d]
        lines += [
            "",
            f"> ⚠ **Punto de partida recomendado: d = {_rec_pol}, no {rec_d}.** "
            f"Un paso cada vez. Desde d=0 la pregunta que los contrastes "
            f"responden es «¿hace falta AL MENOS una diferencia?», no «cuántas»: "
            f"saltar a d={rec_d} contesta una pregunta que nadie ha hecho"
            + (f", y de paso se salta el d=1 que sale «"
               f"{_VERDICT_ES.get(_salto[0], _salto[0])}»" if _salto else "") + ".",
            ">",
            "> Y la estacionalidad **todavía no se ha contrastado**. La regresión "
            "del ADF no lleva términos estacionales, así que un patrón estacional "
            "fuerte se le va a la varianza residual y sesga el contraste hacia NO "
            "rechazar la raíz unitaria — que se lee como «diferencia otra vez».",
            ">",
            "> No se pierde nada empezando bajo: esto es especificación INICIAL. "
            "El contraste de verdad sobre el orden de integración llega al final, "
            "sobre un modelo adecuado, con `formal_tests` (Shin-Fuller y el DCD "
            "de sobrediferenciación).",
        ]
    lines += [
        "",
        "ADF H₀: raíz unitaria — rechazar (✓) indica estacionariedad.",
        "KPSS H₀: estacionariedad — no rechazar (✓) indica estacionariedad.",
    ]

    # SIN FIGURA — BUG-0127.
    #
    # Aquí había una tabla dibujada con matplotlib: las mismas nueve columnas
    # que el markdown de arriba, coloreadas. Se retira por dos razones, y la
    # segunda es la que la convierte en defecto y no en gasto:
    #
    # 1. NO ENSEÑABA NADA QUE NO ESTUVIERA EN EL TEXTO. Una figura se justifica
    #    cuando muestra algo que no cabe en una tabla —una forma, una serie, un
    #    correlograma—. Ésta era la tabla. 24 KB de imagen para que el modelo
    #    leyera lo que ya tenía en texto plano, y al analista el markdown le
    #    sirve mejor porque no depende de que el visor abra.
    #
    # 2. CONTRADECÍA AL TEXTO QUE LA ACOMPAÑA. Pintaba en VERDE la fila d=2
    #    —«estacionaria ✓»— mientras la recomendación, tres párrafos más
    #    arriba, dice literalmente «punto de partida recomendado: d = 1, no 2;
    #    un paso cada vez» y explica que la estacionalidad sin contrastar sesga
    #    el ADF hacia diferenciar de más. El color decía lo contrario que la
    #    doctrina, y el color es lo que se mira primero.
    #
    # El veredicto por fila sigue estando, con sus ✓/✗, en el markdown.
    b64 = None

    # --- recommendation ---------------------------------------------------
    verdicts = {r.d: r.verdict for r in results}
    if _razon == "tendencia":
        # BUG-0210: «Procede con d=0» / «confirmar d=0» bajo un punto de
        # partida d=1 eran dos instrucciones contrarias.
        rec_text = (
            f"Punto de partida d={_rec_pol}: la serie tiene una tendencia clara "
            f"(una recta explica el {100 * trend_r2:.0f} % del nivel) y el ADF, "
            f"sin término de tendencia, no tiene potencia aquí. El orden de "
            f"integración se contrasta en `formal_tests`, sobre el modelo estimado."
        )
    elif rec_d == 0 and verdicts.get(0) == "stationary":
        rec_text = (
            "La serie en niveles (d=0) es estacionaria según ADF y KPSS. "
            "Procede con d=0."
        )
    elif verdicts.get(rec_d) == "stationary":
        if _rec_pol != rec_d:
            # BUG-0056: «Usa d=2» era una instrucción, y salteaba el tope.
            rec_text = (
                f"Los contrastes llegan a la estacionariedad en d={rec_d}, pero "
                f"el punto de partida es d={_rec_pol}: un paso cada vez, y la "
                f"estacionalidad aún no se ha contrastado (contamina el ADF hacia "
                f"NO rechazar). Empieza en d={_rec_pol} y deja el orden de "
                f"integración para `formal_tests`, sobre el modelo estimado."
            )
        else:
            rec_text = (
                f"La serie con d={rec_d} diferencia(s) es estacionaria. "
                f"Usa d={rec_d}."
            )
    elif any(r.verdict == "ambiguous" for r in results):
        rec_text = (
            f"Resultados ambiguos. La inspección visual del ACF (listado de "
            f"identificación) es necesaria para confirmar d={rec_d}."
        )
    else:
        rec_text = (
            f"No se detectó estacionariedad hasta d={max_d}. "
            "Revisa la serie: posible varianza no estacionaria o outliers."
        )

    return Description(
        summary="\n".join(lines),
        figure_b64=b64,
        recommendation=rec_text,
        data={
            "recommended_d": rec_d,          # CRUDO: la política lo topa (BUG-0056)
            "recommended_d_policy": _rec_pol,
            "trend_r2": trend_r2,
            "results": [
                {
                    "d": r.d, "label": r.label, "n": r.n,
                    "adf_stat": r.adf_stat, "adf_pvalue": r.adf_pvalue,
                    "adf_rejects": r.adf_rejects,
                    "kpss_stat": r.kpss_stat, "kpss_pvalue": r.kpss_pvalue,
                    "kpss_rejects": r.kpss_rejects,
                    "verdict": r.verdict,
                }
                for r in results
            ],
        },
    )


# ---------------------------------------------------------------------------
# Identification (ACF/PACF + order suggestions)
# ---------------------------------------------------------------------------

#: Raíz inversa real y positiva a partir de la cual un factor «casi se cancela»
#: con una diferencia (BUG-0239): φ̂ ≥ 0,9 apunta a una ∇ que falta; θ̂ ≥ 0,9, a
#: una que sobra. Y siempre que el OTRO lado no la cancele (una raíz AR y una MA
#: casi iguales se anulan entre sí, no con la diferencia): las dos a menos de
#: `HOLGURA_CANCELACION` no avisan. Medido con 60 réplicas por caso (n = 200):
#: 4 % de avisos en modelos sin persistencia (ruido, AR(1) 0,6, MA(1) 0,5,
#: ARMA(1,1) 0,6/0,3); 72 % en ARMA(1,1) 0,95/0,7, 43 % en un I(2) con d = 1,
#: 88-95 % sobrediferenciando un I(0).
RAIZ_PERSISTENTE = 0.9
HOLGURA_CANCELACION = 0.05


def _raiz_real_mayor(coef) -> float:
    """La mayor raíz inversa REAL y positiva de 1 − c₁B − … − cₖBᵏ (0 si no hay)."""
    import numpy as np
    c = [float(x) for x in (coef if coef is not None else [])]
    if not c:
        return 0.0
    r = np.roots([1.0] + [-x for x in c])
    reales = [float(z.real) for z in r if abs(z.imag) < 1e-8 and z.real > 0]
    return max(reales, default=0.0)


def _aviso_aicc_persistente(specs, d: int) -> str:
    """El AICc como AVISO, no como columna — BUG-0239.

    En la batería ARIMA el AICc sólo gana a la similitud en los mixtos casi
    cancelados, y en los casos reales (Salamanca, Villaverde) su preferencia por
    un ARMA(1,1) con φ ≈ 0,95 anunciaba que el orden de integración estaba
    abierto. Eso es lo que se dice, y sólo eso: si el mejor de la lista por
    AICc es un mixto con una raíz AR real ≥ 0,9, o lleva una raíz MA real
    ≥ 0,9, y el otro lado no la cancela. No ordena nada.
    """
    import math
    fin = [sp for sp in specs if getattr(sp, "aicc", None) is not None
           and math.isfinite(sp.aicc) and getattr(sp, "coef", None) is not None]
    if len(fin) < 2:
        return ""
    best = min(fin, key=lambda sp: sp.aicc)
    phi, theta = best.coef[0], best.coef[1]
    r_ar, r_ma = _raiz_real_mayor(phi), _raiz_real_mayor(theta)
    nombre = f"ARIMA({best.p},{d},{best.q})" + (
        f"({best.P},{best.D},{best.Q})" if best.P or best.Q else "")
    pos = specs.index(best) + 1
    donde = "es el 1.º de la lista" if pos == 1 else f"es el {pos}.º de la lista"
    if (best.p > 0 and best.q > 0 and r_ar >= RAIZ_PERSISTENTE
            and r_ma <= r_ar - HOLGURA_CANCELACION):
        return (f"⚠ **Aviso del AICc** — prefiere {nombre} ({donde}), con una raíz "
                f"AR real de {r_ar:.2f} y una MA de {r_ma:.2f}: un mixto persistente, "
                f"con la raíz AR rozando la unidad. Es la señal de que el **orden de "
                f"integración puede estar abierto** (con φ → 1 falta una diferencia). "
                f"Contrástalo sobre "
                f"el modelo estimado con `formal_tests` (Shin-Fuller y los DCD), no "
                f"lo decidas por el AICc: el AICc no ordena esta lista.")
    if best.q > 0 and r_ma >= RAIZ_PERSISTENTE and r_ar <= r_ma - HOLGURA_CANCELACION:
        return (f"⚠ **Aviso del AICc** — prefiere {nombre} ({donde}), con una raíz "
                f"MA real de {r_ma:.2f}: con θ → 1 la diferencia puede **sobrar**, y el "
                f"orden de integración está abierto. Contrástalo sobre el modelo "
                f"estimado con `formal_tests` (el DCD de sobrediferenciación), no lo "
                f"decidas por el AICc: el AICc no ordena esta lista.")
    return ""


def describe_identification(ts, d: int, D: int, lam: float = 0.0,
                            npar: int = 0,
                            estacional: bool | None = None) -> Description:
    """Generate identification listing and suggest ARMA orders with per-candidate reasoning.

    `estacional` is node 3's decision when D=0 (BUG-0209): False = Decision A
    (no seasonality: no seasonal P/Q candidates, no harmonics subtracted, no
    harmonics advised); True = route B1; None = unknown (the old wording,
    which names both)."""
    import numpy as np
    # BUG-0209. Con D=0 y SIN estacionalidad (Decisión A) el listado proponía
    # (0,1,1)(0,0,1)₁₂ y compañía —y el primero por AICc era estacional— sobre
    # una serie de la que el nodo anterior acababa de decir que no tiene
    # estacionalidad; y le quitaba armónicos que el modelo no va a llevar. Lo
    # decidido en el nodo 3 acota aquí el espacio de búsqueda.
    _sin_est = (estacional is False and D == 0)
    _kw_est = dict(P_max=0, Q_max=0, n_harmonics=0) if _sin_est else {}
    # `incluir_dispersos=True` aquí y sólo aquí: la presentación es el único
    # sitio donde tiene sentido enseñarlos, y los enseña APARTE (BUG-0095).
    specs = suggest_orders(ts, d=d, D=D, lam=lam, top_n=5,
                           incluir_dispersos=True, **_kw_est)

    s = ts.name or "series"

    def _pattern_label(sp):
        """One-line interpretation of the ACF/PACF pattern for a ModelSpec."""
        if sp.p == 0 and sp.q == 0:
            return "sin estructura ARMA — ruido blanco tras diferenciación"
        if sp.p == 0 and sp.q >= 1:
            return (f"ACF se corta en lag {sp.q}, PACF decrece → "
                    f"proceso MA({sp.q}) puro")
        if sp.q == 0 and sp.p >= 1:
            return (f"PACF se corta en lag {sp.p}, ACF decrece → "
                    f"proceso AR({sp.p}) puro")
        return (f"ambas ACF/PACF decrecen sin corte claro → "
                f"proceso ARMA({sp.p},{sp.q}) mixto")

    lines = [
        f"## Identificación — {s}  (d={d}, D={D}, λ={lam})",
        "",
        "**Candidatos ARMA** (similitud ACF/PACF teórica vs empírica):",
    ]
    # BUG-0095: el RANKING lo forman los polinomios COMPLETOS. Los dispersos
    # —AR o MA con un solo coeficiente en el retardo k— van aparte, porque
    # imponen de entrada una restricción que la escuela reserva al análisis de
    # raíces a posteriori. No se eliminan: son plausibles, y a veces son la
    # respuesta. Se ofrecen como lo que son.
    _es_disperso = lambda x: bool(getattr(x, "sparse_ar_lag", 0)
                                  or getattr(x, "sparse_ma_lag", 0))
    completos = [x for x in specs if not _es_disperso(x)]
    dispersos = [x for x in specs if _es_disperso(x)]

    for i, sp in enumerate(completos, 1):
        marker = "→" if i == 1 else "  "
        label  = _pattern_label(sp)
        # BUG-0049. Un candidato DISPERSO --AR o MA con un solo coeficiente, en
        # el retardo k, y los anteriores en cero-- se enumeraba con la misma
        # etiqueta que el completo del mismo orden. Sobre ∇ln PGAS eso imprimía
        # `ARIMA(2,1,0)(0,0,0)_4` DOS VECES, con similitudes distintas (0.755 y
        # 0.733) y siendo modelos distintos: el disperso φ₂ solo, y el completo
        # φ₁ y φ₂. Y el disperso salía ANTES, de modo que quien pidiera «el AR(2)
        # de la lista» se llevaba el que no creía estar pidiendo.
        disperso = []
        if getattr(sp, "sparse_ar_lag", 0):
            disperso.append(f"AR sólo en B^{sp.sparse_ar_lag}")
        if getattr(sp, "sparse_ma_lag", 0):
            disperso.append(f"MA sólo en B^{sp.sparse_ma_lag}")
        sufijo = f"  [{', '.join(disperso)}]" if disperso else ""
        # BUG-0239: el ΔAICc sale de la lista. Junto a la similitud se leía
        # como un segundo criterio que la lista no sigue (BUG-0198, opción B),
        # y dentro del empate tampoco se sabía qué significaba. La lista marca
        # sólo quién está en la banda del empate; lo que el AICc aporta —un
        # mixto persistente— va abajo, como aviso.
        _fit = "  [empate]" if getattr(sp, "tied", False) else ""
        lines.append(
            f"{marker} {i}. ARIMA({sp.p},{sp.d},{sp.q})({sp.P},{sp.D},{sp.Q})_{sp.s}"
            f"{sufijo}  sim={sp.similarity:.3f}{_fit}  —  {label}"
        )

    altos = [sp for sp in completos if sp.p >= 4]
    if altos and _sin_est:
        # BUG-0209: con el F-HAC sin rechazar, «estacionalidad híbrida» es
        # justo lo que el nodo 3 descartó. La barra aislada se dice como lo que
        # es; qué frecuencia esconde lo cuentan sus raíces.
        lines += ["",
                  f"**AR de orden alto** (p = {', '.join(str(sp.p) for sp in altos)}): "
                  "se propone porque la FAP tiene una barra AISLADA en ese retardo. "
                  "El nodo 3 no detectó estacionalidad (Decisión A), así que no se "
                  "lee de entrada como estacionalidad: puede ser un ciclo o un resto "
                  "que el contraste no alcanza. Se propone el polinomio COMPLETO, sin "
                  "ceros impuestos: estímalo y factorízalo (`ar_factorization`) para "
                  "ver qué frecuencia esconde el factor; si cae en una frecuencia "
                  "estacional, el **MEG** dirá qué hacer con ella."]
    elif altos:
        # BUG-0194: an AR of high order is proposed as the COMPLETE polynomial
        # (no zeros imposed, BUG-0095); what it hides is read in its roots.
        lines += ["",
                  f"**AR de orden alto** (p = {', '.join(str(sp.p) for sp in altos)}): "
                  "se propone porque la FAP tiene una barra AISLADA en un submúltiplo "
                  "de la estacionalidad. Suele ser estacionalidad HÍBRIDA mal "
                  "representada en esa frecuencia, cuando sólo se ha especificado un AR "
                  "regular (en mensual, el retardo 6 es f=2 y el 4 es f=3). Se propone "
                  "el polinomio COMPLETO, sin ceros impuestos: estímalo, factorízalo "
                  "(`ar_factorization`) para ver la frecuencia del factor que esconde, "
                  "y deja que el **MEG** aclare la especificación de esa frecuencia."]

    if dispersos:
        lines += [
            "",
            "**Restricciones por confirmar — NO estimar de entrada.** Un «AR sólo "
            "en B^k» impone φ₁=…=φₖ₋₁=0 antes de estimar nada, y eso es una "
            "restricción de identificación, no un orden. La escuela estima el "
            "polinomio COMPLETO y descubre la estructura en las raíces después "
            "(`ar_factorization`).",
            "",
            "  Y el signo decide qué son: para (1 − θB²) en datos mensuales, "
            "θ<0 da raíces imaginarias puras en ω=π/2 —periodo 4, la frecuencia "
            "f=3— y θ>0 da dos raíces reales y ninguna frecuencia fija. La misma "
            "restricción es una cosa u otra según un coeficiente que aún no has "
            "estimado.",
            "",
        ]
        for sp in dispersos:
            d_ = []
            if getattr(sp, "sparse_ar_lag", 0):
                d_.append(f"AR sólo en B^{sp.sparse_ar_lag}")
            if getattr(sp, "sparse_ma_lag", 0):
                d_.append(f"MA sólo en B^{sp.sparse_ma_lag}")
            lines.append(
                f"  · ARIMA({sp.p},{sp.d},{sp.q})({sp.P},{sp.D},{sp.Q})_{sp.s}"
                f"  [{', '.join(d_)}]  sim={sp.similarity:.3f}")

    # Ambiguity — sobre el RANKING, no sobre los dispersos
    specs = completos or specs
    # BUG-0233: la ambigüedad es la BANDA DEL EMPATE del primer puesto (la de
    # `_nested_parsimony`, la de la ficha), no «los dos primeros de la lista».
    # La lista va por parsimonia dentro de bandas de 0,04 de similitud, así que
    # el 2.º puede salir de la banda SIGUIENTE: en Salamanca el aviso nombraba
    # (1,1,1) y (3,1,0) mientras la ficha comparaba (1,1,1), (1,1,2) y (2,1,1).
    banda = [sp for sp in specs if getattr(sp, "tied", False)]
    ambiguous = len(banda) >= 2
    top_gap = (max(sp.similarity for sp in banda) - min(sp.similarity for sp in banda)
               if ambiguous else
               abs(specs[0].similarity - specs[1].similarity) if len(specs) >= 2
               else 1.0)
    _nombre = lambda sp: (f"ARIMA({sp.p},{d},{sp.q})"
                          if int(getattr(ts, "freq", 1) or 1) <= 1 or _sin_est else
                          f"SARIMA({sp.p},{d},{sp.q})({sp.P},{D},{sp.Q})")
    _enum = lambda xs: (", ".join(xs[:-1]) + " y " + xs[-1]) if len(xs) > 1 else "".join(xs)

    if len(specs) >= 2:
        lines += ["", "*Orden de la lista: por parsimonia dentro de bandas de 0,04 de "
                  "similitud —en cada banda, menos parámetros primero y un modelo puro "
                  "antes que un mixto—; no por similitud ni por AICc. `[empate]`: en "
                  "la banda del primer puesto.*"]
    if ambiguous:
        lines += [
            "",
            f"⚠ **Decisión ambigua** — {_enum([_nombre(sp) for sp in banda])} quedan en "
            f"la banda del primer puesto (a menos de 0,04 de similitud; "
            f"diferencia máxima {top_gap:.3f}). El patrón ACF/PACF no los separa.",
            "  Recomendación: estimarlos y comparar AIC/BIC y calidad de residuos.",
        ]
    elif specs:
        lines += ["", "El patrón favorece el modelo 1: ningún otro candidato queda en "
                  "su banda de empate (0,04 de similitud)."]
    # BUG-0239: lo que el AICc aporta, como aviso y no como columna.
    _aviso_aicc = _aviso_aicc_persistente(specs, d)
    if _aviso_aicc:
        lines += ["", _aviso_aicc]

    # THE CARD OF IMPLIED DYNAMICS — the domain procedure (docs/DISENO-dominio-
    # en-los-ordenes.md, decided 2026-09-30): generated here, by itself, when
    # the identification leaves a GENUINE tie — the first place's band (within
    # 0.04 of similarity, BUG-0198) holds more than one candidate. The engine
    # computes; the choice is read against the expectations declared in the
    # `dominio` node before the candidates were seen.
    tied = [sp for sp in specs if getattr(sp, "tied", False) and getattr(sp, "coef", None)]
    card_text = ""
    if len(tied) >= 2:
        from art.dinamica import card as _card, forecast_gap, render
        tied = tied[:3]
        s_ = int(getattr(ts, "freq", 1) or 1)
        cards = [_card(f"({sp.p},{d},{sp.q})" + (f"({sp.P},{D},{sp.Q})" if s_ > 1 else ""),
                       *sp.coef, d=d, D=D, s=s_) for sp in tied]
        gap = None
        if getattr(tied[0], "series", None) is not None:
            try:
                gap = forecast_gap(tied[0].series, [sp.coef for sp in tied], d, D, s_)
            except Exception:
                gap = None
        card_text = render(cards, gap)
        lines += ["", "### Empate genuino — ficha de dinámica implícita", "",
                  "El patrón no separa estos candidatos (banda de 0,04 de similitud). "
                  "La ficha traduce cada uno a la dinámica que implica, con los "
                  "coeficientes ligeros de la identificación (orientativos; el MLE "
                  "los fija):", "", card_text, "",
                  "**Cómo se usa** (procedimiento del dominio): léela contra las "
                  "**expectativas declaradas en el nodo `dominio`** —persistencia, "
                  "ciclo, memoria finita, media o estacionalidad estocástica— y decide "
                  "con el formato fijo, registrando `criterio` en `guion_node`. Sólo "
                  "entre candidatos ADECUADOS: si uno falla la diagnosis, manda la "
                  "adecuación. Un MA emparejado con su diferencia cerca de 1 no se "
                  "decide aquí: vuelve al nodo d (o D) con esta ficha."]

    rec_p = specs[0].p if specs else 0
    rec_q = specs[0].q if specs else 1

    top_sp  = specs[0] if specs else None
    rec_P   = top_sp.P if top_sp else 0
    rec_Q   = top_sp.Q if top_sp else 0

    _freq = int(getattr(ts, "freq", 1) or 1)
    if _freq <= 1:
        # BUG-0196: annual data have no seasonal frequencies — no harmonics.
        seasonal_note = "Datos anuales: sin armónicos (n_harmonics=0, seasonal=False)."
    elif _sin_est:
        # BUG-0209: node 3's Decision A, said as such — no «add n_harmonics=5».
        seasonal_note = ("Decisión A del nodo 3 (sin estacionalidad): sin armónicos "
                         "(n_harmonics=0, seasonal=False).")
    elif D == 0 and estacional:
        seasonal_note = (
            "El nodo 3 detectó estacionalidad (ruta B1): añade armónicos cos/sin "
            f"(n_harmonics={max(_freq // 2 - 1, 0)}) en confirm_and_estimate.")
    elif D == 0:
        # BUG-0196: D=0 is both route B1 (harmonics) and Decision A (no
        # seasonality); this listing does not know which node 3 took.
        seasonal_note = (
            "Si el nodo 3 detectó estacionalidad (ruta B1), añade armónicos cos/sin "
            f"(n_harmonics={max(_freq // 2 - 1, 0)}) en confirm_and_estimate; si no "
            "(Decisión A), sin armónicos.")
    else:
        if rec_P > 0 or rec_Q > 0:
            seasonal_note = (
                f"D=1: sin armónicos. Usa P={rec_P}, Q={rec_Q} "
                f"(AR_s/MA_s) en confirm_and_estimate."
            )
        else:
            seasonal_note = "D=1: sin armónicos. Especifica P, Q en confirm_and_estimate."

    if ambiguous:
        # BUG-0233: los de la ficha, si la hay; si no, los de la banda.
        _emp = tied if len(tied) >= 2 else banda
        rec = (
            f"Decisión ambigua entre {_enum([_nombre(sp) for sp in _emp])}. "
            + ("Estima ambos" if len(_emp) == 2 else "Estímalos")
            + " y elige por AIC/BIC y diagnosis de residuos. "
            + seasonal_note
        )
    else:
        rec = (
            (f"Confirma ARIMA({rec_p},{d},{rec_q})" if _freq <= 1 or _sin_est else
             f"Confirma SARIMA({rec_p},{d},{rec_q})({rec_P},{D},{rec_Q})_{specs[0].s if specs else ''}")
            + " como punto de partida. "
            f"Revisa la figura ACF/PACF antes de estimar. "
            + seasonal_note
        )

    # ACF/PACF figure at the chosen (d, D) level, drawn by pyfug. pyfug
    # plot_combined operates on ser.data directly (no internal differencing), so
    # we apply the transform and differences here. The series keeps the
    # ORIGINAL start and the observations lost go in `timeout`, so the year
    # axis starts where fug C starts it (pyfug BUG-0006).
    b64_ident = None
    try:
        z     = boxcox_transform(np.array(ts.data), lam)
        w     = apply_differences(z, ts.freq, d, D)
        orig  = getattr(ts, "start", (1, 1))
        n_skip = d + D * ts.freq          # observations lost
        name_w = transform_label(lam, d, D, ts.freq, name=ts.name or "")
        pf     = _pyfug_ts(w, ts.freq, orig, name=name_w)
        # `npar`: 0 sobre una serie; los ARMA estimados cuando `ts` son los
        # RESIDUOS de un modelo (guided_identification con pre_path). Y los
        # retardos, la regla de fug C, no la de pyfug (BUG-0190).
        from fue.diagnostics import default_lags as _dl
        fig    = _pyfug_combined(pf, npar=int(npar), timeout=n_skip,
                                 tsnobs=len(w) + n_skip,
                                 nlags=_dl(len(w), ts.freq), title=name_w,
                                 percent=_en_porcentaje(lam, d, D))   # BUG-0219
        b64_ident = _fig_b64(fig)
        plt.close(fig)
    except Exception:
        b64_ident = None

    return Description(
        summary="\n".join(lines),
        figure_b64=b64_ident,
        recommendation=rec,
        data={
            "d": d, "D": D, "lam": lam,
            "ambiguous": ambiguous,
            "top_gap": top_gap,
            "estacional": estacional,       # decisión del nodo 3 (BUG-0209)
            "tie": [(sp.p, sp.q, sp.P, sp.Q) for sp in tied] if len(tied) >= 2 else [],
            "card": card_text,
            "suggestions": [
                {"p": sp.p, "q": sp.q, "P": sp.P, "Q": sp.Q,
                 "similarity": sp.similarity, "pattern": _pattern_label(sp)}
                for sp in specs
            ],
        },
    )


# ---------------------------------------------------------------------------
# Model equation (Bloque O)
# ---------------------------------------------------------------------------

def model_equation(ts, model, errores_tipicos: "bool | list" = True) -> str:
    """
    Render the estimated model as two polynomial-operator equations (Unicode).

    Two-equation form (B-J-T thesis notation):
      (1) Level:  [transform] yₜ = Dₜ + Nₜ
      (2) Noise:  ∇ᵈ∇ₛᴰ [φ(B)] [Nₜ − μ] = [θ(B)] aₜ

    Each estimated parameter shows SE aligned below it (\\est{}{} equivalent).
    Returns plain text ready for Claude Code chat (monospace rendering).

    `errores_tipicos=False` da los mismos coeficientes SIN la línea de errores
    típicos. Una LISTA son los errores típicos que hay que poner, en el orden de
    `model.params`: los del `.out` para las herramientas que sólo MIRAN un
    `.pre` y no pueden sacarlos de su covarianza (BUG-0090, BUG-0216).
    """
    import numpy as np
    from math import gcd
    from fue.forecast import _reconstruct_params

    # Estimated point values and standard errors, unpacked by the SINGLE canonical
    # unpacker (fue._reconstruct_params) — once for model.params, once for
    # model.std_errors — then laid out in the exact order the display consumes them.
    # So the (value, SE) rendered under each term is aligned by construction and never
    # depends on the flat-vector packing order matching the render order (the old
    # positional cursor desynced e.g. AR_f-before-MA, or omega/delta interleaving).
    # See ART_MCP_REVIEW.md §1.
    vals = _reconstruct_params(model, list(model.params))
    if isinstance(errores_tipicos, (list, tuple)):
        _se = [float(x) for x in errores_tipicos]
    elif errores_tipicos:
        _se = list(model.std_errors)
    else:
        _se = [0.0] * len(list(model.params))
    sers = _reconstruct_params(model, _se)

    def _flags(obj, attr, n):
        fl = getattr(obj, attr, None)
        return list(fl) if fl else [True] * n

    _seq = []   # (value, se) pairs in render order (interventions → AR/AR_f → MA/MA_f → mu)
    for j, itv in enumerate(model.interventions or []):
        om = list(itv.omega) if itv.omega else []
        for pos, fr in enumerate(_flags(itv, "omega_free", len(om))):
            if fr:
                _seq.append((vals[0][j][pos], sers[0][j][pos]))
        dl = list(itv.delta) if itv.delta else []
        for pos, fr in enumerate(_flags(itv, "delta_free", len(dl))):
            if fr:
                _seq.append((vals[1][j][pos], sers[1][j][pos]))

    def _push_factors(cv, cs, factors, free_lists):
        for i, fac in enumerate(factors or []):
            fl = free_lists[i] if free_lists and i < len(free_lists) else [True] * len(fac)
            for pos in range(len(fac)):
                if fl[pos]:
                    _seq.append((cv[i][pos], cs[i][pos]))

    _push_factors(vals[2], sers[2], model.ar,   model.ar_free)
    _push_factors(vals[3], sers[3], model.ar_s, model.ar_s_free)
    for i, ff in enumerate(model.ar_f or []):
        if ff.free:
            _seq.append((vals[6][i], sers[6][i]))
    _push_factors(vals[4], sers[4], model.ma,   model.ma_free)
    _push_factors(vals[5], sers[5], model.ma_s, model.ma_s_free)
    for i, ff in enumerate(model.ma_f or []):
        if ff.free:
            _seq.append((vals[7][i], sers[7][i]))
    if model.estimate_mu:
        _seq.append((vals[8], sers[8]))

    class _PI:
        def __init__(self):
            self.i = 0
        def pop(self):
            if self.i >= len(_seq):
                return 0.0, 0.0
            vse = _seq[self.i]
            self.i += 1
            return vse

    pi = _PI()

    freq    = ts.freq
    d       = model.d
    D       = model.D
    lam     = model.boxlam
    ts_name = (ts.name or "y").strip()
    # BUG-0253: los ω de las intervenciones, en las unidades de σ̂ₐ
    from art.interventions import escala_omega
    s_om    = escala_omega(model)

    # ── formatting helpers ────────────────────────────────────────────────

    def _fv(v: float) -> str:
        a = abs(v)
        if a == 0:
            return "0"
        if a < 0.001:
            return f"{v:.6f}"
        if a < 0.01:
            return f"{v:.5f}"
        if a < 0.1:
            return f"{v:.4f}"
        if a < 10:
            return f"{v:.4f}"
        return f"{v:.3f}"

    # BUG-0060. Un error típico que es la semilla del BFGS se imprimía con el
    # MISMO formato que uno válido, y el aviso iba debajo del bloque. Sobre
    # ITCER_m00mu eso publicaba μ=−0.7202 (0.1552) → t=−4.64, cuando el honesto
    # (σ̂ₐ/√n = 0.2966) da t=−2.43: de abrumador a justo significativo, que es la
    # diferencia entre incluir la media y no incluirla.
    #
    # Se marcan por VALOR, no por índice: la semilla es √(2/n) y los índices de
    # `degenerate_variance_indices` van sobre el vector plano, cuyo orden no es
    # el de render (el propio módulo avisa de ese desajuste).
    try:
        from art.diagnosis import seed_contaminated_se
        _r_eq = getattr(model, "_result", None)
        # BUG-0124: las MISMAS que cuenta el aviso (exactas, casi y rotadas,
        # BUG-0151), por valor; vacía con fdhess (fue/BUG-0015).
        _se_semilla = seed_contaminated_se(_r_eq)
    except Exception:
        _se_semilla = []
    _hay_semilla = [False]

    def _es_semilla(se: float) -> bool:
        if not _se_semilla or not se:
            return False
        return any(abs(abs(se) - v) <= 1e-6 * max(v, 1e-12) for v in _se_semilla)

    def _fse(se: float) -> str:
        a = abs(se)
        if a == 0:
            return ""
        if _es_semilla(se):
            _hay_semilla[0] = True
            return f"(✗{se:.4f})"
        if a < 0.001:
            return f"({se:.6f})"
        if a < 0.01:
            return f"({se:.5f})"
        if a < 0.1:
            return f"({se:.4f})"
        return f"({se:.4f})"

    def _sign_det(v: float) -> str:
        """Signo de un término determinista SUELTO: el crudo del coeficiente.

        Vale para ω₀, para una intervención de un solo coeficiente y para los
        armónicos: todos entran en la parte determinista tal cual.

        NO vale para ω₁, ω₂… — ver `_sign_omega_lag` (BUG-0066).
        """
        return "+" if v >= 0 else "−"

    def _sign_omega_lag(v: float) -> str:
        """Signo de ω en un retardo ≥ 1: el motor los RESTA (BUG-0066).

        `fue` calcula la respuesta como `nu[j] = Σ δ_i·nu[j−i] − ω[j]`
        (`calcnu()` en `fue_api.c`), o sea ω₀ − ω₁B − ω₂B² − … — la misma
        convención que usa para AR y MA. Imprimir el signo crudo invierte el
        término B.

        Medido sobre el ITCER de la réplica, ω = [−8.9851, +8.9352]:

            display crudo   (−8.9851 + 8.9352·B)   → parece que se cancelan
            respuesta real  ν = [−8.9851, −8.9352] → **se suman**, v(1) = −17.92

        La diferencia no es cosmética: el display sugería un efecto neto de
        −0.05 y el real es −17.92, con la lectura económica invertida
        (reversión frente a un segundo escalón en la misma dirección).
        """
        return "−" if v >= 0 else "+"

    def _sign_arma(v: float) -> str:
        """Sign for ARMA terms: fue stores value to subtract, so positive→−, negative→+."""
        return "−" if v >= 0 else "+"

    def _sup(n: int) -> str:
        sup_map = str.maketrans("0123456789", "⁰¹²³⁴⁵⁶⁷⁸⁹")
        return str(n).translate(sup_map)

    def _sub(n: int) -> str:
        sub_map = str.maketrans("0123456789", "₀₁₂₃₄₅₆₇₈₉")
        return str(n).translate(sub_map)

    def _harm_label(ttype: str, harmonic: float) -> str:
        h = int(round(harmonic))
        if ttype == "alter":
            return "(−1)ᵗ"
        half = freq // 2
        g    = gcd(h, half)
        num, den = h // g, half // g
        if den == 1:
            frac = "π" if num == 1 else f"{num}π"
        else:
            frac = f"π/{den}" if num == 1 else f"{num}π/{den}"
        fn = "cos" if ttype == "cos" else "sin"
        return f"{fn}({frac}·t)"

    def _diff_str() -> str:
        parts = []
        if d == 1:
            parts.append("∇")
        elif d > 1:
            parts.append(f"∇{_sup(d)}")
        if D == 1:
            parts.append(f"∇{_sub(freq)}")
        elif D > 1:
            parts.append(f"∇{_sub(freq)}{_sup(D)}")
        return "".join(parts)

    def _transform_label() -> str:
        if lam == 0.0:
            return f"ln {ts_name}ₜ"
        if lam == 0.5:
            return f"√{ts_name}ₜ"
        if lam == 1.0:
            return f"{ts_name}ₜ"
        return f"{ts_name}ₜ^(λ={lam:.2f})"

    def _obs_to_date(at_0based: int) -> str:
        start  = list(ts.start)
        by, bp = start[0], (start[1] if freq > 1 else 1)
        off    = bp - 1 + at_0based
        p, y   = off % freq + 1, by + off // freq
        if freq == 1:
            return str(y)
        if freq == 4:
            return f"Q{p}/{y}"
        return f"{p}/{y}"

    # ── Two-line polynomial builder ───────────────────────────────────────
    # Builds two parallel strings: value line + SE line
    # SE values are placed starting at the column where the coefficient digit begins

    class _TwoLine:
        def __init__(self):
            self.v = []   # chars for value line
            self.s = []   # chars for SE line (may be longer than v)

        def add(self, text: str, se: str = "", align_dot: bool = False):
            """
            Append text to value line.
            If se given, write it into se line. By default it starts at the
            column where this text begins; with align_dot=True the SE is shifted
            so its decimal point sits directly under the coefficient's decimal
            point (both value and se must contain a '.').
            """
            col = len(self.v)   # current position in value line
            self.v += list(text)
            # Ensure s has at least col+len(text) spaces
            while len(self.s) < col + len(text):
                self.s.append(" ")
            if se:
                se_col = col
                if align_dot and "." in text and "." in se:
                    se_col = col + text.index(".") - se.index(".")
                    if se_col < 0:
                        se_col = 0
                for i, c in enumerate(se):
                    pos = se_col + i
                    while pos >= len(self.s):
                        self.s.append(" ")
                    self.s[pos] = c

        def val(self) -> str:
            return "".join(self.v).rstrip()

        def se_line(self) -> str:
            s = "".join(self.s).rstrip()
            return s if s.strip() else ""

    def _fmt_poly(factor, freel, lag_mult: int = 1) -> tuple[str, str]:
        """
        Format one polynomial factor (1 ± v₁·B ± v₂·B² ...).
        ARMA sign convention: positive stored value → subtract (−).
        Returns (val_line, se_line).
        """
        tl = _TwoLine()
        tl.add("(1")
        for lag_idx, (v0, free) in enumerate(zip(factor, freel)):
            lag  = (lag_idx + 1) * lag_mult
            bpow = "·B" if lag == 1 else f"·B{_sup(lag)}"
            if free:
                v, se = pi.pop()
            else:
                # Un coeficiente FIJO a cero no es un término del modelo: es
                # un hueco (un retardo saltado) o el relleno que se escribe
                # para un ARMA(0,0). Imprimirlo daba «(1 − 0·B)» (BUG-0216).
                if abs(float(v0)) < 1e-12:
                    continue
                v, se = v0, 0.0
            sign  = _sign_arma(v)
            v_str = _fv(abs(v))
            tl.add(f" {sign} ")          # " − " separator (no SE)
            tl.add(v_str, _fse(se), align_dot=True)  # coef + SE (dots aligned)
            tl.add(bpow)                 # B^k (no SE)
        tl.add(")")
        return tl.val(), tl.se_line()

    # ── Part 1: Deterministic component Dₜ ───────────────────────────────

    harm_rows: list[tuple[str, str]] = []   # harmonics (cos/sin/alter)
    itv_rows:  list[tuple[str, str]] = []   # interventions (step/pulse/...)

    # Collect harmonics to pair cos+sin on one row
    harm_buf: dict[int, dict] = {}   # h_idx → {type: (v, se, free)}

    for itv in (model.interventions or []):
        t    = itv.type
        om   = list(itv.omega)     if itv.omega     else []
        om_f = (list(itv.omega_free)
                if (hasattr(itv, "omega_free") and itv.omega_free)
                else [True] * len(om))
        h    = int(round(getattr(itv, "harmonic", 1)))

        if t in ("cos", "sin", "alter"):
            if om_f[0]:
                v, se = pi.pop()
            else:
                v, se = (om[0] if om else 0.0), 0.0
            v, se = v / s_om, se / s_om                         # BUG-0258
            harm_buf.setdefault(h, {})[t] = (v, se, om_f[0])

        elif t in ("easter", "trend"):
            # REGRESOR DE CALENDARIO. No tiene fecha —no es un suceso, es una
            # variable definida sobre toda la muestra— así que no lleva
            # `ξₜ^{tipo,fecha}` sino su propio símbolo.
            etiqueta = {"easter": "ξₜ^{Easter}", "trend": "ξₜ^{t}"}[t]
            tl = _TwoLine()
            for i, (v0, free) in enumerate(zip(om, om_f)):
                v, se = (pi.pop() if free else (v0, 0.0))
                v, se = v / s_om, se / s_om                     # BUG-0258
                tl.add(f"  {_sign_det(v)} " if i == 0
                       else f"  {_sign_omega_lag(v)} ")
                tl.add(_fv(abs(v)), _fse(se) if free else "", align_dot=True)
                if i:
                    tl.add("·B" if i == 1 else f"·B{_sup(i)}")
            tl.add(f" {etiqueta}")
            itv_rows.append((tl.val(), tl.se_line()))

        elif t in ("step", "pulse", "impulse", "ramp", "compimp"):
            date_str = _obs_to_date(itv.at)
            xi_sup   = {"step": "S", "pulse": "I", "impulse": "I",
                        "ramp": "R", "compimp": "CI"}.get(t, "?")
            xi_str   = f"ξₜ^{{{xi_sup},{date_str}}}"

            dlt   = list(itv.delta) if itv.delta else []
            dlt_f = (list(itv.delta_free)
                     if (hasattr(itv, "delta_free") and itv.delta_free)
                     else [True] * len(dlt))

            if len(om) == 1:
                v, se = (pi.pop() if om_f[0] else (om[0], 0.0))
                v, se = v / s_om, se / s_om                     # BUG-0253
                tl = _TwoLine()
                tl.add(f"  {_sign_det(v)} ")
                tl.add(_fv(abs(v)), _fse(se) if om_f[0] else "", align_dot=True)
                if dlt:
                    # Transfer function: ω / δ(B) · ξₜ
                    # _fmt_poly advances pi past the delta params (keeping alignment)
                    den_val, den_se = _fmt_poly(dlt, dlt_f)
                    tl.add(" / ")
                    tl.add(den_val, den_se)
                tl.add(f" {xi_str}")
                itv_rows.append((tl.val(), tl.se_line()))
            else:
                tl = _TwoLine()
                tl.add("  + (")
                for i, (v0, free) in enumerate(zip(om, om_f)):
                    v, se = (pi.pop() if free else (v0, 0.0))
                    v, se = v / s_om, se / s_om                 # BUG-0253
                    if i == 0:
                        tl.add(_fv(v), _fse(se) if free else "", align_dot=True)
                    else:
                        bpow = "·B" if i == 1 else f"·B{_sup(i)}"
                        tl.add(f"  {_sign_omega_lag(v)} ")   # BUG-0066
                        tl.add(_fv(abs(v)), _fse(se) if free else "", align_dot=True)
                        tl.add(bpow)
                if dlt:
                    den_val, den_se = _fmt_poly(dlt, dlt_f)
                    tl.add(") / ")
                    tl.add(den_val, den_se)
                    tl.add(f" {xi_str}")
                else:
                    tl.add(f") {xi_str}")
                itv_rows.append((tl.val(), tl.se_line()))

        else:
            # CUALQUIER OTRO TIPO, incluidos los que aún no existen. Sin esta
            # rama su ω se queda en `_seq` sin consumir y **todo lo que viene
            # después se desplaza una posición**, arrastrando además el error
            # típico del anterior: cada coeficiente sale con la etiqueta del
            # siguiente. No es que falte un término, es que el modelo mostrado
            # no existe (BUG-0097). Consumir siempre, aunque el nombre no se
            # conozca, es lo que impide que vuelva a ocurrir.
            tl = _TwoLine()
            for i, (v0, free) in enumerate(zip(om, om_f)):
                v, se = (pi.pop() if free else (v0, 0.0))
                v, se = v / s_om, se / s_om                     # BUG-0258
                tl.add(f"  {_sign_det(v)} " if i == 0
                       else f"  {_sign_omega_lag(v)} ")
                tl.add(_fv(abs(v)), _fse(se) if free else "", align_dot=True)
                if i:
                    tl.add("·B" if i == 1 else f"·B{_sup(i)}")
            tl.add(f" ξₜ^{{{t}}}")
            itv_rows.append((tl.val(), tl.se_line()))

    # Flush harmonics in sorted order (pairs cos+sin on one line)
    for h_idx in sorted(harm_buf.keys()):
        grp = harm_buf[h_idx]
        tl  = _TwoLine()
        first = True
        for ttype in ("cos", "sin", "alter"):
            if ttype not in grp:
                continue
            v, se, free = grp[ttype]
            label = _harm_label(ttype, h_idx)
            if not first:
                tl.add("   ")
            tl.add(f"  {_sign_det(v)} ")
            tl.add(_fv(abs(v)), _fse(se) if free else "", align_dot=True)
            tl.add(f" {label}")
            first = False
        harm_rows.append((tl.val(), tl.se_line()))

    # Order: harmonics first (matching .inp order), then interventions
    det_rows = harm_rows + itv_rows

    # ── Part 2: Noise model ───────────────────────────────────────────────

    left_blocks:  list[tuple[str, str]] = []
    right_blocks: list[tuple[str, str]] = []

    def _add_arma_blocks(target, factors, free_lists, lag_mult=1):
        if not factors:
            return
        frees = (free_lists if free_lists is not None
                 else [[True] * len(f) for f in factors])
        for factor, freel in zip(factors, frees):
            # Un factor sin ningún término —todo fijo a cero, el relleno del
            # `.inp` de un (0,d,0)— es el operador 1: se omite (BUG-0216).
            if not any(fr or abs(float(v)) >= 1e-12 for v, fr in zip(factor, freel)):
                continue
            target.append(_fmt_poly(factor, freel, lag_mult))

    def _add_fixed_freq(target, ff_list):
        """AR_f / MA_f fixed-frequency quadratic factors. A fitted model already
        stores the invertible MA_f root (normalize_ma_invertibility in fue.Model.fit),
        so the shown coef is invertible without a report-time flip."""
        for ff in (ff_list or []):
            f_idx   = int(round(ff.freq))
            tc_val, tc_lbl = _two_cos(f_idx, freq)

            # Format the B term:  " − √3·B" or " + √3·B" (when tc<0) or "" (when tc≈0)
            if abs(tc_val) < 1e-9:
                b_term = ""                          # f=3 monthly: (1 + coef·B²)
            elif tc_val > 0:
                lbl_b  = "B" if tc_lbl == "1" else f"{tc_lbl}·B"
                b_term = f" − {lbl_b}"              # f=1,2: (1 − √3·B + ...)
            else:
                lbl_b  = "B" if tc_lbl == "1" else f"{tc_lbl}·B"
                b_term = f" + {lbl_b}"              # f=4,5: (1 + B + ...)

            # EL COEFICIENTE DE B NO ES 2·cos: ES 2·cos·√(−φ₂) (BUG-0104).
            #
            # Un factor de frecuencia fija es (1 − φ₁B − φ₂B²) con **φ₂ estimado
            # y φ₁ DERIVADO**: φ₁ = 2·cos(2πf/s)·√(−φ₂). El render ponía sólo el
            # 2·cos —que en s=12 vale 1 para f=2 y f=4— y se comía el √(−φ₂), de
            # modo que imprimía el término en B como si su coeficiente fuese 1.
            #
            # Medido en UEM_HCPI m04:
            #     se publicaba   (1 + B + 0.5267·B²)_f=4
            #     el .out dice   φ₁ = −0.725732
            #     o sea          (1 + 0.7257·B + 0.5267·B²)
            #
            # La ecuación es la presentación autoritativa: publicar un
            # coeficiente que no es el estimado es la misma falta que BUG-0097.
            # φ₁ va SIN error típico porque no se estima: se deriva.
            def _b_derivado(c_abs):
                """El término en B con su coeficiente real."""
                if abs(tc_val) < 1e-9:
                    return ""                      # f=3 en s=12: no hay término
                phi1 = abs(tc_val) * (c_abs ** 0.5)
                signo = "−" if tc_val > 0 else "+"
                if abs(phi1 - 1.0) < 5e-5:
                    return f" {signo} B"
                return f" {signo} {_fv(phi1)}·B"

            if ff.free:
                v, se = pi.pop()
                b_real = _b_derivado(abs(v))
                c_str = f"{_fv(abs(v))}·B²"
                f_v   = f"(1{b_real} + {c_str})_f={f_idx}"
                se_offset = len(f"(1{b_real} + ")
                f_s   = " " * se_offset + _fse(se)
            else:
                v_c   = float(getattr(ff, "coef", 1.0))
                b_real = _b_derivado(abs(v_c))
                c_str = "B²" if abs(abs(v_c) - 1.0) < 0.001 else f"{_fv(abs(v_c))}·B²"
                f_v   = f"(1{b_real} + {c_str})_f={f_idx}"
                f_s   = ""
            target.append((f_v, f_s))

    def _add_ifadf_blocks(target, ifadf_list):
        """Add fixed individual factors of ∇_freq (ifadf) to LHS. All fixed, no SE."""
        if not ifadf_list:
            return
        nyquist = freq // 2
        for i, flag in enumerate(ifadf_list):
            if not flag:
                continue
            if i == 0:
                target.append(("(1 − B)", ""))
            elif i == nyquist:
                target.append((f"(1 + B)_f={i}", ""))
            else:
                tc_val, tc_lbl = _two_cos(i, freq)
                if abs(tc_val) < 1e-9:
                    target.append((f"(1 + B²)_f={i}", ""))
                elif tc_val > 0:
                    lbl_b = "B" if tc_lbl == "1" else f"{tc_lbl}·B"
                    target.append((f"(1 − {lbl_b} + B²)_f={i}", ""))
                else:
                    lbl_b = "B" if tc_lbl == "1" else f"{tc_lbl}·B"
                    target.append((f"(1 + {lbl_b} + B²)_f={i}", ""))

    _add_arma_blocks(left_blocks,  model.ar or [],  model.ar_free)
    if model.ar_s:
        ar_sf = model.ar_s_free if hasattr(model, "ar_s_free") else None
        _add_arma_blocks(left_blocks, model.ar_s, ar_sf, lag_mult=freq)
    _add_fixed_freq(left_blocks, model.ar_f)

    # Los factores `ifadf` NO van a `left_blocks` (BUG-0012). Son DIFERENCIACIÓN,
    # igual que ∇ y ∇_s, así que van dentro del paréntesis de μ: μ es la media de
    # la variable COMPLETAMENTE diferenciada. Fuera del paréntesis la ecuación
    # impresa dice A_f(B)·(∇Nₜ − μ), cuya media es A_f(1)·(m − μ) ≠ 0 — es decir,
    # no es el modelo que se ajustó.
    ifadf_blocks: list[tuple[str, str]] = []
    if getattr(model, "ifadf", None):
        _add_ifadf_blocks(ifadf_blocks, model.ifadf)
    ifadf_s = "".join(f"{v} " for v, _ in ifadf_blocks)

    _add_arma_blocks(right_blocks, model.ma or [],  model.ma_free)
    if model.ma_s:
        ma_sf = model.ma_s_free if hasattr(model, "ma_s_free") else None
        _add_arma_blocks(right_blocks, model.ma_s, ma_sf, lag_mult=freq)
    _add_fixed_freq(right_blocks, model.ma_f)

    # ── mu: show value on eq line, SE below (like other params) ──────────
    mu_val_str = ""
    mu_se_str  = ""
    mu_sign    = ""
    if model.estimate_mu:
        v_mu, se_mu = pi.pop()
        v_mu, se_mu = v_mu / s_om, se_mu / s_om                 # BUG-0258
        mu_sign    = "−" if v_mu >= 0 else "+"
        mu_val_str = _fv(abs(v_mu))
        mu_se_str  = _fse(se_mu)

    diff_s  = _diff_str()
    has_ar  = bool(left_blocks)

    # ∇ is placed INSIDE the Nₜ term so that μ is the mean of the
    # differenced process (∇Nₜ), not of the non-stationary level Nₜ.
    # Correct form: (1−φB)(∇Nₜ − μ) = aₜ
    #
    # The `ifadf` factors go in the same place and for the same reason: they are
    # part of the differencing, so μ is the mean of what is left after ALL of it.
    # Written outside, `A_f(B)(∇Nₜ − μ)` has mean `A_f(1)(m − μ)`, which for the
    # f=4 case of BUG-0012 is 3·(0.1545 − 0.4642) = −0.93, not zero.
    #
    # Order: the ifadf factors are printed before ∇, so the seasonal operator
    # reads outermost. They all commute — they are polynomials in B — so this is
    # a presentation choice, fixed here so the regression can assert it.
    nt_core = f"{ifadf_s}{diff_s}Nₜ" if (diff_s or ifadf_s) else "Nₜ"
    if mu_val_str:
        nt_label   = f"({nt_core} {mu_sign} {mu_val_str})"
        mu_pfx_len = len(f"({nt_core} {mu_sign} ")
    elif has_ar:
        nt_label   = f"({nt_core})"
        mu_pfx_len = 0
    else:
        nt_label   = nt_core
        mu_pfx_len = 0

    # Each item is (val_str, se_str) where se_str is pre-padded relative to
    # the block's own start. Align the SE decimal point under the μ decimal point.
    if mu_se_str and mu_pfx_len:
        _dot_shift = ((mu_val_str.index(".") - mu_se_str.index("."))
                      if ("." in mu_val_str and "." in mu_se_str) else 0)
        nt_se = " " * max(0, mu_pfx_len + _dot_shift) + mu_se_str
    else:
        nt_se = ""
    lhs_items = []
    lhs_items.extend(left_blocks)
    lhs_items.append((nt_label, nt_se))

    rhs_items = list(right_blocks) + [("aₜ", "")]

    # ── Noise equation: line-wrap if needed, align continuations at "=" ──
    indent_noise = "  (2)  "
    lhs_str      = " ".join(v for v, _ in lhs_items)
    lhs_only     = f"{indent_noise}{lhs_str}"
    LINE_WRAP    = 72

    # When the LHS itself is too wide, put "= " on a new line rather than
    # extending cont_prefix to an unusable length.
    if len(lhs_only) + 3 <= LINE_WRAP:
        first_prefix = lhs_only + " = "
        cont_prefix  = " " * len(first_prefix)
        separate_lhs = False
    else:
        rhs_eq_prefix = " " * (len(indent_noise) + 4) + "= "
        cont_prefix   = " " * len(rhs_eq_prefix)
        separate_lhs  = True

    def _make_rhs_groups(start_len: int) -> list:
        groups: list = []
        cur_group: list = []
        cur_len = start_len
        for item in rhs_items:
            extra = (1 if cur_group else 0) + len(item[0])
            if cur_group and cur_len + extra > LINE_WRAP:
                groups.append(cur_group)
                cur_group = [item]
                cur_len = len(cont_prefix) + len(item[0])
            else:
                cur_group.append(item)
                cur_len += extra
        if cur_group:
            groups.append(cur_group)
        return groups

    single_rhs_len = sum(
        (1 if i > 0 else 0) + len(v) for i, (v, _) in enumerate(rhs_items)
    )

    if not separate_lhs and len(first_prefix) + single_rhs_len <= LINE_WRAP:
        rhs_groups = [rhs_items]
    elif separate_lhs:
        rhs_groups = _make_rhs_groups(len(rhs_eq_prefix))
    else:
        rhs_groups = _make_rhs_groups(len(first_prefix))

    noise_vis_lines: list[tuple[str, str]] = []
    if separate_lhs:
        # LHS on its own line (no SE — ifadf factors are all fixed)
        tl = _TwoLine()
        tl.add(indent_noise)
        for i, (v, s) in enumerate(lhs_items):
            if i > 0:
                tl.add(" ")
            tl.add(v, s)
        noise_vis_lines.append((tl.val(), tl.se_line()))
        # RHS lines, starting with "    = "
        for g_idx, group in enumerate(rhs_groups):
            tl = _TwoLine()
            tl.add(rhs_eq_prefix if g_idx == 0 else cont_prefix)
            for i, (v, s) in enumerate(group):
                if i > 0:
                    tl.add(" ")
                tl.add(v, s)
            noise_vis_lines.append((tl.val(), tl.se_line()))
    else:
        for g_idx, group in enumerate(rhs_groups):
            tl = _TwoLine()
            if g_idx == 0:
                tl.add(indent_noise)
                for i, (v, s) in enumerate(lhs_items):
                    if i > 0:
                        tl.add(" ")
                    tl.add(v, s)
                tl.add(" = ")
            else:
                tl.add(cont_prefix)
            for i, (v, s) in enumerate(group):
                if i > 0:
                    tl.add(" ")
                tl.add(v, s)
            noise_vis_lines.append((tl.val(), tl.se_line()))

    # Stats
    stat_line = ""
    try:
        sigma_raw = float(np.std(model.residuals.data))
        loglik    = float(model.loglik)
        aic_val   = float(model.aic)
        bic_val   = float(model.bic)
        refactor  = float(getattr(model, "refactor", 1.0))

        # fue escala los residuos por `refactor` antes de estimar. Qué SIGNIFICA
        # ese residuo escalado depende de λ, y ahí estaba BUG-0033:
        #
        #   λ=0 y refactor=100 → el residuo es ∇ln(y)·100, que ES un porcentaje.
        #   λ=1 y refactor=100 → el residuo es ∇y·100, que son las UNIDADES de la
        #                        serie multiplicadas por cien. Ni es un porcentaje
        #                        ni está en la escala de nadie.
        #
        # La regla miraba sólo `refactor` y ponía el `%` en los dos casos. En un
        # modelo en niveles eso publica un número 100× inflado con una etiqueta
        # que miente: PGAS de la réplica salía con «σ̂ₐ = 2273.6533%» cuando la
        # innovación es de 22.87 USD/t — un 7.8% de la media de la serie, casi
        # exactamente lo mismo que el modelo en logs (7.87%). El defecto hacía
        # parecer que dos modelos con la misma innovación diferían en dos órdenes
        # de magnitud, y eso invalida cualquier comparación entre carriles.
        # BUG-0258: la regla es de `fue.scale`, no de la magnitud del factor
        # (`refactor >= 10`, `sigma_raw < 0.5` daban 0.1106% y 11.06% para una
        # innovación del 1.1 % con factores 10 y 1000).
        from fue.scale import display_scale
        _ds = display_scale(lam, refactor)
        sigma_disp = (f"{sigma_raw * _ds.k:.4f}%" if _ds.percent
                      else f"{sigma_raw * _ds.k:.5f}")

        stat_line = (f"  σ̂ₐ = {sigma_disp}"
                     f"   |   ℓ = {loglik:.2f}"
                     f"   |   AIC = {aic_val:.2f}"
                     f"   |   BIC = {bic_val:.2f}")
    except Exception:
        pass

    # ── Assemble ──────────────────────────────────────────────────────────
    freq_labels = {1: "anual", 4: "trimestral", 12: "mensual"}
    freq_lbl    = freq_labels.get(freq, f"freq={freq}")
    sep = "─" * 64

    # Title uses the MODEL name (file stem, e.g. IPC_ES_m00) so the equation and
    # its residual graph "A.<model>" share the same identifier; the equation body
    # keeps the series name as the variable (e.g. "ln IPC_ESₜ").
    mname = getattr(model, "_inp_stem", None) or ts_name

    lines = [
        sep,
        f"  MODELO ESTIMADO: {mname}   (n={ts.nobs}, {freq_lbl})",
        sep,
        "",
        f"  (1)  {_transform_label()} = Dₜ + Nₜ",
        "",
        "  Dₜ:",
    ]
    for val_row, se_row in det_rows:
        lines.append(val_row)
        if se_row:
            lines.append(se_row)

    lines.append("")
    for val_line, se_line in noise_vis_lines:
        lines.append(val_line)
        if se_line:
            lines.append(se_line)

    # ── EL CUADRE DEL CURSOR ──────────────────────────────────────────────
    # La ecuación es la presentación AUTORITATIVA del modelo: el analista lee
    # esto y no el `.out`. Se construye consumiendo `_seq` —los parámetros en
    # orden de render— con un cursor, y si alguna rama no consume lo suyo, el
    # resto sale corrido: cada coeficiente con el valor y el error típico del
    # siguiente. Bien formateado, plausible y falso.
    #
    # Las ramas de arriba cierran los tipos que hoy existen. Esto cierra los que
    # no: si el cursor no ha agotado la secuencia, el desajuste se DICE en vez
    # de imprimirse disfrazado de modelo. Un aviso feo es infinitamente mejor
    # que una ecuación limpia que miente (BUG-0097).
    if pi.i != len(_seq):
        lines += ["", f"  ⚠ **LA ECUACIÓN DE ARRIBA NO CUADRA** — se han "
                      f"colocado {pi.i} de {len(_seq)} parámetros estimados.",
                  "     Los coeficientes mostrados pueden estar desplazados y "
                  "llevar el error típico",
                  "     de otro. **No los leas**: el `.out` es la constancia "
                  "fiel (`get_out_report`).",
                  "     Causa: algún término determinista no tiene rama de "
                  "render (art/bugs/BUG-0097)."]

    lines += ["", stat_line]
    lines += aviso_de_escala(model)

    # BUG-0062. Un operador cuyas raíces caen DENTRO del círculo unidad invalida
    # la lectura del modelo --un AR así no es estacionario, un MA así no es
    # invertible-- y se presentaba como cualquier otro resultado. `fue` declara
    # «Check for invertibility: constrained search» en la cabecera del `.out` y
    # aun así devolvió Θ₄ = −2.0989 tras 45 iteraciones. Sólo la diagnosis rota
    # lo delataba, y eso es enterarse por el síntoma equivocado.
    try:
        from art.diagnosis import admissibility_problems as _adm
        _probs = _adm(model)
    except Exception:
        _probs = []
    if _probs:
        dentro = [x for x in _probs if x[2] == "dentro"]
        frontera = [x for x in _probs if x[2] == "frontera"]
        lines.append("")
        if dentro:
            lines.append("  ⚠ OPERADOR NO ADMISIBLE — raíz DENTRO del círculo unidad:")
            for etq, mod, _ in dentro:
                que = ("no estacionario" if etq.startswith("AR") else "NO INVERTIBLE")
                lines.append(f"      {etq}: |raíz| = {mod:.4f} < 1  →  {que}")
            lines.append("      El modelo no se puede leer así: reformula el "
                         "operador. Un MA no invertible")
            lines.append("      no tiene representación AR(∞), y su previsión "
                         "depende del pasado infinito.")
        if frontera:
            lines.append("  ⚠ OPERADOR EN LA FRONTERA — raíz de módulo 1:")
            for etq, mod, _ in frontera:
                lines.append(f"      {etq}: |raíz| = {mod:.4f}")
            if any(e.startswith("MA") for e, _, _ in frontera) and d >= 1:
                lines.append("      Un MA con raíz unitaria y d≥1 CANCELA la "
                             "diferencia: es la firma de la")
                lines.append("      SOBREDIFERENCIACIÓN. Contrástalo con "
                             "`formal_tests` antes de mover `d`.")
            else:
                lines.append("      En la frontera el modelo es límite: los "
                             "errores típicos no son leíbles ahí.")

    # BUG-0060: la leyenda del marcador y, cuando es calculable, el error típico
    # HONESTO — todo dentro del cerco, que es lo que el analista lee.
    if _hay_semilla[0]:
        try:
            from art.diagnosis import bfgs_seed_var as _seedv
            _sv = _seedv(getattr(model, "_result", None))
            _semtxt = f" (√(2/n) = {_sv ** 0.5:.4f})" if _sv else ""
        except Exception:
            _semtxt = ""
        nota = ["", "  ✗ = error típico NO VÁLIDO: lleva la semilla del BFGS"
                    f"{_semtxt} — exacta, casi exacta o en una dirección rotada —, "
                    "no el hessiano. No calcules t con él."]
        # Con μ libre y NINGÚN parámetro ARMA libre, la media es la media
        # muestral y su error típico exacto es σ̂ₐ/√n (BUG-0027).
        try:
            import numpy as _np
            from math import sqrt as _sqrt
            def _libres(fac, fl):
                if not fac:
                    return 0
                return len(fac[0]) if not fl else sum(1 for x in fl[0] if x)
            n_arma = (_libres(model.ar, getattr(model, "ar_free", None))
                      + _libres(model.ma, getattr(model, "ma_free", None))
                      + _libres(model.ar_s, getattr(model, "ar_s_free", None))
                      + _libres(model.ma_s, getattr(model, "ma_s_free", None)))
            r = getattr(model, "_result", None)
            if (getattr(model, "estimate_mu", False) and n_arma == 0
                    and r is not None and getattr(r, "sigma2", 0) > 0):
                nr = len(_np.asarray(r.residuals, dtype=float))
                se_mu = _sqrt(r.sigma2) / _sqrt(nr)
                mu_v = float(_reconstruct_params(model, list(model.params))[8])
                se_pub = float(_np.asarray(r.std_errors, dtype=float).ravel()[-1])
                nota.append(
                    f"  → μ sin ARMA libre: el error típico correcto es "
                    f"σ̂ₐ/√n = {se_mu:.4f}, luego t = {mu_v/se_mu:+.2f} "
                    f"(no {mu_v/se_pub:+.2f}).")
        except Exception:
            pass
        lines += nota

    lines += [sep]
    return "\n".join(lines)


def _two_cos(f_idx: int, freq: int) -> tuple[float, str]:
    """
    Return (numeric_value, label_str) for the 2·cos(2πf/s) coefficient of
    the B term in a fixed-frequency AR/MA quadratic factor (1 − 2cos·B + c·B²).
    Label uses exact expressions (√3, 1, 0) where known.
    """
    from math import pi, cos
    val   = 2 * cos(2 * pi * f_idx / freq)
    known_labels = {
        12: {1: ("√3",  1.7321),
             2: ("1",   1.0),
             3: ("0",   0.0),
             4: ("1",  -1.0),   # abs value
             5: ("√3", -1.7321)},
        4:  {1: ("0",   0.0),
             2: ("2",  -2.0)},
    }
    if freq in known_labels and f_idx in known_labels[freq]:
        lbl, v = known_labels[freq][f_idx]
        return v, lbl
    return val, f"{abs(val):.4f}"


# ---------------------------------------------------------------------------
# Diagnosis
# ---------------------------------------------------------------------------

def aviso_de_escala(model) -> list:
    """Líneas de aviso si el optimizador no puede trabajar bien con la serie
    tal como la trae el fichero (BUG-0257); vacío si puede.

    Dos condiciones, medidas en fue, drtran y drvarma (`fue.scale`): la
    dispersión de la serie estacionaria entre 0.1 y 1000, y, con d = D = 0,
    su nivel a menos de un millón de veces esa dispersión. La primera se
    arregla con el factor de reescala; la segunda no.
    """
    try:
        import numpy as _np
        from fue.scale import check_scale
        ts = model.series
        c = check_scale(_np.asarray(ts.data, float), float(model.boxlam),
                        int(model.d), int(model.D), int(getattr(ts, "freq", 1) or 1),
                        float(getattr(model, "refactor", None) or 1.0))
    except Exception:
        return []
    if c.ok:
        return []
    out = [""]
    for clase, _ in c.problems:
        if clase == "spread":
            que = ("pequeña" if c.spread < 0.1 else "grande")
            out.append(f"  ⚠ ESCALA: la serie que recibe el optimizador es demasiado {que} "
                       f"(d.t. {c.spread:.3g} con factor de reescala {c.refactor:g}; "
                       "trabaja entre 0.1 y 1000).")
            out.append("    " + (f"Con factor {c.recommended:g} queda en "
                                 f"{c.spread / c.refactor * c.recommended:.3g}: reestima con él."
                                 if c.recommended else
                                 "Ningún factor que el fichero pueda llevar la deja dentro: "
                                 "expresa la serie en otras unidades."))
        else:
            out.append(f"  ⚠ ESCALA: el nivel de la serie transformada es {c.ratio:.2g} veces "
                       "su d.t.: la media no se puede resolver, sea cual sea el factor.")
            out.append("    Diferencia la serie o exprésala en otras unidades (con λ < 0 la "
                       "transformada vale −1/λ más una variación diminuta).")
    out.append("    Los errores típicos, el código de parada y un contraste que dé «sin "
               "efecto» no son de fiar aquí.")
    return out


def _residuos_en_fraccion(model):
    """Los residuos en unidades de FRACCIÓN, que es lo que `pyfug` espera.

    BUG-0084 §1. `pyfug.graphics` rotula el pie de la figura multiplicando por
    100 —`σ̂_w = {std*100:.2f}%`—, y eso es correcto **si lo que recibe está en
    fracción**. Los residuos de la suite no lo están: se estima sobre
    `refactor`·log(y) con refactor=100, así que ya vienen en tanto por ciento y
    el ×100 de `pyfug` los deja cien veces más grandes.

    Medido sobre FOOD_UEM, el mismo modelo y el mismo número:

        ecuación            σ̂ₐ = 0.2124%     ← correcto
        figura de residuos  σ̂_w = 21.24%     ← ×100
        el .out             Standard deviation: 0.212417

    Y la figura de ∇ln del paso anterior rotulaba 0.29%, que también es
    correcto: ese camino sí entrega fracción. Dos figuras de la misma sesión con
    escalas distintas bajo el mismo rótulo.

    Dividir aquí no cambia el DIBUJO: `plot_combined` tipifica la serie antes de
    pintarla, así que un factor constante sólo mueve el rótulo — que es
    justamente lo que está mal.
    """
    import numpy as _np
    rf = float(getattr(model, "refactor", None) or 1.0)
    d = _np.asarray(model.residuals.data, dtype=float)
    return (d / rf) if rf != 1.0 else d


def describe_diagnosis(model) -> Description:
    """Run diagnosis on a fitted model and summarize results for the LLM."""
    if model._result is None:
        raise RuntimeError("Model has not been fitted — call model.fit() first.")

    result = diagnose(model)
    from art.interventions import escala_omega
    _s_res = escala_omega(model)        # BUG-0258: la media, en la escala de σ̂ₐ

    # ── figures via pyfug (primary) or internal fallback ──────────────────
    hist_b64 = None
    if _PYFUG and model.residuals is not None:
        res  = model.residuals
        # fue convention: residuals (aₜ) are titled "A.<nombre del modelo>" so the
        # analyst associates the graph with the specific model. Use the model file
        # stem (e.g. IPC_ES_m00); fall back to the series name.
        mname = getattr(model, "_inp_stem", None) or model.series.name or ""
        rtitle = f"A.{mname}" if mname else "Residuos"
        # UN constructor para la figura de residuos (BUG-0165, BUG-0190).
        from art.diagnosis import figura_residuos, serie_residuos_pyfug
        pf   = serie_residuos_pyfug(model, rtitle)
        title_hist = f"Histograma {rtitle}" if mname else "Histograma residuos"
        fig_acf  = figura_residuos(model, rtitle)
        b64      = _fig_b64(fig_acf);  plt.close(fig_acf)
        fig_hist = _pyfug_histogram(pf, d=0, title=title_hist,
                                    density=True)         # BUG-0219
        hist_b64 = _fig_b64(fig_hist); plt.close(fig_hist)
    else:
        fig = plot_diagnosis(result, model)
        b64 = _fig_b64(fig);  plt.close(fig)

    verdict = "**APROBADO ✓**" if result.clean else "**REVISAR ✗**"
    wn      = "✓" if result.white_noise else "✗"
    nm      = "✓" if result.normal else "✗"

    q_fails = [
        f"lag {lag} (Q={q:.2f}, p={p:.4f})"
        for lag, q, p in zip(result.q_lags, result.q_stats, result.q_pvalues)
        if p < 0.05
    ]

    lines = [
        f"## Diagnosis — {result.label}",
        f"- Veredicto: {verdict}",
        f"- Media residual: {'✓' if result.centred else '✗'}  "
        f"media={result.mean / _s_res:+.4f}, t={result.mean_t:+.2f}",
        # QUIÉN DECIDE, DICHO — BUG-0166. El veredicto lo da `3f+3`, la
        # convención del motor; los otros retardos se publican como SALVEDAD.
        # Sin distinguirlos, los cuatro se leían como cuatro veredictos y
        # cualquiera bloqueaba.
        (f"- Ruido blanco (Q): {wn}  "
         + (f"{q_label(result.q_lag_cancerbero, result.q_lag_cancerbero - result.q_df_correction)}"
            f"={result.q_stats[-1]:.2f}, "
            f"p={result.q_p_cancerbero:.4f} — **decide 3f+3**"
            if result.q_lags else "sin contraste")
         # BUG-0231: los otros retardos (s, 2s, 3s) se calculaban y no se
         # decían; el guion y la rúbrica piden la Q en 12, 24 y 39, y la de s
         # es la que delata un r₁ fuera de banda que la de 3s+3 diluye.
         + ("" if len(result.q_lags) < 2 else
            "  ·  " + "  ·  ".join(
                f"Q({lag})={q:.2f}, p={p:.4f}"
                for lag, q, p in zip(result.q_lags[:-1], result.q_stats[:-1],
                                     result.q_pvalues[:-1])))),
        # BUG-0214: el MISMO JB que el `.out` (fue/BUG-0026: n/6 exacto).
        f"- Normalidad (JB): {nm}  JB={result.jb_stat:.3f}, p={result.jb_pvalue:.4f}",
        f"- Asimetría={result.skewness:.3f}, curtosis exceso={result.excess_kurtosis:.3f}",
    ]

    if result.salvedades_q:
        _s = ", ".join(f"**lag {l}** (p={p:.4f})" for l, p in result.salvedades_q)
        lines.append(
            f"- ⚠ **Salvedad**: el veredicto lo da el retardo "
            f"{result.q_lag_cancerbero} y **pasa**, pero {_s} rechaza. No "
            f"bloquea el paso a los contrastes formales — dice **dónde** está "
            f"la autocorrelación, que es lo que hace falta si se decide añadir "
            f"un orden. Seguir es legítimo; seguir sin saberlo, no."
            if result.white_noise else
            f"- Y además del retardo que decide, rechazan: {_s}.")

    if not result.centred:
        lines += [
            "",
            f"⚠ **La media residual NO es cero** (t={result.mean_t:+.2f}). El "
            "modelo no lleva la deriva de la serie y ésta se ha ido a los "
            "residuos.",
            "  NO lo arregles con intervenciones: un dummy no absorbe una "
            "deriva, y añadirlos aquí es el mismo error que reespecificar la "
            "forma de un modelo alrededor de un anómalo. Lo que falta es la "
            "MEDIA — reestima con `estimate_mu=True`.",
            "  (Criterio de adecuación de Brajín §2: la media residual pequeña "
            "en relación con su desviación típica. Es el único de su lista que "
            "art no contrastaba.)",
        ]

    if result.seasonal and result.seasonal.seasonal_detected:
        # BUG-0054. Este contraste se lee sobre los residuos, así que hereda la
        # regla de siempre: sobre residuos que NO son ruido blanco no es un
        # contraste débil, no es un contraste. Una estructura regular sin
        # modelar se hace pasar por estacional, y en trimestral el mecanismo es
        # inmediato -- el retardo 2 ES la frecuencia de Nyquist, o sea el
        # armónico semestral (-1)^t --, así que una ACF(2) positiva sin modelar
        # entra en la regresión armónica como si fuera patrón estacional.
        #
        # Caso real: PGAS_m03 (MA(1)) daba F=3.16, p=0.0293 con Q p-mín=0.0358 y
        # ACF(1)=+0.166, ACF(2)=+0.152. Corregido el orden a MA(2), la alarma
        # desaparece sola (F=2.05, p=0.1139) sin tocar nada estacional. Sin la
        # advertencia, empuja a meter armónicos en una serie que no los necesita.
        linea = (f"- ⚠ Estacionalidad residual: F={result.seasonal.f_stat:.2f}, "
                 f"p={result.seasonal.p_value:.4f}")
        if not result.white_noise:
            nyq = ""
            frq = getattr(result.seasonal, "freq", 0) or 0
            if frq >= 2:
                nyq = (f" En s={frq} el retardo {frq // 2} ES la frecuencia de "
                       f"Nyquist, así que una ACF({frq // 2}) sin modelar entra "
                       f"en la regresión armónica como patrón estacional.")
            linea += (
                "\n  ⚠ **NO LEÍBLE todavía**: los residuos no son ruido blanco "
                "(Q rechaza), y este contraste se calcula sobre ellos. Una "
                "estructura REGULAR sin modelar se hace pasar por estacional."
                + nyq +
                "\n  Corrige primero el ARMA regular y vuelve a mirar: si la "
                "alarma era de eso, desaparece sola.")
        lines.append(linea)

    if result.extreme:
        lines.append(
            f"- Residuos extremos (|z|>3): {len(result.extreme)} — "
            # con FECHA y la z del `.out` (BUG-0218)
            + ", ".join(result.etiqueta_extremo(o, z)
                        for o, z in result.extreme[:5])
        )

    # The dates to intervene, WITHOUT a form (BUG-0267). The form used to be
    # read here from the residuals (isolated extreme -> pulse, consecutive ->
    # step), the old adjacency rule the intervention tools replaced with the
    # Ockham ladder (F3). Read from the residuals of a differenced model it is
    # backwards: a step in the level is a pulse in the differences, ONE
    # isolated extreme. The form is the ladder's, estimated in levels.
    intervention_hints = []
    if result.extreme:
        for obs, z in result.extreme:
            intervention_hints.append((obs, z, None))
        lines.append("")
        lines.append("**Fechas para intervenir** — la FORMA no se lee del residuo: la "
                     "estima la escalera (`suggest_intervention_form`, o la Llamada 2 "
                     "de `guided_intervention`), en niveles. Con diferencias, un "
                     "escalón en el nivel deja UN extremo aislado (BUG-0267).")
        for obs, z, _h in intervention_hints:
            lines.append(f"  - {result.etiqueta_extremo(obs, z)}")

    # Over-parametrization warning (Bloque I)
    # Known false-positive cases where high correlation is structural (not a flaw):
    #   • AR(2) with complex roots + MA: AR and MA share signal structure → high corr expected.
    #     Check RV test (Bloque F) before concluding over-parametrization.
    #   • FLT transfer function (ω + δ): gain and decay rate are jointly identified from
    #     the impulse response ω·δ^t → high corr(ω, δ) is inherent, not redundant.
    #
    # BUG-0248: la nota del AR(2) salía en TODO par AR–MA. En un ARMA(1,1) con
    # corr(φ̂, θ̂) ≈ +0.99 —(1 − .33B) y (1 − .19B), casi el mismo factor— es
    # el caso de manual de factor común, y la nota apuntaba a la explicación
    # benigna. Sólo va si el AR del par tiene un factor de orden ≥ 2 con raíces
    # complejas (los AR_f lo son por construcción).
    def _ar_complejo(lbl_ar: str) -> bool:
        if lbl_ar.startswith("AR_f"):
            return True
        facs = model.ar_s if lbl_ar.startswith("AR_s") else model.ar
        for fac in (facs or []):
            c = [float(x) for x in fac]
            if len(c) < 2:
                continue
            r = np.roots([-x for x in reversed(c)] + [1.0])
            if np.any(np.abs(np.imag(r)) > 1e-8):
                return True
        return False

    def _overpar_note(lbl_i: str, lbl_j: str) -> str:
        ar_ma = (lbl_i.startswith("AR") and lbl_j.startswith("MA")) or \
                (lbl_i.startswith("MA") and lbl_j.startswith("AR"))
        flt   = (lbl_i.startswith("ω(") and lbl_j.startswith("δ")) or \
                (lbl_i.startswith("δ") and lbl_j.startswith("ω("))
        if ar_ma:
            if _ar_complejo(lbl_i if lbl_i.startswith("AR") else lbl_j):
                return " ℹ puede ser normal en AR(2) con raíces complejas — verificar con test RV"
            return (" ⚠ factor común probable: compara las raíces AR y MA — si "
                    "casi coinciden, se cancelan y sobra el par")
        if flt:
            return " ℹ normal en FLT (ω y δ se identifican conjuntamente)"
        return ""

    overpar_pairs = result.high_corr_pairs or []
    if overpar_pairs:
        lines.append("")
        lines.append("**⚠ Posible sobreparametrización** (|corr| > 0.7):")
        for _, _, r_val, lbl_i, lbl_j in overpar_pairs:
            note = _overpar_note(lbl_i, lbl_j)
            lines.append(f"  - corr({lbl_i}, {lbl_j}) = {r_val:+.3f}{note}")

    if result.clean:
        rec = "El modelo pasa la diagnosis. Procede a los contrastes formales (DCD, MEG)."
    else:
        parts = []
        if not result.white_noise and not result.extreme:
            # BUG-0213: «falla en lags: 12, 24» se leía como «fallan los
            # retardos 12 y 24». Son las Q que rechazan, y cada una acumula los
            # retardos 1…k; qué retardo falla lo dicen las barras.
            _qr = ', '.join(f"Q({l})" for l, p in zip(result.q_lags, result.q_pvalues)
                            if p < 0.05)
            _fu = sorted(set(result.fas_fuera) | set(result.fap_fuera))
            parts.append(
                "los residuos no son ruido blanco — considera añadir términos ARMA "
                f"(rechaza {_qr}, y cada Q(k) acumula los retardos 1…k; barras "
                f"FAS/FAP fuera de ±{result.banda:.3f}: "
                f"{', '.join(map(str, _fu)) if _fu else 'ninguna'})"
            )
        elif not result.white_noise and result.extreme:
            parts.append(
                "el Q-test falla pero hay outliers — añade las intervenciones antes "
                "de evaluar si el Q-test mejora"
            )
        if not result.normal and result.extreme:
            parts.append(
                "la no-normalidad (JB) está probablemente causada por los outliers — "
                "no es un fallo de especificación ARMA"
            )
            # BUG-0043. La explicación de arriba es legítima y por eso se
            # mantiene — pero sobre un modelo en NIVELES de una magnitud positiva
            # de recorrido amplio no es la única, y mandar a añadir
            # intervenciones puede ser mandar a perseguir un síntoma. Ahí la
            # heterocedasticidad que el log elimina se manifiesta a la vez como
            # asimetría y como residuos grandes: los anómalos que uno "trata" son
            # el propio efecto de escala.
            #
            # Medido: un carril autónomo con λ=1 sobre un precio añadió
            # intervenciones ronda tras ronda con el JB bajando de 46.7 a 8.9 sin
            # llegar nunca a pasar. El consejo que recibía era éste, y era el que
            # le impedía volver al nodo correcto.
            _lam = float(getattr(model, "boxlam", 1.0) or 0.0)
            if _lam != 0.0:
                _y = _np.asarray(getattr(model.series, "data", []), dtype=float)
                if _y.size and _np.min(_y) > 0 and (_np.max(_y) / _np.min(_y)) >= 2.0:
                    parts.append(
                        f"pero OJO: este modelo está en niveles (λ={_lam:g}) sobre "
                        f"una serie positiva que recorre un factor "
                        f"{_np.max(_y) / _np.min(_y):.1f}, y ahí el efecto de "
                        "escala se manifiesta a la vez como asimetría "
                        f"({result.skewness:+.2f}) y como residuos grandes. Si el "
                        "JB sigue fallando tras tratar los anómalos, el problema "
                        "no son los anómalos: es λ"
                    )
        elif not result.normal and not result.extreme:
            # BUG-0043: aquí decía sólo "revisa la especificación", que no nombra
            # nada. Una JB que falla SIN anómalos que la expliquen es, antes que
            # ninguna otra cosa, la firma de una λ equivocada: la
            # heterocedasticidad que el log elimina reaparece como no-normalidad,
            # y ninguna intervención la arregla porque no hay un dato anómalo que
            # tratar — hay una escala mal elegida.
            #
            # Medido: un carril autónomo con λ=1 sobre un precio estimó SEIS
            # modelos consecutivos sin alcanzar la adecuación, con el JB entre
            # 46.7 y 8.9, añadiendo intervenciones que no podían servir. Nada le
            # dijo que volviera al nodo de λ.
            _lam = float(getattr(model, "boxlam", 1.0) or 0.0)
            _sesgo = abs(result.skewness)
            if _lam != 0.0:
                _y = _np.asarray(getattr(model.series, "data", []), dtype=float)
                _rango = (float(_np.max(_y) / _np.min(_y))
                          if _y.size and _np.min(_y) > 0 else None)
                _pista = (f" La serie es positiva y recorre un factor "
                          f"{_rango:.1f}." if _rango and _rango >= 2 else "")
                parts.append(
                    "los residuos no son normales y NO hay anómalos que lo "
                    f"expliquen (asimetría {result.skewness:+.2f}, curtosis "
                    f"{result.excess_kurtosis:+.2f}) — el primer sospechoso es la "
                    "TRANSFORMACIÓN, no el ARMA ni las intervenciones: este modelo "
                    f"está en niveles (λ={_lam:g}) y la heterocedasticidad que el "
                    "log elimina reaparece como no-normalidad." + _pista +
                    " Vuelve al nodo de λ antes de añadir estructura"
                )
            else:
                parts.append(
                    "los residuos no son normales y NO hay anómalos que lo "
                    f"expliquen (asimetría {result.skewness:+.2f}, curtosis "
                    f"{result.excess_kurtosis:+.2f}) — con el modelo ya en "
                    "logaritmos, mira si queda un episodio sin modelar o si la "
                    "escala pide algo distinto del log"
                )
        if not result.centred:
            # BUG-0043: la media descentrada no tenía rama, así que un modelo
            # cuyo ÚNICO fallo era ése cerraba con "Reformulación necesaria: ."
            # — la razón vacía.
            parts.append(
                f"la media residual no es cero (t={result.mean_t:+.2f}) — al "
                "modelo le falta la media, o la deriva se la está comiendo un "
                "determinista; ninguna intervención arregla esto"
            )
        if result.seasonal and result.seasonal.seasonal_detected:
            sig = [str(fr.freq_idx) for fr in (result.seasonal.freq_results or [])
                   if fr.p_value < 0.05]
            if sig:
                parts.append(
                    f"hay estacionalidad residual en freq={', '.join(sig)} — "
                    "revisa si los armónicos de esas frecuencias están incluidos o "
                    "si MEG sugiere que son estocásticas"
                )
            else:
                # BUG-0043: cuando el conjunto detecta y ninguna frecuencia es
                # significativa por separado, esto imprimía "freq=" a secas. El
                # hecho de que NINGUNA lo sea es información, no un hueco.
                parts.append(
                    f"el contraste CONJUNTO detecta estacionalidad residual "
                    f"(p={result.seasonal.p_value:.4f}) pero NINGUNA frecuencia "
                    "es significativa por separado — es un rechazo marginal "
                    "repartido, no una frecuencia concreta sin tratar; mira las "
                    "amplitudes antes de añadir nada"
                )
        if not parts:
            # Red de seguridad: `clean` es falso, así que algo falla. Decir cuál
            # sin una razón es peor que no decir nada.
            parts.append("la diagnosis no es adecuada y esta función no supo "
                         "nombrar el motivo — revisa el bloque de arriba")
        rec = "Reformulación necesaria: " + "; ".join(parts) + "."

    if overpar_pairs:
        pair_str = "; ".join(
            f"corr({lbl_i},{lbl_j})={r_val:+.3f}"
            for _, _, r_val, lbl_i, lbl_j in overpar_pairs
        )
        # BUG-0010: este consejo se anexa a la MISMA cadena que dice "procede a
        # los contrastes formales (DCD, MEG)", sin orden entre los dos. Si el par
        # es un cos/sin estacional, podarlo primero deja al MEG sin hipótesis nula
        # en esa frecuencia — y podar por t pre-juzga justo lo que el MEG contrasta.
        seasonal_pair = any(
            lbl.lower().startswith(("cos", "sin", "alter"))
            for _, _, _, lbl_i, lbl_j in overpar_pairs for lbl in (lbl_i, lbl_j)
        )
        overpar_note = (
            f" Sobreparametrización: {pair_str}. "
            f"Considera eliminar el parámetro menos significativo de cada par."
        )
        if seasonal_pair:
            overpar_note += (
                " ⚠ PERO hay armónicos estacionales (cos/sin/alter) entre esos "
                "pares: **la poda estacional va DESPUÉS del MEG**, no antes. El "
                "MEG contrasta el armónico determinista contra su forma "
                "estocástica, así que sin el armónico no hay nada que contrastar; "
                "y una t baja en un armónico es evidencia A FAVOR de que esa "
                "frecuencia sea estocástica, no de que no exista. La regla general "
                "de contrastar sobre un modelo parsimonioso no alcanza a los "
                "parámetros que SON la hipótesis."
            )
        rec = rec.rstrip(".") + "." + overpar_note

    return Description(
        summary="\n".join(lines),
        figure_b64=b64,
        recommendation=rec,
        data={
            "clean": result.clean,
            "white_noise": result.white_noise,
            "normal": result.normal,
            # Los OTROS dos criterios de `clean`. Sin ellos, quien leía este
            # dict para escribir la conclusión sólo veía Q y JB, y un modelo
            # REVISAR ✗ por la media o por la estacionalidad residual salía
            # «el modelo se sostiene» en la misma salida (BUG-0211).
            "centred": result.centred,
            "mean_t": result.mean_t,
            "seasonal_residual": bool(result.seasonal is not None
                                      and result.seasonal.seasonal_detected),
            "seasonal_p": (float(result.seasonal.p_value)
                           if result.seasonal is not None else None),
            # DÓNDE falla: las barras fuera de banda, no el retardo de la Q,
            # que acumula 1…k (BUG-0213).
            "fas_fuera": result.fas_fuera,
            "fap_fuera": result.fap_fuera,
            "banda": float(result.banda),
            "freq": int(getattr(getattr(model, "series", None), "freq", 1) or 1),
            "jb_stat": result.jb_stat,
            "jb_pvalue": result.jb_pvalue,
            "q_fails": q_fails,
            "n_extreme": len(result.extreme),
            # CUÁNTOS residuos hay. Sin esto, «1 residuo |z|>3» no se puede
            # juzgar: con n=100 es raro y con n=500 es lo normal, y el consumidor
            # no tenía forma de saber cuál de los dos casos está mirando
            # (BUG-0105).
            "nobs": int(getattr(getattr(model, "series", None), "nobs", 0) or 0),
            "intervention_hints": [
                {"obs": o, "z": z, "form": h,
                 "date": result.extreme_dates.get(o)}       # BUG-0218
                for o, z, h in intervention_hints
            ],
            "high_corr_pairs": [
                {"i": i, "j": j, "corr": r_val, "label_i": li, "label_j": lj}
                for i, j, r_val, li, lj in overpar_pairs
            ],
            "param_labels": result.param_labels or [],
            "hist_b64": hist_b64,   # histogram figure (pyfug); None if unavailable
        },
    )


# ---------------------------------------------------------------------------
# Formal tests
# ---------------------------------------------------------------------------

# Distancia máxima a la frontera θ=+1 para poder AFIRMAR la banda de
# cuasi-cancelación. El paper la sitúa en r≈0.90–0.95 (`tab:compare`), o sea
# entre 0.05 y 0.10 de distancia; se toma el extremo generoso (BUG-0024).
BANDA_CUASI_CANCELACION = 0.10


def _estado_subdif(r) -> str:
    """Cómo se lee el DCD de subdiferenciación: 'no_calculable', 'genuina',
    'cancelada' o 'no_concluyente'.

    BUG-0224 / BUG-0232: el veredicto se decidía SÓLO por `lr < crít`, así que
    un LR de −inf (fallo numérico) o uno bajo con θ̂ = −0,06 se publicaban como
    «testigo NO invertible (θ→+1)». «Cancelada» exige además que el testigo
    esté de verdad en la frontera (a BANDA_CUASI_CANCELACION de +1 o menos) y
    que el AR del restringido no haya tenido que acotarse — si lo tuvo, el
    modelo en d−1 quería una raíz en ρₘ o más: por el lado AR la ∇ hace falta.
    """
    if not r.calculable:
        return "no_calculable"
    if r.lr >= r._crit['5%']:
        return "genuina"
    if (not r.raices_complejas and not r.ar_acotado
            and 1.0 - r.coef_free <= BANDA_CUASI_CANCELACION):
        return "cancelada"
    return "no_concluyente"


def _texto_subdif(r) -> str:
    """El veredicto del DCD de subdiferenciación, con lo que hace falta para
    leerlo (BUG-0224, 0232, 0236, 0243)."""
    e = _estado_subdif(r)
    c5 = r._crit['5%']
    if e == "no_calculable":
        return (f"**no calculable** — {r.motivo_no_calculable or 'LR no finito'} "
                f"(θ̂={r.coef_free:+.4f}). Un LR así no es un estadístico: "
                "este lado NO da veredicto")
    if r.raices_complejas:
        _t = (f"el MA del modelo sólo tiene raíces complejas (módulo "
              f"{r.coef_free:.4f}): ninguna puede ser la (1 − B) que cancelaría "
              f"la ∇. LR de la restricción={r.lr:.3f} (crít 5%={c5:.2f}) → ")
        return _t + ("la ∇ es genuina → d confirmado por abajo ✓" if e == "genuina"
                     else "no se rechaza, pero sin raíz real que se apile en +1: "
                          "**no concluyente**")
    cab = f"θ̂={r.coef_free:+.4f}, LR={r.lr:.3f} (crít 5%={c5:.2f}) → "
    if e == "genuina":
        return cab + ("testigo invertible → la ∇ es genuina → d confirmado por "
                      "abajo ✓")
    if e == "cancelada":
        return cab + ("testigo en la frontera (θ̂→+1) → la ∇ está CANCELADA "
                      "→ con d−1 bastaba ✗")
    if r.ar_acotado:
        return cab + ("no se rechaza θ=1, pero **no concluyente**: con θ=1 el AR "
                      f"del modelo en d−1 se va a φ̂={r.phi_restringido:.4f} "
                      f"(≥ ρₘ={r.rho_m:.4f}) y reconstruye la ∇ cancelada; por el "
                      "lado AR la ∇ hace falta")
    return cab + (f"no se rechaza θ=1, pero θ̂ está a {1.0 - r.coef_free:.4f} de "
                  "la frontera: el LR es bajo porque la verosimilitud es plana, "
                  "no porque el testigo se apile en +1 → **no concluyente**")


def _texto_sobredif_no_rechaza(r) -> str:
    """El titular del DCD de sobrediferenciación cuando el LR no rechaza θ=1.

    BUG-0236: se escribía «testigo NO invertible (θ→+1) … d confirmado ✓» con
    θ̂ = −0,19 o con θ̂ = 0,80. «θ→+1» sólo si el testigo está en la banda de
    +1; en el eje negativo mide la frecuencia π y no da veredicto sobre d."""
    if r.coef_free < 0.0:
        return ("el testigo se fue al eje de π (θ̂ < 0): **no mide f=0**, así "
                "que este lado no da veredicto sobre d")
    if 1.0 - r.coef_free <= BANDA_CUASI_CANCELACION:
        return ("testigo en la frontera (θ̂→+1) → la ∇ extra sobre-diferencia "
                "→ d confirmado ✓")
    return (f"no se rechaza θ=1, pero el testigo no se apila en +1 (está a "
            f"{1.0 - r.coef_free:.4f}): la ∇ extra no se demuestra necesaria → "
            "d basta por este lado, sin confirmación fuerte")


def _fila_contraste(contraste: str, hipotesis: str, estadistico, veredicto: str,
                    nombre: str = "LR", crit: "dict | None" = None,
                    **extra) -> dict:
    """Un contraste EJECUTADO, como lo guarda el guion (`GuionEntry.contrastes`).

    El informe de `formal_tests` es texto para el asistente, y de ahí al guion
    sólo llegaba la prosa de éste: el veredicto sin su cifra. Esta fila es la
    misma línea del informe en forma de datos —el mismo estadístico, el mismo
    crítico y el MISMO veredicto, tomados de las mismas variables—, para que
    quien escriba el caso de la serie no tenga que creerse un resumen.

    No calcula nada: sólo recoge. `crit` es el dict de críticos del resultado
    (`{'10%':…, '5%':…, '1%':…}`); `critico` es el del 5 %, que es contra el
    que se dicta el veredicto. Lo que no aplica a un contraste no se escribe.
    """
    fila = {"contraste": contraste, "hipotesis": hipotesis,
            "estadistico": estadistico, "nombre_estadistico": nombre,
            "critico": (crit or {}).get("5%"), "veredicto": veredicto}
    if crit:
        fila["criticos"] = dict(crit)
    fila.update({k: v for k, v in extra.items() if v is not None})
    return fila


def describe_formal_tests(model, run_meg: bool = True,
                          subdiferenciacion: bool = False,
                          modelo_d_menos_1=None) -> Description:
    """Run Shin-Fuller, DCD, DCD_f, RV, MEG and summarize for the LLM.

    `subdiferenciacion` — EL CONTRASTE d−1 SE PIDE, NO SE OFRECE (BUG-0167).

    Decisión del analista, 11-sep-2026:

        «Es un contraste que se debe pedir, pero no ofrecer, por razones
        conocidas en inferencia. Está bien tenerlo, pero sirve para casos
        específicos que el analista debe pedir, o que la serie parece
        estacionaria en nivel —como un precio relativo o en estudios de
        cointegración.»

    La razón es de INFERENCIA, no de implementación: una batería de contrastes
    que nadie pidió, corrida sobre cada modelo y presentada con su ✓, es
    pre-testing. El veredicto que sale de ahí no tiene el tamaño que dice tener.

    El par confirmatorio en f=0 lo forman **Shin-Fuller sobre el AR** y el **DCD
    con testigo de sobrediferenciación**, que son complementarios en el mismo
    sentido en que lo son ADF y KPSS en la especificación inicial. Ése se corre
    siempre. El lado d−1 es otra cosa: contesta una pregunta que sólo se hace
    cuando hay motivo —la serie parece estacionaria en nivel, es un precio
    relativo, o se está en un estudio de cointegración—.

    El caso que lo motivó (BUG-0045, PGAS) era una petición legítima: se estaba
    evaluando si la serie era d=0 desde el principio. Legítima **porque se
    preguntó**, no porque el instrumento deba dispararse solo.

    Y mientras se pide sin saber lo que trae, además está BUG-0167: con un AR de
    orden 1 el brazo nulo gasta su única raíz en la unitaria y el LR mide
    dinámica perdida, no frontera.

    `modelo_d_menos_1` — el modelo AJUSTADO de la misma serie en d−1 (BUG-0235).
    Con él se forma el par de la frontera d−1/d, que cruza dos modelos: el DCD
    de subdiferenciación de éste (lado MA) y el Shin-Fuller de aquél (lado AR).
    Pasarlo es pedir el lado d−1, así que implica `subdiferenciacion`.
    """
    if model._result is None:
        raise RuntimeError("Model has not been fitted — call model.fit() first.")
    if modelo_d_menos_1 is not None:
        subdiferenciacion = True
    _d = int(getattr(model, "d", 0) or 0)

    # BUG-0025: los contrastes formales son la ULTIMA etapa del ciclo y
    # presuponen un modelo adecuado — sus nulas se derivan bajo residuos que son
    # ruido blanco. La capa guiada lo dice ("B) Contrastes formales SI LOS
    # RESIDUOS ESTAN LIMPIOS", "el MEG evalua AL FINAL"), pero era prosa: aquí
    # no se miraba la diagnosis, y un modelo con la Q rota, la normalidad rota o
    # anómalos sin tratar podía cerrar en "el modelo es adecuado" — una
    # afirmación sobre el MODELO que esta función no está en condiciones de
    # hacer. Mismo principio que el comentario de BUG-0010 unas líneas abajo.
    # BUG-0036: esta guarda tenía su PROPIA lista de fallos, distinta de la que
    # usa la diagnosis para dictar su veredicto, y las dos se presentaban con la
    # misma palabra. El mismo modelo salía "APROBADO ✓" de confirm_and_estimate y
    # "todavía NO es adecuado" de aquí, sin ninguna regla que dijera cuál manda.
    #
    # Y no era que una fuese un caso particular de la otra: divergían en las DOS
    # direcciones. Esta contaba los residuos extremos y `residuals_ok` no —
    # deliberadamente, porque los extremos gobiernan el bucle de intervenciones y
    # no la adecuación—; y `residuals_ok` cuenta la estacionalidad residual, que
    # aquí no se miraba. Un modelo con estacionalidad en los residuos pasaba esta
    # guarda y fallaba la diagnosis.
    #
    # Ahora hay UN predicado: `DiagnosisResult.clean` (centrado + ruido blanco +
    # normalidad + sin estacionalidad residual), el mismo que dicta el veredicto.
    # Los extremos siguen reportándose, pero como AVISO y no como bloqueo: un
    # residuo aislado grande sobre un modelo que pasa la JB no invalida las nulas
    # de esta etapa, y tratarlo como si lo hiciera empujaba a añadir parámetros
    # no significativos sólo para cerrar la guarda.
    _dg = _try(lambda: diagnose(model), None)
    _dg_fallos: list[str] = []
    _dg_avisos: list[str] = []
    if _dg is not None:
        if not _dg.white_noise:
            # BUG-0237: se cita la Q que DECIDE —la del retardo 3f+3, con sus
            # g.l. descontando el ARMA—, no el p mínimo de los cuatro retardos,
            # que no es el que cierra la puerta y hacía creer que sí.
            _l = _dg.q_lag_cancerbero
            _dg_fallos.append(
                f"ruido blanco (Q): Q({_l}) con {_l - _dg.q_df_correction} g.l., "
                f"p = {_dg.q_p_cancerbero:.4f}")
        if not _dg.normal:
            _dg_fallos.append(
                f"normalidad (JB): {_dg.jb_stat:.3f}, p = {_dg.jb_pvalue:.4f}")
        if not _dg.centred:
            _dg_fallos.append(
                f"media residual distinta de cero: t = {_dg.mean_t:+.2f}")
        if _dg.seasonal is not None and getattr(_dg.seasonal, "seasonal_detected", False):
            _dg_fallos.append(
                f"estacionalidad en los residuos (p = "
                f"{getattr(_dg.seasonal, 'p_value', float('nan')):.4f})")
        if _dg.extreme:
            _peor = max(_dg.extreme, key=lambda t: abs(t[1]))
            _dg_avisos.append(
                f"{len(_dg.extreme)} residuo(s) extremo(s), el mayor "
                f"{_dg.etiqueta_extremo(_peor[0])} con z = {_peor[1]:+.2f}")

    # BUG-0070: hay DOS motivos distintos por los que Shin-Fuller puede faltar
    # --sin AR libre, o sin raíz REAL que aislar (BUG-0065)-- y el informe daba
    # siempre el primero. Sobre un AR(2) de raíces complejas eso publicaba «este
    # modelo no tiene AR regular libre», que es falso: lo tiene, y con dos
    # parámetros. Una razón equivocada es peor que ninguna, porque se cree.
    sf_motivo = ""
    try:
        sf_res = shin_fuller(model)
    except Exception as _e_sf:
        sf_res = None
        sf_motivo = str(_e_sf)
    # BUG-0068. Si Shin-Fuller falta porque el AR sólo tiene raíces COMPLEJAS, el
    # lado AR del par se recupera sobreajustando a AR(p+1) y contrastando el
    # AR(1) que aparece al factorizar — la salida de la escuela, medida en
    # `docs/TODO-shin-fuller-raices-complejas.md`: tamaño 0/77 y potencia 88-91%.
    # Es una rama de DIAGNÓSTICO y se presenta como tal.
    sf_sobre = (_try(lambda: shin_fuller_sobreajuste(model), None)
                if (sf_res is None and "raíz REAL" in sf_motivo) else None)
    dcd_res   = _try(lambda: dcd(model),   [])
    # BUG-0193: el DCD del MA ESTACIONAL (BUG-0039) sólo lo consumía el carril
    # autónomo (`pipeline._seasonal_ma_invertible`); este informe, que es el de
    # `formal_tests` y el que lee el guiado, no lo ejecutaba, así que un B2 no
    # se podía refutar donde más falta hace.
    dcds_res  = _try(lambda: dcd_s(model), [])
    od_res    = _try(lambda: dcd_overdiff_regular(model), None)
    # SE PIDE, NO SE OFRECE — BUG-0167. Sin `subdiferenciacion=True` no se
    # estima nada: son dos ajustes que además no se necesitan.
    ud_res    = (_try(lambda: dcd_underdiff_regular(model), None)
                 if subdiferenciacion else None)
    dcd_f_res = _try(lambda: dcd_f(model), [])
    rv_res    = _try(lambda: rv(model),    [])
    # BUG-0010: this was `_try(lambda: meg(model), [])`, which made "raised" and
    # "not requested" the same empty list. The sweep no longer raises on an
    # unreformulable frequency -- it returns it as `skipped` -- so what is left
    # here is the unexpected, and an unexpected failure of the MEG must be said
    # out loud rather than read downstream as "nothing to report".
    meg_res, meg_error = [], None
    if run_meg and _meg_suitable(model):
        try:
            meg_res = meg(model)
        except Exception as exc:
            meg_error = f"{type(exc).__name__}: {exc}"

    lines = ["## Contrastes formales"]
    # Lo que se EJECUTÓ, en forma de datos, para el guion (`_fila_contraste`).
    # Cada fila se añade en el mismo sitio en que se imprime su línea, con las
    # mismas variables: el registro no puede decir otra cosa que el informe.
    contrastes: list[dict] = []
    if not _dg_fallos and _dg_avisos:
        # Adecuado, con una salvedad que se nombra pero no bloquea.
        lines += [
            "",
            "> ℹ La diagnosis es adecuada, y queda una salvedad: "
            + "; ".join(_dg_avisos) + ".",
            ">",
            "> No invalida lo que sigue —las nulas de esta etapa suponen ruido "
            "blanco, y el modelo lo es— pero conviene saber que está ahí: un "
            "extremo aislado suele señalar un episodio cuya FORMA todavía no "
            "está bien especificada. Añadir un parámetro no significativo sólo "
            "para hacerlo desaparecer no es la respuesta.",
        ]
    if _dg_fallos:
        # BUG-0025: el aviso va ARRIBA, antes de cualquier estadístico, porque
        # lo que está en cuestión es si estos números se pueden leer.
        lines += [
            "",
            "> ⚠ **Este modelo todavía NO es adecuado.** La diagnosis falla en: "
            + "; ".join(_dg_fallos) + ".",
            ">",
            "> Los contrastes de esta etapa —MEG, Shin-Fuller, los DCD— derivan "
            "sus distribuciones nulas suponiendo residuos que son ruido blanco, "
            "así que **sus p-valores y sus veredictos no son fiables aquí**. "
            "Cierra antes el ciclo (intervenciones y/o ARMA) y vuelve. Lo que "
            "sigue es informativo, no concluyente.",
        ]

    # Shin-Fuller (non-stationarity of AR component)
    # Φ̂₁ᵤ = L_free − L_constrained  (eq. 3.5); compare to Table II critical values.
    # BUG-0235: desde d = D_MAX_REGULAR no se sube (regla de un paso), así que
    # un no-rechazo no propone d+1: se dice qué es.
    sf_tope = _d >= D_MAX_REGULAR
    if sf_res is not None:
        sf_verdict = ("Estacionario ✓" if sf_res.stationary
                      else f"no rechaza la raíz unitaria, pero con d={_d} no se "
                           "sube: un AR casi en 1 se lee como persistencia del "
                           "modelo, no como otra diferencia ⚠"
                      if sf_tope else
                      "Raíz unitaria — considerar d+1 ✗")
        lines.append(
            f"\n**Shin-Fuller (no estacionariedad AR)** "
            f"(H₀: ρ≈1−4/n={sf_res.phi_null:.4f},  n={sf_res.n})"
        )
        phi_str = ", ".join(f"{v:.4f}" for v in sf_res.phi_free)
        lines.append(f"- φ̂ = [{phi_str}]")
        lines.append(
            f"- Φ̂₁ᵤ={sf_res.phi_1u:.3f}"
            f"  (val. crít. 10%={sf_res.crit_10pct:.2f},"
            f" 5%={sf_res.crit_5pct:.2f},"
            f" 1%={sf_res.crit_1pct:.2f})"
            f" → {sf_verdict}"
        )
        contrastes.append(_fila_contraste(
            "Shin-Fuller", f"H₀: ρ≈1−4/n={sf_res.phi_null:.4f}",
            sf_res.phi_1u, sf_verdict, nombre="Φ̂₁ᵤ",
            crit={"10%": sf_res.crit_10pct, "5%": sf_res.crit_5pct,
                  "1%": sf_res.crit_1pct},
            gl=sf_res.df, n=sf_res.n, estimacion=sf_res.phi_dominant,
            phi=list(sf_res.phi_free)))
        # BUG-0065: el estadístico crece al alejarse de ρₘ EN LOS DOS SENTIDOS.
        # Cuando la raíz dominante queda POR ENCIMA de la nula, un Φ̂₁ᵤ grande no
        # es evidencia de estacionariedad — es lo contrario — y hay que decirlo,
        # porque el número solo invita a leerlo como rechazo.
        if getattr(sf_res, "mas_integrado_que_la_nula", False):
            lines.append(
                f"  ⚠ La raíz dominante (φ̂={sf_res.phi_dominant:.4f}) está POR "
                f"ENCIMA de la nula ρₘ={sf_res.phi_null:.4f}: los datos son al "
                f"menos tan integrados como H₀. Un Φ̂₁ᵤ grande aquí mide "
                f"distancia, no estacionariedad.")
        elif sf_res.phi_dominant is not None:
            lines.append(
                f"  ℹ Raíz dominante φ̂={sf_res.phi_dominant:.4f} "
                f"(por debajo de ρₘ={sf_res.phi_null:.4f}: la dirección del "
                f"contraste es la buena).")

    # SIN RAÍZ REAL POSITIVA — BUG-0215. Shin-Fuller sólo mira raíces reales
    # positivas: d trata de una raíz en +1. Si el AR no tiene ninguna, no hay
    # estadístico —calcularlo sobre una raíz negativa no significa nada— y en
    # f=0 decide sólo el DCD. Una raíz cerca de −1 recibe una nota, sin número.
    sf_sin_positiva = sf_res is None and "raíz real positiva" in sf_motivo
    if sf_sin_positiva:
        lines.append("\n**Shin-Fuller (no estacionariedad AR)** — no aplica: el "
                     "AR no tiene raíz real positiva; en f=0 decide el DCD.")
        try:
            import numpy as _npr
            _neg = []
            for _f in (model.ar or []):
                for _z in _npr.roots([-c for c in reversed(list(_f))] + [1.0]):
                    if abs(_z.imag) <= 1e-8 * max(1.0, abs(_z.real)) and _z.real < 0:
                        _neg.append(1.0 / float(_z.real))
            _cerca = [p for p in _neg if p <= -0.9]
            if _cerca:
                lines.append(
                    f"  ℹ Raíz real en φ̂={min(_cerca):+.4f} (frecuencia π): "
                    "una raíz tan cerca de −1 es el factor (1 + B) de Nyquist "
                    "y no tiene nada que ver con `d`. Lo que le corresponde son "
                    "los contrastes en Nyquist (MEG / DCD en π), no éste.")
        except Exception as _ne:                        # BUG-0160: no en silencio
            import sys as _sys
            print(f"⚠ [art] nota de la raíz negativa (Nyquist): "
                  f"{type(_ne).__name__}: {_ne}", file=_sys.stderr)

    # DCD
    if dcd_res:
        lines.append("\n**DCD — no invertibilidad MA regular** (H₀: θ=1)")
        for r in dcd_res:
            c5 = r._crit['5%']
            verdict = "Invertible ✓" if r.lr >= c5 else "No invertible ✗"
            lines.append(f"- Factor {r.factor_index+1}: θ̂={r.coef_free:+.4f}, "
                         f"LR={r.lr:.3f} (crít 5%={c5:.2f}) → {verdict}")
            contrastes.append(_fila_contraste(
                "DCD", "H₀: θ=1", r.lr, verdict, crit=r._crit,
                factor=r.factor_index + 1, estimacion=r.coef_free,
                n=getattr(r, "n", None)))

    # DCD del MA estacional — el lado B2 del par que adjudica la ruta estacional
    # (el MEG es el lado B1). Su ley es la de DCD Tabla 3.2, no la de `dcd()`.
    if dcds_res:
        _s = int(getattr(model.series, "freq", 1) or 1)
        lines.append(f"\n**DCD — no invertibilidad MA estacional** (H₀: Θ=1, "
                     f"ley DCD Tabla 3.2, s={_s})")
        for r in dcds_res:
            c5 = r._crit['5%']
            if r.lr >= c5:
                verdict = (f"Invertible ✓ — la ∇{_s} es GENUINA "
                           "(estacionalidad estocástica)")
            else:
                verdict = (f"En la frontera ✗ — la (1 − ΘB^{_s}) cancela la "
                           f"(1 − B^{_s}): la ∇{_s} SOBRA (estacionalidad "
                           "determinista, ruta B1)")
            lines.append(f"- Factor {r.factor_index+1}: Θ̂={r.coef_free:+.4f}, "
                         f"LR={r.lr:.3f} (crít 5%={c5:.2f}) → {verdict}")
            contrastes.append(_fila_contraste(
                "DCD_s", f"H₀: Θ=1 (MA estacional, s={_s})", r.lr, verdict,
                crit=r._crit, factor=r.factor_index + 1,
                estimacion=r.coef_free, n=getattr(r, "n", None)))

    # DCD sobre-diferenciación regular — confirmatorio del ORDEN DE INTEGRACIÓN
    # (distinto del DCD estándar de arriba: impone ∇ extra + testigo MA(1) θ⁰=+0.85).
    # BUG-0235: desde d=2 no hay candidato ∇³, y se dice por qué.
    if od_res is None and _d >= D_MAX_REGULAR:
        lines.append(
            f"\n**DCD sobre-diferenciación regular** — no se contrasta desde "
            f"d={_d}: con la regla de un paso d no sube de {D_MAX_REGULAR}, y una "
            "tercera diferencia no es una hipótesis. La duda de este modelo es la "
            "de ABAJO —¿sobraba la última ∇?—, y su par cruza dos modelos: el DCD "
            "de subdiferenciación de éste y el Shin-Fuller del modelo en "
            f"d={_d - 1}"
            + (" (más abajo)." if modelo_d_menos_1 is not None else
               " (`formal_tests(..., modelo_d_menos_1=<.pre en d−1>)`)."))
    # BUG-0232 / BUG-0236: un LR que no es un estadístico no da veredicto, y no
    # entra en el par: el bloque lo dice y el lado se trata como ausente.
    od_nc = None
    if od_res is not None and not od_res.calculable:
        od_nc, od_res = od_res, None
        lines.append("\n**DCD sobre-diferenciación regular** — confirmatorio del "
                     "orden de integración (testigo θ⁰=+0.85, H₀: θ=1, ley s=1)")
        lines.append(f"- θ̂={od_nc.coef_free:+.4f} → **no calculable**: "
                     f"{od_nc.motivo_no_calculable or 'LR no finito o negativo'}. "
                     "Este lado NO da veredicto sobre d.")
        contrastes.append(_fila_contraste(
            "DCD sobrediferenciación", "H₀: θ=1 (testigo θ⁰=+0.85, ley s=1)",
            od_nc.lr,
            "no calculable: "
            + (od_nc.motivo_no_calculable or "LR no finito o negativo"),
            crit=od_nc._crit, estimacion=od_nc.coef_free,
            n=getattr(od_nc, "n", None)))
    if od_res is not None:
        c5 = od_res._crit['5%']
        # BUG-0055. El titular decía «→ considerar d+1 ✗» en negrita y tres
        # párrafos más abajo el mismo bloque explicaba que ese lado NO da
        # veredicto sobre d: crítico subestimado con deterministas resonantes,
        # sin par confirmatorio, y el contraste de sub-diferenciación diciendo
        # «d confirmado por abajo ✓» a continuación. El contenido correcto
        # estaba; la JERARQUÍA VISUAL trabajaba en su contra, y un titular
        # invita a leer sólo el titular. Pasó en esta réplica: se adoptó un d=2
        # sobre RATIO que hubo que retractar.
        #
        # Ahora las salvedades se calculan ANTES y el titular las lleva dentro.
        # Un veredicto no puede afirmar lo que el párrafo siguiente retira.
        _n_det   = len(model.interventions or [])
        # BUG-0011: no todos los deterministas pesan igual en f=0. Los
        # armónicos no resuenan con la raíz unitaria de frecuencia cero; los de
        # baja frecuencia (escalón, rampa…) sí pueden, como la media —que el
        # candidato no lleva: la ∇ extra la elimina—.
        _armon = sum(1 for i in (model.interventions or [])
                     if getattr(i, "type", "") in ("cos", "sin", "alter"))
        _otros = _n_det - _armon
        _sin_par = sf_res is None
        _salvedades = bool(_n_det) or _sin_par

        if od_res.lr < c5:
            verdict = _texto_sobredif_no_rechaza(od_res)        # BUG-0236
        elif _salvedades:
            _por = []
            if _otros:
                _por.append("el crítico impreso puede estar SUBESTIMADO "
                            "(deterministas de baja frecuencia, resonantes en "
                            "f=0)")
            elif _armon:
                _por.append(f"el crítico impreso es algo bajo (≈"
                            f"{_CRIT_ARMONICOS_F0:.2f} con armónicos, n=216)")
            if _sin_par:
                _por.append("falta el lado AR del par")
            verdict = ("testigo invertible → **este lado, POR SÍ SOLO, apuntaría "
                       "a d+1 — pero NO es concluyente**: " + " y ".join(_por) +
                       ". Lee los avisos de abajo ANTES de mover `d`")
        else:
            verdict = ("testigo invertible → raíz unitaria regular genuina → "
                       "este lado apunta a d+1 (⚠ un solo lado: confírmalo con "
                       "el par en f=0, más abajo)")
        lines.append("\n**DCD sobre-diferenciación regular** — confirmatorio del orden "
                     "de integración (testigo θ⁰=+0.85, H₀: θ=1, ley s=1)")
        lines.append(f"- θ̂={od_res.coef_free:+.4f}, LR={od_res.lr:.3f} "
                     f"(crít 5%={c5:.2f}) → {verdict}")
        contrastes.append(_fila_contraste(
            "DCD sobrediferenciación", "H₀: θ=1 (testigo θ⁰=+0.85, ley s=1)",
            od_res.lr, verdict, crit=od_res._crit,
            estimacion=od_res.coef_free, n=getattr(od_res, "n", None)))
        # QUÉ QUEDA EN EL CANDIDATO — BUG-0215. El testigo se estima sobre
        # ∇^(d+1) con el AR del modelo base DENTRO (reestimado), su MA regular
        # sustituido por el testigo y sin media. Así que θ̂ es la persistencia
        # de ∇^d y que ESE AR no explica, y cambia con el modelo base: sobre
        # Salamanca, 0,93 con el AR(4) y 0,81 con el ARMA(1,1). El texto decía
        # «medido sin AR» —que era de la validación de fue, no de esta
        # corrida— y se leía como si el testigo no dependiera del AR.
        # Los coeficientes LIBRES: el AR(1) fijado en cero que escribe
        # `_write_inp` cuando no hay ARMA (fue/BUG-0013) no es un AR.
        def _libres(fs, frees):
            return sum(sum(1 for j in range(len(f))
                           if not frees or i >= len(frees) or frees[i][j])
                       for i, f in enumerate(fs or []))
        _p_ar = _libres(model.ar, model.ar_free)
        # BUG-0243: un MA(q≥2) ya no se sustituye, se conserva junto al testigo.
        _maq = [len(f) for f in (model.ma or []) if len(f) >= 2]
        _n_ma = _libres([f for f in (model.ma or []) if len(f) == 1],
                        [fl for f, fl in zip(model.ma or [], model.ma_free or [])
                         if len(f) == 1] if model.ma_free else None)
        lines.append(
            f"  ℹ Candidato: ∇^{int(getattr(model, 'd', 0)) + 1}"
            + (f", con el AR regular del modelo (AR({_p_ar}), reestimado) dentro"
               if _p_ar else ", sin AR regular")
            + (f", su MA regular ({_n_ma} coef.) sustituido por el testigo"
               if _n_ma else "")
            + "".join(f", su MA({q}) conservado (reestimado) junto al testigo"
                      for q in _maq)
            + ", sin media. θ̂ mide la persistencia de ∇^d y que "
            + ("ESE AR no explica: depende del modelo base, y sobre otro AR "
               "sale otro θ̂." if _p_ar else "nada más explica.")
        )

        # BUG-0038: estos dos avisos vivían DENTRO del bloque del par
        # confirmatorio, y el par sólo se forma cuando Shin-Fuller es aplicable —
        # es decir, cuando el modelo tiene AR regular libre. Un modelo SIN AR
        # regular recibía el veredicto "considerar d+1" a pelo, con el crítico de
        # la ley DESNUDA, y sin que nada dijera que ese crítico está mal calibrado
        # para él.
        #
        # Y muerde justo donde más duele: los dos avisos hablan del VEREDICTO DEL
        # DCD, no del par. El primero dice que el crítico impreso es menor que el
        # correcto cuando hay deterministas resonantes con f=0 — un escalón lo es—,
        # así que un LR apenas por encima de 1.94 puede no cruzar el umbral real.
        # El segundo dice que el LR se evalúa donde el perfil de verosimilitud de
        # fue salta. Ninguno de los dos depende de Shin-Fuller.
        #
        # Medido sobre RATIO de la réplica: modelo sin AR regular, con un escalón,
        # LR=2.576 contra un crítico impreso de 1.94. Sin aviso, se lee como
        # "hay una raíz unitaria más" y se toma d=2. Con el aviso, se lee como lo
        # que es: marginal contra un umbral que se sabe subestimado.
        # BUG-0011. Esto citaba el pile-up 0.927 del paper, que es el del
        # modelo con MEDIA, y el candidato no la lleva. Medido con el motor
        # exacto del estudio (research/sf_meg/deterministic_effect.py, f=0,
        # n=216, 4000 réplicas): con sólo armónicos el pile-up es 0.635 y el
        # crítico al 5 % ≈2.15, frente a 1.90 desnudo. Los armónicos no
        # resuenan en f=0; lo que hunde los críticos es la media.
        if _n_det:
            _txt = (f"  ℹ El crítico usado ({c5:.2f}) es el de la ley DESNUDA "
                    "s=1, y el candidato NO lleva media (la ∇ extra la elimina).")
            if _armon:
                _txt += (f" Lleva {_armon} armónicos, que no resuenan en f=0: "
                         "medido con el motor exacto del estudio (n=216), el "
                         f"crítico al 5 % sube a ≈{_CRIT_ARMONICOS_F0:.2f}. Un LR "
                         "por encima de eso no se explica por el crítico.")
            if _otros:
                _txt += (f" Lleva {_otros} determinista(s) de baja frecuencia "
                         "(escalón, rampa, impulso…), que SÍ pueden resonar en "
                         "f=0 como la media; su efecto sobre el crítico no está "
                         "medido. Un LR apenas por encima del impreso NO es "
                         "evidencia de d+1.")
            lines.append(_txt)
        # BUG-0011. Aquí se avisaba de que ℓ(θ=1) la calcula fue «justo donde
        # su perfil da un salto errático». Medido contra la verosimilitud exacta
        # bandeada del estudio (research/sf_meg/validate_f0_boundary.py): en
        # 500 simulaciones bajo H₀ con los armónicos, y en el IPC_ES real
        # (LR 18.638 con los dos), fue y el motor exacto COINCIDEN. El LR no es
        # un artefacto de cálculo: un θ̂ cerca de 1 pero invertible es
        # persistencia real de ∇^d y.
        if abs(abs(od_res.coef_free) - 1.0) > 1e-6:
            lines.append(
                "  ℹ θ̂ se queda dentro, cerca de la frontera: ∇^d y es "
                "PERSISTENTE, no un error de cálculo (ℓ(θ=1) de fue coincide con "
                "la verosimilitud exacta del estudio; esa validación se hizo "
                "sobre candidatos SIN AR). Esa persistencia es la que el par en "
                "f=0 tiene que leer."
                # BUG-0248: `model.ar` es [[0.0]] fijo cuando no hay ARMA; lo
                # que cuenta son los coeficientes libres, como en la línea del
                # candidato de arriba.
                + ("" if not _p_ar else
                   " Este candidato lleva el AR del modelo, y con AR esa "
                   "validación de fue no está hecha."))
        if sf_res is None:
            lines.append(
                "  ⚠ **Sin par confirmatorio.** "
                + ("Este modelo no tiene ninguna raíz AR **real** que aislar "
                   "—su AR es un par conjugado—, y la reparametrización de "
                   "Shin-Fuller (m − ρ)·A(m) exige ρ real. Una raíz compleja "
                   "cerca del círculo unidad es no estacionariedad en ω≠0: eso "
                   "lo contrastan el MEG y el DCD_f."
                   if "raíz REAL" in sf_motivo else
                   "El AR de este modelo no tiene raíz real positiva, así que "
                   "Shin-Fuller no aplica y en f=0 decide sólo este DCD."
                   if sf_sin_positiva else
                   "Este modelo no tiene AR regular libre, así que Shin-Fuller "
                   "no es aplicable.")
                + (" El lado AR —la nula opuesta— no está disponible "
                   "DIRECTAMENTE, y los contrastes de frontera se leen en "
                   "pareja. Se recupera abajo por sobreajuste."
                   if (sf_sobre is not None and sf_sobre.convergido) else
                   " El lado AR —la nula opuesta— no existe en esta corrida, así "
                   "que el veredicto de arriba es UN SOLO lado, y los contrastes "
                   "de frontera se leen en pareja. Antes de mover `d`, estima el "
                   "candidato d+1 y compáralo por diagnosis y criterios de "
                   "información."))
            if (sf_sobre is not None and sf_sobre.convergido
                    and sf_sobre.sin_raiz_positiva):
                # BUG-0242: la raíz recuperada es negativa. No hay Φ̂₁ᵤ —sobre una
                # raíz negativa no significaría nada (BUG-0215)—, pero sí lectura.
                lines += [
                    "",
                    f"  **Lado AR recuperado por SOBREAJUSTE** (rama de "
                    f"diagnóstico, no un modelo): estimado un "
                    f"AR({sf_sobre.p_ampliado}) en lugar del "
                    f"AR({sf_sobre.p_original}), su raíz real sale NEGATIVA "
                    f"(φ̂={sf_sobre.phi_real:+.4f}), lejos de ρ=+1. No hay "
                    "Φ̂₁ᵤ —Shin-Fuller no contrasta una raíz negativa—, pero la "
                    "lectura existe: el AR ampliado tuvo sitio para una raíz "
                    "cerca de +1 y no la puso, así que **el lado AR no apoya d+1**.",
                    f"  - ΔAIC del sobreajuste = {sf_sobre.delta_aic:+.2f}"
                    + ("  → la raíz añadida **no compra nada**: es espuria."
                       if sf_sobre.la_raiz_parece_espuria else
                       "  → el AR ampliado mejora, pero no con una raíz en f=0."),
                    "  ⚠ **No adoptes este modelo.** Existe para poder preguntar.",
                ]
                contrastes.append(_fila_contraste(
                    "Shin-Fuller (sobreajuste)", "H₀: ρ=1 sobre el AR(p+1)",
                    None,
                    "sin Φ̂₁ᵤ: la raíz real recuperada es negativa; el lado AR "
                    "no apoya d+1", nombre="Φ̂₁ᵤ",
                    estimacion=sf_sobre.phi_real,
                    p_original=sf_sobre.p_original,
                    p_ampliado=sf_sobre.p_ampliado,
                    delta_aic=sf_sobre.delta_aic))
            elif sf_sobre is not None and sf_sobre.convergido:
                _s = sf_sobre.sf
                _v = ("estacionario ✓ — d basta por el lado AR" if _s.stationary
                      else "**raíz unitaria → d+1** por el lado AR")
                lines += [
                    "",
                    f"  **Lado AR recuperado por SOBREAJUSTE** (rama de "
                    f"diagnóstico, no un modelo): estimado un "
                    f"AR({sf_sobre.p_ampliado}) en lugar del "
                    f"AR({sf_sobre.p_original}), su factorización sí ofrece una "
                    f"raíz real (φ̂={sf_sobre.phi_real:.4f}) y sobre ella el "
                    f"contraste existe.",
                    f"  - Φ̂₁ᵤ={_s.phi_1u:.3f} (crít 5%={_s.crit_5pct:.2f}) → {_v}",
                    f"  - ΔAIC del sobreajuste = {sf_sobre.delta_aic:+.2f}"
                    + ("  → la raíz añadida **no compra nada**: es espuria, que "
                       "es lo esperado si no hay raíz unitaria."
                       if sf_sobre.la_raiz_parece_espuria else
                       "  → el AR ampliado **mejora**, lo que apunta a que la "
                       "raíz añadida captura algo real."),
                    "  ⚠ **No adoptes este modelo.** Existe para poder preguntar; "
                    "su última raíz es espuria por construcción cuando no hay "
                    "raíz unitaria. Con esto el par queda recuperado: DCD por el "
                    "lado MA, y este contraste por el lado AR.",
                ]
                contrastes.append(_fila_contraste(
                    "Shin-Fuller (sobreajuste)",
                    f"H₀: ρ≈1−4/n={_s.phi_null:.4f} sobre el AR(p+1)",
                    _s.phi_1u, _v, nombre="Φ̂₁ᵤ",
                    crit={"10%": _s.crit_10pct, "5%": _s.crit_5pct,
                          "1%": _s.crit_1pct},
                    gl=_s.df, n=_s.n, estimacion=sf_sobre.phi_real,
                    p_original=sf_sobre.p_original,
                    p_ampliado=sf_sobre.p_ampliado,
                    delta_aic=sf_sobre.delta_aic))

    # BUG-0045: el lado `d−1`. Shin-Fuller y el DCD de sobrediferenciación
    # miran los DOS hacia arriba —«¿basta d, o hace falta d+1?»— y ninguno
    # pregunta si con d−1 habría bastado, que es justo la duda cuando la tabla
    # ADF/KPSS recomienda una d menor que la adoptada.
    # BUG-0224 / 0232 / 0236 / 0243: el veredicto ya no sale sólo de `lr < crít`
    # — ver `_estado_subdif` —, y el bloque dice de dónde sale el testigo y qué
    # hizo el AR del restringido, que es lo que permite leer el LR.
    ud_estado = _estado_subdif(ud_res) if ud_res is not None else None
    if ud_res is not None:
        lines.append("\n**DCD sub-diferenciación regular** — ¿sobraba la ÚLTIMA "
                     "diferencia? (H₀: θ=1, ley s=1)")
        lines.append(f"- {_texto_subdif(ud_res)}")
        contrastes.append(_fila_contraste(
            "DCD subdiferenciación", "H₀: θ=1 (ley s=1)", ud_res.lr,
            _texto_subdif(ud_res), crit=ud_res._crit,
            estimacion=ud_res.coef_free,
            n=getattr(ud_res, "n", None), estado=ud_estado))
        if getattr(ud_res, "testigo", ""):
            lines.append(f"  ℹ Testigo: {ud_res.testigo}.")
        if ud_res.phi_restringido is not None and ud_res.calculable:
            if ud_res.ar_acotado:
                lines.append(
                    f"  ℹ Con θ=1 —el modelo en d−1— el AR libre se iba a "
                    f"φ̂={ud_res.phi_restringido:.4f}, en ρₘ={ud_res.rho_m:.4f} o "
                    "por encima: (1 − φB) con φ → 1 es otra vez (1 − B), y "
                    "reconstruía la ∇ que el MA acaba de cancelar. Se acota en "
                    "ρₘ, el umbral de Shin-Fuller, y el LR es contra «d−1 con un "
                    "AR estacionario» (BUG-0224). Por eso no es el LR de la "
                    "frontera sola: suma la distancia del AR a ρₘ.")
            else:
                lines.append(
                    f"  ℹ AR del restringido (el modelo en d−1): raíz real "
                    f"dominante φ̂={ud_res.phi_restringido:.4f}, por debajo de "
                    f"ρₘ={ud_res.rho_m:.4f}: no reconstruye la ∇.")

    # ── EL PAR CONFIRMATORIO EN f=0 ───────────────────────────────────────
    # Shin-Fuller y el DCD de sobrediferenciación tienen nulas OPUESTAS y
    # acotan la banda de cuasi-cancelación. Su desacuerdo no es una
    # contradicción a resolver eligiendo uno: ES el diagnóstico de que se está
    # en esa banda (SF_MEG, tabla `tab:compare`). Reportarlos por separado
    # invitaba a leer «considera d+1» como una conclusión.
    quasi_cancellation = False
    # BUG-0215: en qué sentido discrepa el par, para que el CIERRE lo lea —
    # «sf_d+1» (SF no rechaza, el DCD dice que basta) o «dcd_d+1» (SF dice que
    # basta, el DCD pide d+1). None si coinciden o el testigo está fuera del eje.
    par_discrepa = None
    if sf_res is not None and od_res is not None:
        od_says_more = od_res.lr >= od_res._crit['5%']
        sf_says_enough = sf_res.stationary
        lines.append("\n**Par confirmatorio en f=0** — dos contrastes con nulas "
                     "opuestas sobre el mismo orden de integración")
        lines.append(f"- lado AR (Shin-Fuller, H₀: ρ=1): "
                     f"{'d basta ✓' if sf_says_enough else 'raíz unitaria → d+1'}")
        lines.append(f"- lado MA (DCD sobrediferenciación, H₀: θ=1): "
                     f"{'raíz genuina → d+1' if od_says_more else 'la ∇ extra sobra → d basta ✓'}")
        # BUG-0069. El aviso de «testigo fuera del eje» vivía DENTRO de la rama
        # de discrepancia, y estar fuera del eje no depende de que los dos lados
        # discrepen: un testigo en θ̂<0 mide Nyquist tanto si coinciden como si
        # no. Es más, coincidir con el lado MA midiendo otra frecuencia es PEOR
        # que discrepar — es un acuerdo que no significa lo que parece.
        #
        # Se vio al corregir Shin-Fuller (BUG-0065): sobre el caso sintético I(1)
        # de BUG-0022, con SF ya diciendo lo correcto los dos lados pasaron a
        # coincidir, el testigo siguió en θ̂=−0.5702 y el aviso desapareció.
        fuera_del_eje = od_res.coef_free < 0.0
        if fuera_del_eje and sf_says_enough == (not od_says_more):
            lines += [
                "",
                f"  ⚠ **El testigo se salió del eje f=0.** θ̂="
                f"{od_res.coef_free:+.4f} es NEGATIVO: su raíz apunta a B=−1, así "
                f"que mide la frecuencia de Nyquist, no la frecuencia cero. "
                f"Está a {1.0 - od_res.coef_free:.4f} de la frontera θ=+1 — no es "
                f"la banda de cuasi-cancelación, es otro eje. Los dos lados "
                f"coinciden, pero el MA lo hace midiendo OTRA frecuencia: es un "
                f"acuerdo que no significa lo que parece.",
                "  **El lado MA no es interpretable como veredicto sobre d** en "
                "esta corrida. Vuelve a correrlo sobre la línea base determinista "
                "(armónicos, SIN ARMA regular compitiendo), que es donde el "
                "testigo aísla f=0.",
            ]

        if sf_says_enough != (not od_says_more):
            # BUG-0022: el testigo de sobrediferenciación sólo mide f=0 mientras
            # se mantenga en el eje POSITIVO. Si θ̂ < 0 su raíz apunta a B=−1 y
            # está midiendo NYQUIST, no la frecuencia cero — el propio
            # `dcd_overdiff_regular` lo documenta como el modo de fallo que la
            # inicialización en +0.85 pretende evitar. Cuando esa salvaguarda no
            # sujeta al testigo, el lado MA NO es una lectura de f=0 y no se
            # puede emparejar con Shin-Fuller. Antes se calculaba la distancia a
            # la frontera como abs(1-abs(θ̂)), lo que borraba el signo y
            # presentaba un testigo fugado como si estuviera en la banda de
            # cuasi-cancelación (r≈0.90–0.95).
            dist = 1.0 - od_res.coef_free          # distancia CON signo a θ=+1
            if od_res.coef_free < 0.0:
                lines += [
                    "",
                    f"  ⚠ **El testigo se salió del eje f=0.** θ̂="
                    f"{od_res.coef_free:+.4f} es NEGATIVO: su raíz apunta a B=−1, "
                    f"así que mide la frecuencia de Nyquist, no la frecuencia "
                    f"cero. Está a {dist:.4f} de la frontera θ=+1 — no es la "
                    "banda de cuasi-cancelación, es otro eje.",
                    "  **El lado MA no es interpretable como veredicto sobre d** "
                    "en esta corrida, y su LR no es un contraste de frontera "
                    "calibrado a esa distancia. Vuelve a correrlo sobre la línea "
                    "base determinista (armónicos, SIN ARMA regular compitiendo), "
                    "que es donde el testigo aísla f=0.",
                    "  Lectura directa que sí vale: si ∇^d y tiene ACF(1) "
                    "claramente POSITIVA, la diferencia no sobra.",
                ]
            elif not sf_says_enough:
                # EL OTRO SENTIDO — BUG-0215. Shin-Fuller NO rechaza la raíz
                # unitaria y el testigo se apila en θ=+1: la ∇ extra sobra. Esta
                # rama caía en la de abajo, y con θ̂≈1 la distancia es ≈0, así que
                # se afirmaba la banda de cuasi-cancelación con el texto al revés
                # —«el lado MA detecta r<1 y el lado AR ve un proceso casi
                # estacionario»—, que es justo lo contrario de lo que dicen.
                par_discrepa = "sf_d+1"
                _pd = getattr(sf_res, "phi_dominant", None)
                en_la_banda = dist <= BANDA_CUASI_CANCELACION
                quasi_cancellation = en_la_banda
                lines += [
                    "",
                    "  ⚠ **DISCREPAN: NINGUNO rechaza su nula.** El lado AR "
                    "(Shin-Fuller) **no rechaza** la raíz unitaria"
                    + (f" (raíz dominante φ̂={_pd:.4f})" if _pd is not None else "")
                    + " y por eso apunta a d+1; el lado MA **no rechaza** θ=1 "
                    f"(θ̂={od_res.coef_free:+.4f}, LR={od_res.lr:.3f} < "
                    f"{od_res._crit['5%']:.2f}): la ∇ extra se cancela y d basta.",
                ]
                if en_la_banda:
                    lines += [
                        f"  Con el testigo a {dist:.4f} de la frontera es la "
                        "**banda de cuasi-cancelación** vista desde el lado sin "
                        "potencia: el AR (1 − φ̂B) sobre ∇^d y la ∇ extra con su "
                        "(1 − θ̂B) son casi la misma representación, y son "
                        "**equivalentes en previsión**. Un no-rechazo de "
                        "Shin-Fuller no demuestra la raíz unitaria.",
                        "  **No subas `d` con esta evidencia**: decide por "
                        "parsimonia (quédate con la actual) o comparando "
                        "previsiones fuera de muestra.",
                    ]
                else:
                    lines += [
                        f"  Con el testigo a {dist:.4f} de la frontera NO es la "
                        "banda de cuasi-cancelación. Un no-rechazo de "
                        "Shin-Fuller no demuestra la raíz unitaria: antes de "
                        "mover `d`, estima el candidato d+1 y compáralo por "
                        "diagnosis y criterios de información.",
                    ]
            else:
                par_discrepa = "dcd_d+1"
                # BUG-0024. La banda de cuasi-cancelación se afirmaba SÓLO porque
                # los dos lados discreparan, sin mirar nunca a qué distancia de
                # la frontera está el testigo. Y el rótulo que emite es concreto:
                # «r≈0.90–0.95 en la tabla del paper», que exige una distancia de
                # 0.05–0.10. Medido: con θ̂=+0.7780 (distancia 0.222) el informe
                # afirmaba igualmente esa banda y la equivalencia en previsión.
                #
                # En `tab:compare` la familia es N = φ_f(B)⁻¹ θ_f(B;r)a y **r es
                # el módulo del factor MA** — en el caso regular |θ̂|, que el
                # código tiene delante en `od_res.coef_free` y no consultaba.
                #
                # Es la misma especie que BUG-0022 un escalón más abajo: allí se
                # borraba el SIGNO del testigo, aquí se ignoraba su MAGNITUD.
                en_la_banda = dist <= BANDA_CUASI_CANCELACION
                quasi_cancellation = en_la_banda
                if en_la_banda:
                    lines += [
                        "",
                        f"  ⚠ **DISCREPAN, y eso es el diagnóstico.** Con θ̂="
                        f"{od_res.coef_free:+.4f} el testigo está a "
                        f"{dist:.4f} de la frontera: es la "
                        "**banda de cuasi-cancelación** (r≈0.90–0.95 en la tabla "
                        "del paper), donde el lado MA detecta que r<1 y el lado "
                        "AR ve un proceso casi estacionario. Los dos tienen "
                        "razón.",
                        "  En esa banda las representaciones son **equivalentes "
                        "en previsión**, así que la decisión no se toma con estos "
                        "estadísticos: se toma por parsimonia, o comparando "
                        "previsiones fuera de muestra.",
                        "  **No leas «considerar d+1» como una conclusión.**",
                    ]
                else:
                    lines += [
                        "",
                        f"  ⚠ **DISCREPAN, y NO es la banda de cuasi-cancelación.** "
                        f"Con θ̂={od_res.coef_free:+.4f} el testigo está a "
                        f"{dist:.4f} de la frontera θ=+1, y la banda del paper "
                        f"(r≈0.90–0.95) exige una distancia de "
                        f"{BANDA_CUASI_CANCELACION:.2f} o menos. Aquí los dos "
                        f"lados discrepan por otra razón, y el desacuerdo NO es "
                        f"el diagnóstico.",
                        "  Sin la banda, tampoco vale la equivalencia en "
                        "previsión: las dos representaciones difieren de verdad. "
                        "Antes de mover `d`, estima el candidato rival y "
                        "compáralo por diagnosis y criterios de información.",
                        "  Causas que hay que descartar en este orden: modelo "
                        "todavía inadecuado (los contrastes no son legibles), "
                        "y deterministas de baja frecuencia (escalones) que "
                        "pueden subir el crítico real del lado MA.",
                    ]
        else:
            # BUG-0069: con el testigo fuera del eje, «coinciden» no confirma
            # nada — uno de los dos está midiendo otra frecuencia, y afirmarlo
            # contradice el aviso que acaba de imprimirse tres líneas antes.
            if fuera_del_eje:
                lines.append("  ⚠ Coinciden, pero NO es confirmación: el lado MA "
                             "está midiendo Nyquist (ver arriba). Queda el lado "
                             "AR solo.")
            else:
                lines.append("  ✓ Los dos coinciden: el orden de integración no "
                             "está en la banda ambigua.")
            # BUG-0045: esa frase afirmaba más de lo que los dos contrastes
            # sostenían — ambos miran hacia d+1. Acotarlo por los dos lados
            # requiere el de sub-diferenciación.
            if ud_res is not None:
                if ud_estado == "genuina":
                    lines.append("  ✓ Y acotado por ABAJO: la última ∇ es genuina "
                                 "(sub-diferenciación LR="
                                 f"{ud_res.lr:.3f} ≥ {ud_res._crit['5%']:.2f}), "
                                 "así que d−1 no habría bastado. Las dos "
                                 "direcciones cierran sobre la misma d.")
                elif ud_estado == "cancelada":
                    lines.append("  ⚠ **Pero por ABAJO no cierra:** el testigo de "
                                 "sub-diferenciación se apila en θ=+1 (LR="
                                 f"{ud_res.lr:.3f} < {ud_res._crit['5%']:.2f}), "
                                 "o sea que la última ∇ está cancelada y con d−1 "
                                 "bastaba. El orden de integración NO está fijado: "
                                 "estima el candidato d−1 y compáralo por "
                                 "diagnosis y criterios de información.")
                else:
                    lines.append("  ⚠ **Por ABAJO no hay veredicto:** el DCD de "
                                 "sub-diferenciación "
                                 + ("no es calculable" if ud_estado == "no_calculable"
                                    else "no es concluyente")
                                 + " (ver arriba). El orden queda acotado sólo "
                                 "por arriba.")
            else:
                lines.append("  ℹ Sólo por arriba: no se pudo contrastar si con "
                             "d−1 habría bastado, así que esta conclusión acota "
                             "el orden por un lado.")

    # BUG-0070. La cota INFERIOR vivía sólo dentro del bloque del par, que
    # requiere Shin-Fuller. Pero el lado d−1 no depende de él: lo da el DCD de
    # sub-diferenciación por su cuenta. Sin par --sin AR libre, o con un AR de
    # raíces complejas donde SF no aplica-- se perdía una conclusión que sí
    # estaba calculada, justo en los modelos donde más falta hace, porque son los
    # que se quedan con un solo lado.
    # BUG-0235: con el modelo en d−1 dado, el par cruzado (más abajo) es la
    # lectura de la cota inferior; repetirla aquí «sin par» la contradecía.
    _hay_cruzado = (modelo_d_menos_1 is not None
                    and int(getattr(modelo_d_menos_1, "d", -1) or 0) == _d - 1)
    if (ud_res is not None and not (sf_res is not None and od_res is not None)
            and not _hay_cruzado):
        c5u = ud_res._crit['5%']
        _sin_lado_ar = not (sf_sobre is not None and sf_sobre.convergido)
        lines.append("\n**Cota inferior del orden de integración**"
                     + (" (sin par: el lado AR no está disponible)"
                        if _sin_lado_ar else
                        " (el lado AR está arriba, recuperado por sobreajuste)"))
        if ud_estado == "genuina":
            lines.append(f"  ✓ Queda acotado por ABAJO: la última ∇ es genuina "
                         f"(sub-diferenciación LR={ud_res.lr:.3f} ≥ {c5u:.2f}), "
                         f"así que d−1 no habría bastado.")
        elif ud_estado == "cancelada":
            lines.append(f"  ⚠ Pero por ABAJO no cierra: el testigo se apila en θ=+1 "
                         f"(LR={ud_res.lr:.3f} < {c5u:.2f}), o sea que la última "
                         f"∇ está cancelada y con d−1 bastaba. Estima el "
                         f"candidato d−1 y compáralo.")
        else:
            lines.append("  ⚠ Por ABAJO no hay veredicto: el DCD de "
                         "sub-diferenciación "
                         + ("no es calculable" if ud_estado == "no_calculable"
                            else "no es concluyente") + " (ver arriba).")

    # ── EL PAR DE LA FRONTERA d−1/d, CRUZANDO DOS MODELOS — BUG-0235 ─────────
    # El lado MA es el DCD de subdiferenciación de ESTE modelo; el lado AR, el
    # Shin-Fuller del modelo en d−1. `formal_tests` mira un solo modelo y no
    # podía formarlo: el analista lo leía a mano (Villaverde). Tabla de verdad
    # de docs/ARBOL-orden-de-integracion.md §1 y §6.
    par_cruzado = None
    if modelo_d_menos_1 is not None and ud_res is not None:
        _d1 = int(getattr(modelo_d_menos_1, "d", -1) or 0)
        lines.append(f"\n**Par de la frontera {_d - 1}/{_d}** — cruza dos modelos: "
                     f"el DCD de subdiferenciación de éste (d={_d}) y el "
                     f"Shin-Fuller del modelo en d={_d - 1}")
        sf1, sf1_txt = None, ""
        if _d1 != _d - 1:
            lines.append(f"  ⚠ El modelo dado tiene d={_d1}, no d={_d - 1}: no "
                         "forma el par con éste.")
        else:
            try:
                sf1 = shin_fuller(modelo_d_menos_1)
                sf1_lado = "basta" if sf1.stationary else "raiz"
                sf1_txt = (f"Φ̂₁ᵤ={sf1.phi_1u:.3f} (crít 5%={sf1.crit_5pct:.2f}), "
                           + ("ρ<1: con d−1 basta"
                              if sf1.stationary else "no rechaza ρ=1: hace falta la ∇"))
                contrastes.append(_fila_contraste(
                    "Shin-Fuller (modelo en d−1)",
                    f"H₀: ρ≈1−4/n={sf1.phi_null:.4f}", sf1.phi_1u,
                    "ρ<1: con d−1 basta" if sf1.stationary
                    else "no rechaza ρ=1: hace falta la ∇",
                    nombre="Φ̂₁ᵤ",
                    crit={"10%": sf1.crit_10pct, "5%": sf1.crit_5pct,
                          "1%": sf1.crit_1pct},
                    gl=sf1.df, n=sf1.n, estimacion=sf1.phi_dominant,
                    phi=list(sf1.phi_free)))
            except Exception as _e1:
                sf1_lado = None
                _so1 = (_try(lambda: shin_fuller_sobreajuste(modelo_d_menos_1), None)
                        if "raíz REAL" in str(_e1) else None)
                if _so1 is not None and _so1.convergido:
                    if _so1.sin_raiz_positiva:
                        sf1_lado = "basta"
                        sf1_txt = (f"por sobreajuste, raíz real recuperada "
                                   f"φ̂={_so1.phi_real:+.4f} (negativa): no apoya "
                                   "otra ∇")
                    else:
                        sf1_lado = "basta" if _so1.sf.stationary else "raiz"
                        sf1_txt = (f"por sobreajuste, Φ̂₁ᵤ={_so1.sf.phi_1u:.3f} "
                                   f"(crít 5%={_so1.sf.crit_5pct:.2f})")
                else:
                    sf1_txt = f"no aplicable ({str(_e1).split(':')[0]})"
            lines.append(f"- lado AR (Shin-Fuller en d={_d - 1}, H₀: ρ=1): {sf1_txt}")
            lines.append(f"- lado MA (DCD subdiferenciación en d={_d}, H₀: θ=1): "
                         + {"genuina": "la ∇ es genuina",
                            "cancelada": "la ∇ está cancelada",
                            "no_concluyente": "no concluyente",
                            "no_calculable": "no calculable"}[ud_estado])
            _ma = {"genuina": "d", "cancelada": "d-1"}.get(ud_estado)
            _ar = {"basta": "d-1", "raiz": "d"}.get(sf1_lado)
            dist_u = 1.0 - ud_res.coef_free
            if _ma is None or _ar is None:
                par_cruzado = "incompleto"
                lines.append("  ⚠ Falta un lado: el par no se forma.")
            elif _ma == _ar == "d":
                par_cruzado = "d"
                lines.append(f"  ✓ Coinciden en d={_d}: la última ∇ es genuina por "
                             "los dos lados.")
            elif _ma == _ar == "d-1":
                par_cruzado = "d-1"
                lines.append(f"  ⚠ Coinciden en d={_d - 1}: la última ∇ sobra por "
                             "los dos lados.")
            elif _ar == "d-1":
                # SF rechaza (d−1 basta) y el DCD también (la ∇ es genuina)
                if dist_u <= BANDA_CUASI_CANCELACION:
                    par_cruzado = "ambiguo"
                    lines.append(
                        f"  ⚠ **Los dos rechazan su nula, con θ̂={ud_res.coef_free:+.4f}"
                        f" a {dist_u:.4f} de la frontera: banda de "
                        "cuasi-cancelación → AMBIGUO.** Los datos no discriminan "
                        f"entre d={_d - 1} y d={_d}; decide la diagnosis, la "
                        "parsimonia o la previsión fuera de muestra.")
                else:
                    par_cruzado = "discrepan"
                    lines.append(
                        f"  ⚠ Los dos rechazan su nula y θ̂={ud_res.coef_free:+.4f} "
                        f"está a {dist_u:.4f} de la frontera: NO es la banda. Las "
                        "dos representaciones difieren de verdad; manda el resto "
                        "de la evidencia (diagnosis, criterios de información).")
            else:
                par_cruzado = "indeterminado"
                lines.append(
                    "  ⚠ Ninguno rechaza su nula: los contrastes no tienen "
                    f"potencia aquí → indeterminado; por parsimonia, d={_d - 1}, "
                    "y dilo.")

    # DCD_f
    if dcd_f_res:
        lines.append("\n**DCD_f — no invertibilidad MA estacional** (H₀: λ₂=−1)")
        for r in dcd_f_res:
            c5 = r._crit['5%']
            verdict = "Invertible ✓" if r.lr >= c5 else "No invertible ✗"
            lines.append(f"- Factor {r.factor_index+1}: coef={r.coef_free:+.4f}, "
                         f"LR={r.lr:.3f} (crít 5%={c5:.2f}) → {verdict}")
            contrastes.append(_fila_contraste(
                "DCD_f", "H₀: λ₂=−1", r.lr, verdict, crit=r._crit,
                factor=r.factor_index + 1, frecuencia=r.freq,
                estimacion=r.coef_free, n=getattr(r, "n", None)))

    # RV
    if rv_res:
        lines.append("\n**RV — frecuencia de AR(2)**")
        for r in rv_res:
            verdict = "No rechaza ✓" if r.pvalue >= 0.05 else "Rechaza ✗"
            lines.append(f"- f̂={r.freq_estimated:.3f}, H₀:f={r.freq_null}: "
                         f"LR={r.lr:.3f}, p={r.pvalue:.4f} → {verdict}")
            # El RV no se lee contra un crítico tabulado sino por su p-valor,
            # χ²(1): `critico` queda vacío y lo que consta es el p.
            contrastes.append(_fila_contraste(
                "RV", f"H₀: f={r.freq_null}", r.lr, verdict, gl=1,
                p_valor=r.pvalue, factor=r.ar_factor_index + 1,
                frecuencia=r.freq_null, estimacion=r.freq_estimated,
                modulo=r.rho))

    # MEG
    stochastic_freqs = []
    if meg_res:
        lines.append("\n**MEG — estacionalidad estocástica** "
                     "(crít. DCD_f Monte Carlo, s=2 dependiente de n en frecuencias "
                     "interiores; s=1 en Nyquist)")
        for r in meg_res:
            _h0_meg = ("H₀: testigo MA_f no invertible (la raíz unitaria "
                       "estacional se cancela: estacionalidad determinista)")
            if r.skipped:
                lines.append(f"- freq={r.freq}: ⚠ **sin contrastar** — {r.reason}")
                contrastes.append(_fila_contraste(
                    "MEG", _h0_meg, None, f"sin contrastar — {r.reason}",
                    frecuencia=r.freq, estado=r.status))
            elif r.dcd_result is None:
                lines.append(f"- freq={r.freq}: {r.status}")
                contrastes.append(_fila_contraste(
                    "MEG", _h0_meg, None, r.status,
                    frecuencia=r.freq, estado=r.status))
            else:
                contrastes.append(_fila_contraste(
                    "MEG", _h0_meg, r.dcd_result.lr, r.status,
                    crit=r.dcd_result._crit, frecuencia=r.freq,
                    estimacion=r.coef_ma_f,
                    n=getattr(r.dcd_result, "n", None), estado=r.status))
                c5 = r.dcd_result._crit['5%']
                lines.append(
                    f"- freq={r.freq}: coef={r.coef_ma_f:.4f}, "
                    f"LR={r.dcd_result.lr:.3f} (crít 5%={c5:.2f}) → **{r.status}**"
                )
                if r.stochastic:
                    stochastic_freqs.append(r.freq)
        if stochastic_freqs:
            lines += [
                "",
                f"  ℹ Frecuencia(s) **estocástica(s)**: {stochastic_freqs}. "
                "Esto significa que el patrón estacional en esas frecuencias cambia "
                "aleatoriamente en el tiempo — no es fijo año a año.",
                "  Acción: en el fichero .inp, activa `ifadf` para esa frecuencia "
                "(raíz unitaria estacional) y elimina los armónicos cos/sin correspondientes. "
                "Reestima y vuelve a diagnosticar.",
            ]
        det_freqs = [r.freq for r in meg_res if not r.stochastic and r.dcd_result]
        if det_freqs:
            lines.append(
                f"  ✓ Frecuencia(s) **determinista(s)**: {det_freqs}. "
                "Los armónicos cos/sin actuales son la especificación correcta."
            )
    elif meg_error is not None:
        lines.append(
            f"\n⚠ **El MEG falló y no hay veredictos**: {meg_error}. "
            "La ausencia de esta sección NO significa que el modelo esté bien "
            "en las frecuencias estacionales — significa que no se miraron."
        )
    elif run_meg and not _meg_suitable(model):
        # BUG-0193: sobre un B2 el MEG no aplica, pero el par tiene su otro
        # lado, y decirlo evita que el silencio se lea como «nada que mirar».
        lines.append(
            "\n*MEG no aplica: requiere D=0 con armónicos cos/sin en el modelo.*"
            + (" *En un modelo con ∇ₛ, el lado B2 del par es el DCD del MA "
               "estacional, arriba.*" if dcds_res else "")
        )

    # BUG-0215: la lista no contaba los DCD de sobre- y sub-diferenciación ni
    # el Shin-Fuller por sobreajuste, así que sobre un (0,1,0) con μ el informe
    # daba el DCD y A CONTINUACIÓN «ningún contraste aplicable». Se cuentan
    # todos los que pueden haberse impreso arriba.
    if (sf_res is None and not dcd_res and not dcds_res and not dcd_f_res
            and not rv_res and not meg_res and od_res is None
            and ud_res is None
            and not (sf_sobre is not None and sf_sobre.convergido)):
        lines.append("*Ningún contraste aplicable a esta especificación.*")

    # Build recommendation
    issues = []
    # BUG-0215: lo que NO pide reformular pero impide cerrar «el modelo es
    # adecuado» — un par que discrepa no es una orden de cambiar nada, y
    # tampoco es una conclusión.
    pendientes = []
    if quasi_cancellation:
        # En la banda, el par NO da una acción sobre d: da un diagnóstico. Emitir
        # "considera d+1" aquí es justo lo que el paper dice que no se haga.
        # BUG-0215: quién dice qué depende del sentido del desacuerdo; la frase
        # fija «SF dice que d basta» lo invertía cuando era SF quien no
        # rechazaba la raíz unitaria.
        _quien = (
            f"Shin-Fuller dice que d basta (Φ̂₁ᵤ={sf_res.phi_1u:.3f}) y el DCD de "
            f"sobrediferenciación dice d+1 (LR={od_res.lr:.3f}). Los dos tienen "
            "razón"
            if par_discrepa == "dcd_d+1" else
            f"Shin-Fuller no rechaza la raíz unitaria (Φ̂₁ᵤ={sf_res.phi_1u:.3f}) "
            f"y el DCD de sobrediferenciación no rechaza θ=1 (LR="
            f"{od_res.lr:.3f}): ninguno de los dos tiene potencia aquí")
        issues.append(
            f"**Banda de cuasi-cancelación en f=0** (θ̂={od_res.coef_free:+.4f}): "
            + _quien + ": es la banda donde las dos representaciones son equivalentes "
            "en previsión. NO cambies d con esta evidencia — decide por "
            "parsimonia (quédate con la actual) o compara previsiones fuera de "
            "muestra. Ver SF_MEG, tabla `tab:compare`."
        )
    elif od_res is not None and od_res.coef_free < 0.0:
        # BUG-0022: testigo fugado al eje de Nyquist. No es "sin problemas".
        issues.append(
            f"**Testigo de sobrediferenciación fuera del eje f=0** "
            f"(θ̂={od_res.coef_free:+.4f} < 0): su raíz apunta a B=−1, mide "
            f"Nyquist y no la frecuencia cero, a {1.0 - od_res.coef_free:.4f} de "
            "la frontera θ=+1. El lado MA no da veredicto sobre d aquí. Repite "
            "el contraste sobre la línea base determinista (sin ARMA regular "
            "compitiendo) y, mientras tanto, decide d por el signo de la ACF(1) "
            "de ∇^d y: positiva ⇒ la diferencia no sobra."
        )
    elif par_discrepa == "sf_d+1":
        # BUG-0215: el DCD dice que la ∇ extra sobra; «considera aumentar d»
        # contradecía la mitad del par que se acababa de imprimir.
        pendientes.append(
            f"**El par en f=0 discrepa**: Shin-Fuller no rechaza la raíz unitaria "
            f"(Φ̂₁ᵤ={sf_res.phi_1u:.3f} ≤ {sf_res.crit_5pct:.2f}) y el DCD de "
            f"sobrediferenciación dice que la ∇ extra sobra (θ̂="
            f"{od_res.coef_free:+.4f}, LR={od_res.lr:.3f}). No es la banda de "
            "cuasi-cancelación. No subas d por Shin-Fuller solo; si quieres "
            "despejarlo, estima el candidato d+1 y compáralo por diagnosis y "
            "criterios de información."
        )
    elif par_discrepa == "dcd_d+1":
        # BUG-0215: discrepan FUERA de la banda (Latina AR(4)) y el cierre
        # decía «no detectan problemas. El modelo es adecuado».
        pendientes.append(
            f"**El par en f=0 discrepa fuera de la banda de cuasi-cancelación**: "
            f"Shin-Fuller dice que d basta (Φ̂₁ᵤ={sf_res.phi_1u:.3f}) y el DCD de "
            f"sobrediferenciación pide d+1 (LR={od_res.lr:.3f}, θ̂="
            f"{od_res.coef_free:+.4f}, a {1.0 - od_res.coef_free:.4f} de la "
            "frontera). El orden de integración no queda fijado: estima el "
            "candidato d+1 y compáralo por diagnosis y criterios de información."
        )
    elif sf_res is not None and not sf_res.stationary and sf_tope:
        # BUG-0235: desde d=2 no se propone d=3.
        pendientes.append(
            f"Shin-Fuller no rechaza la raíz unitaria (Φ̂₁ᵤ={sf_res.phi_1u:.3f} ≤ "
            f"{sf_res.crit_5pct:.2f}), pero con d={_d} no se sube: el AR casi en 1 "
            "es persistencia del modelo. La duda que queda es la frontera de "
            f"abajo: pásale el modelo en d={_d - 1} (`modelo_d_menos_1`)."
        )
    elif sf_res is not None and not sf_res.stationary:
        issues.append(
            f"Shin-Fuller no rechaza H₀ (Φ̂₁ᵤ={sf_res.phi_1u:.3f} ≤ {sf_res.crit_5pct:.2f}): "
            "posible raíz unitaria en el componente AR. Considera aumentar d en 1."
        )
    elif (sf_res is None and od_res is not None
          and od_res.lr >= od_res._crit['5%']
          and not (sf_sobre is not None and sf_sobre.convergido)):
        # Un solo lado apuntando a d+1: el bloque ya dice que no es
        # concluyente, y el cierre no puede decir «adecuado» encima.
        pendientes.append(
            f"El DCD de sobrediferenciación apunta a d+1 (LR={od_res.lr:.3f}) y "
            "no hay lado AR con que emparejarlo: un solo lado no fija d. Estima "
            "el candidato d+1 y compáralo por diagnosis y criterios de "
            "información."
        )
    elif (sf_res is None and od_res is not None
          and od_res.lr >= od_res._crit['5%']):
        # BUG-0242: con el lado AR recuperado por sobreajuste, el cierre lo lee
        # —antes caía a «adecuado» con el DCD pidiendo d+1—. Una raíz recuperada
        # negativa, o un Φ̂₁ᵤ que rechaza, dicen que el lado AR no apoya d+1.
        _ar_basta = (sf_sobre.sin_raiz_positiva or sf_sobre.sf.stationary)
        pendientes.append(
            f"El DCD de sobrediferenciación apunta a d+1 (LR={od_res.lr:.3f}, θ̂="
            f"{od_res.coef_free:+.4f}) y el lado AR, recuperado por sobreajuste, "
            + ("NO lo apoya" + (f" (raíz real recuperada φ̂={sf_sobre.phi_real:+.4f})"
                                if sf_sobre.sin_raiz_positiva else "")
               + ": el par discrepa y d no queda fijado."
               if _ar_basta else "también: los dos lados apuntan a d+1.")
            + " Estima el candidato d+1 y compáralo por diagnosis y criterios de "
            "información."
        )
    # BUG-0232: un lado que no se pudo calcular, o un lado d−1 que no cierra,
    # tampoco deja decir «el modelo es adecuado» — el cierre lee lo que el
    # bloque acaba de imprimir.
    if od_nc is not None:
        pendientes.append(
            "El DCD de sobrediferenciación no es calculable "
            f"({od_nc.motivo_no_calculable or 'LR no finito o negativo'}): el "
            "lado MA de la frontera de arriba no da veredicto.")
    if ud_estado == "cancelada":
        pendientes.append(
            f"Por abajo no cierra: el DCD de subdiferenciación no rechaza θ=1 "
            f"(θ̂={ud_res.coef_free:+.4f}, LR={ud_res.lr:.3f}) y la última ∇ "
            "puede sobrar. Estima el candidato d−1 y compáralo.")
    elif ud_estado in ("no_concluyente", "no_calculable"):
        pendientes.append(
            "El DCD de subdiferenciación "
            + ("no es calculable" if ud_estado == "no_calculable"
               else "no es concluyente")
            + ": la frontera de abajo queda sin veredicto por ese lado.")
    if par_cruzado == "d-1":
        issues.append(
            f"El par de la frontera {_d - 1}/{_d} coincide en d={_d - 1}: la última "
            f"∇ sobra por los dos lados. Estima el modelo en d={_d - 1}.")
    elif par_cruzado in ("ambiguo", "discrepan", "indeterminado"):
        pendientes.append(
            f"El par de la frontera {_d - 1}/{_d} no fija d ({par_cruzado}): ver "
            "el bloque del par.")
    non_invertible_ma = [r for r in dcd_res if r.lr < 1.94]
    for r in non_invertible_ma:
        issues.append(
            f"MA factor {r.factor_index+1} no es invertible (LR={r.lr:.2f} < 1.94): "
            "el factor θ=1 es una raíz unitaria en el polinomio MA. "
            "Considera eliminar ese factor MA o reducir q en 1."
        )
    _s = int(getattr(model.series, "freq", 1) or 1)
    for r in dcds_res:
        if r.lr < r._crit['5%']:
            issues.append(
                f"MA estacional {r.factor_index+1} en la frontera (Θ̂={r.coef_free:+.4f}, "
                f"LR={r.lr:.2f} < {r._crit['5%']:.2f}, DCD Tabla 3.2): la ∇{_s} "
                f"sobra y la estacionalidad es determinista. Vuelve a la ruta B1 "
                f"(D=0 con armónicos cos/sin) y contrasta cada frecuencia con el MEG."
            )
    for freq in stochastic_freqs:
        issues.append(
            f"freq={freq} es estocástica: activa ifadf[{freq}]=1 y elimina "
            f"los armónicos cos/sin de freq={freq}. Reestima."
        )
    # BUG-0010: una frecuencia sin contrastar no puede terminar en "el modelo es
    # adecuado". El veredicto que falta es justo el que nadie va a echar de menos.
    skipped_freqs = [r.freq for r in meg_res if r.skipped]
    if skipped_freqs:
        issues.append(
            f"MEG sin contrastar en freq={skipped_freqs}: el modelo no tiene el "
            "armónico determinista que el contraste necesita como hipótesis nula. "
            "Si se podaron armónicos, corre el MEG sobre la línea base pre-MEG "
            "(todas las frecuencias estacionales deterministas): una t baja en un "
            "armónico es evidencia A FAVOR de estacionalidad estocástica en esa "
            "frecuencia, no de que la frecuencia no exista."
        )
    if meg_error is not None:
        issues.append(
            f"El MEG no pudo ejecutarse ({meg_error}): las frecuencias "
            "estacionales quedan sin contrastar."
        )

    # BUG-0025: una diagnosis que falla no puede terminar en "el modelo es
    # adecuado" — igual que una frecuencia sin contrastar (BUG-0010).
    if _dg_fallos:
        issues.insert(0, (
            "**El modelo aún no es adecuado**, así que estos contrastes se están "
            "leyendo fuera de su etapa: " + "; ".join(_dg_fallos) + ". Cierra el "
            "ciclo (intervenciones y/o ARMA) y repítelos; sus nulas suponen "
            "residuos de ruido blanco."))

    if issues:
        rec = "Reformulación necesaria:\n" + "\n".join(f"  • {i}" for i in issues)
        if pendientes:
            rec += "\nY queda abierto:\n" + "\n".join(f"  • {i}" for i in pendientes)
    elif pendientes:
        # BUG-0215: el cierre lee el par. Con los dos lados discrepando no se
        # puede decir «no detectan problemas».
        rec = ("Los contrastes formales no piden reformular, pero **no cierran** "
               "el modelo:\n" + "\n".join(f"  • {i}" for i in pendientes))
    else:
        rec = "Los contrastes formales no detectan problemas. El modelo es adecuado."
    # BUG-0215: con un solo lado en f=0 no hay «par» que coincida o discrepe;
    # el cierre lo dice en vez de dejar que «adecuado» se lea como confirmado
    # por los dos.
    if (sf_res is None and od_res is not None
            and od_res.lr < od_res._crit['5%'] and od_res.coef_free >= 0.0
            and not (sf_sobre is not None and sf_sobre.convergido)):
        rec += ("\n  ℹ En f=0 hay un solo lado, el DCD de sobrediferenciación: "
                "la ∇ extra sobra, así que d basta por ese lado"
                + (" (Shin-Fuller no aplica: el AR no tiene raíz real positiva)."
                   if sf_sin_positiva else
                   " (sin lado AR con que emparejarlo)."))

    return Description(
        summary="\n".join(lines),
        figure_b64=None,
        recommendation=rec,
        data={
            "shin_fuller": (
                {"phi_1u": sf_res.phi_1u, "crit_5pct": sf_res.crit_5pct,
                 "crit_1pct": sf_res.crit_1pct, "stationary": sf_res.stationary,
                 "phi_null": sf_res.phi_null, "phi_free": list(sf_res.phi_free)}
                if sf_res is not None else None
            ),
            "dcd": [{"factor": r.factor_index, "lr": r.lr, "coef": r.coef_free}
                    for r in dcd_res],
            "dcd_s": [{"factor": r.factor_index, "lr": r.lr, "coef": r.coef_free,
                       "crit_5pct": r._crit['5%'],
                       "seasonal_difference_genuine": r.lr >= r._crit['5%']}
                      for r in dcds_res],
            "overdiff_regular": (
                {"lr": od_res.lr, "coef": od_res.coef_free,
                 "crit_5pct": od_res._crit['5%'],
                 "overdifferences": od_res.lr < od_res._crit['5%']}
                if od_res is not None else None
            ),
            "meg": [{"freq": r.freq, "status": r.status,
                     "lr": r.dcd_result.lr if r.dcd_result else None,
                     "reason": r.reason}
                    for r in meg_res],
            "meg_error": meg_error,
            "f0_pair": (
                {"sf_stationary": sf_res.stationary,
                 "sf_phi_1u": sf_res.phi_1u,
                 "dcd_lr": od_res.lr,
                 "dcd_theta": od_res.coef_free,
                 "dcd_crit_5pct": od_res._crit['5%'],
                 "quasi_cancellation": quasi_cancellation,
                 "discrepa": par_discrepa}                      # BUG-0215
                if (sf_res is not None and od_res is not None) else None
            ),
            # BUG-0025: el estado de la adecuación, para quien lea la estructura
            # en vez del texto.
            "diagnosis_ok": not _dg_fallos,
            "diagnosis_failures": list(_dg_fallos),
            # BUG-0215: lo que impide cerrar sin pedir reformular.
            "pendientes": list(pendientes),
            # BUG-0224/0232/0236/0243: el lado d−1 con su lectura, y el lado
            # MA de arriba cuando no fue calculable.
            "underdiff_regular": (
                {"lr": ud_res.lr, "coef": ud_res.coef_free,
                 "crit_5pct": ud_res._crit['5%'], "estado": ud_estado,
                 "calculable": ud_res.calculable,
                 "phi_restringido": ud_res.phi_restringido,
                 "ar_acotado": ud_res.ar_acotado,
                 "raices_complejas": ud_res.raices_complejas,
                 "testigo": ud_res.testigo}
                if ud_res is not None else None
            ),
            "overdiff_no_calculable": (od_nc.motivo_no_calculable or "LR no finito"
                                       if od_nc is not None else None),
            "par_d_menos_1": par_cruzado,                       # BUG-0235
            # Lo que el guion guarda de esta corrida: una fila por contraste
            # ejecutado. `modelo_adecuado` va en cada una porque una cifra
            # leída fuera de su etapa (BUG-0025) no vale lo mismo, y quien la
            # lea suelta tiene que saberlo.
            "contrastes": [dict(c, modelo_adecuado=not _dg_fallos)
                           for c in contrastes],
        },
    )


# ---------------------------------------------------------------------------
# Interventions
# ---------------------------------------------------------------------------

def describe_interventions(model, threshold: float = 3.5) -> Description:
    """Detect extreme residuals and describe their impact for the LLM."""
    if model._result is None:
        raise RuntimeError("Model has not been fitted — call model.fit() first.")

    result = diagnose_interventions(model, threshold=threshold)

    # Residual plot: always include so the analyst can see extreme observations
    b64_diag = None
    try:
        if _PYFUG and model.residuals is not None:
            res  = model.residuals
            # fue convention: residuals titled "A.<nombre del modelo>".
            mname = getattr(model, "_inp_stem", None) or model.series.name or ""
            rtitle = f"A.{mname}" if mname else "Residuos"
            from art.diagnosis import figura_residuos
            fig_diag = figura_residuos(model, rtitle)      # BUG-0165
            b64_diag = _fig_b64(fig_diag)
            plt.close(fig_diag)
        else:
            diag_result = diagnose(model, z_threshold=threshold)
            fig_diag    = plot_diagnosis(diag_result, model)
            b64_diag    = _fig_b64(fig_diag)
            plt.close(fig_diag)
    except Exception:
        b64_diag = None

    lines = [f"## Intervenciones — anomalías (|z| > {threshold})"]

    if not result.has_outliers:
        lines.append(f"No se detectan residuos extremos con |z| > {threshold}. "
                     f"No es necesaria ninguna intervención.")
        rec = "Sin anomalías. El modelo no requiere intervenciones."
    else:
        lines.append(f"Se detectan **{len(result.outliers)} residuo(s) extremo(s)**:")
        for w in result.outliers:
            lags = ", ".join(str(j) for j in w.acf_lags_affected) or "ninguno"
            lines.append(
                f"- **{w.date}**: z={w.z:+.3f}, "
                f"varianza%={100*w.variance_fraction:.1f}%, "
                f"lags ACF afectados: {lags}"
            )
        if result.jb_unreliable:
            lines.append(
                "\n⚠ El test Jarque-Bera no es fiable con anomalías presentes."
            )
        if result.q_unreliable:
            lines.append(
                "⚠ El estadístico Q de Ljung-Box no es fiable con anomalías presentes."
            )

        dates = [w.date for w in result.outliers]
        rec = (
            f"Hay {len(result.outliers)} anomalía(s) en {', '.join(dates)}. "
            f"Para cada una debes especificar la forma funcional de la intervención "
            f"(pulse, step, ramp) en el fichero .inp y reestimar. "
            f"Indica la fecha y el tipo de evento para que pueda ayudarte a elegir la forma."
        )

    return Description(
        summary="\n".join(lines),
        figure_b64=b64_diag,
        recommendation=rec,
        data={
            "has_outliers": result.has_outliers,
            "threshold": threshold,
            "outliers": [
                {"date": w.date, "z": w.z, "variance_fraction": w.variance_fraction,
                 "acf_lags": w.acf_lags_affected}
                for w in result.outliers
            ],
        },
    )


# ---------------------------------------------------------------------------
# Pre-identification outlier scan — helpers
# ---------------------------------------------------------------------------

def _sample_acf_raw(w_std: "np.ndarray", lags: int) -> "np.ndarray":
    """Sample ACF r(k) for k=1..lags using the biased denominator Σẑ_j²."""
    import numpy as np
    n = len(w_std)
    denom = float(np.sum(w_std ** 2))
    acf = np.zeros(lags)
    if denom < 1e-15:
        return acf
    for k in range(1, lags + 1):
        acf[k - 1] = float(np.sum(w_std[: n - k] * w_std[k:])) / denom
    return acf


class _LecturaQ:
    """Qué dice el efecto de omitir sobre la Q — UNA sola vez (BUG-0153).

    `clave` es el dato; `pie` va en la figura (inglés, como el resto del
    dibujo) y `texto` en el escaneo (español). Salen del mismo sitio por
    construcción, que es lo que impide que vuelvan a contradecirse.
    """

    __slots__ = ("clave", "pie", "texto")

    def __init__(self, clave, pie, texto):
        self.clave, self.pie, self.texto = clave, pie, texto


def _lectura_de_la_q(q_obs, q_p, efecto, alpha: float = 0.05) -> "_LecturaQ":
    """La lectura, y lo PRIMERO es si hay algo que leer.

    «Falta estructura» sólo significa algo cuando hay estructura que falte. Con
    una Q que ya pasa, el efecto de omitir es un dato descriptivo —cuánto se
    mueve— y no un diagnóstico: no hay nada que una intervención tenga que
    arreglar ahí.
    """
    if q_obs is None or efecto is None:
        return _LecturaQ("sin_datos", "", "")
    if q_p is not None and q_p >= alpha:
        # La Q PASA. Se dice el efecto y se calla el diagnóstico.
        return _LecturaQ(
            "q_adecuada",
            "Q already passes: this is how much it moves, not a diagnosis",
            "\n  → **la Q ya pasa**, así que esto mide cuánto se mueve, no un "
            "problema que arreglar. Si hay que intervenir el anómalo será por "
            "otra razón —la identificación, la normalidad, o el suceso en sí— "
            "y eso lo dice la calibración del correlograma, no la Q.")
    cae = -efecto                      # positivo = la Q BAJA al omitir
    if cae >= 50:
        return _LecturaQ(
            "la_ponian_los_anomalos",
            "the anomalies were making Q",
            "\n  → **la Q la ponían los anómalos**: intervenir antes de tocar "
            "el ARMA")
    if efecto > 5:
        return _LecturaQ(
            "enmascaraba",
            "the anomaly was masking structure",
            "\n  → **omitir SUBE la Q**: el anómalo estaba ENMASCARANDO "
            "estructura — su contribución tiene el signo contrario a la "
            "autocorrelación en algún retardo y la cancela. Mira en cuáles, en "
            "los paneles de abajo: intervenir la va a destapar, no a quitarla")
    if cae < 20:
        return _LecturaQ(
            "falta_estructura",
            "Q barely drops: structure is missing",
            "\n  → **la Q NO es de los anómalos**: falta estructura, y una "
            "intervención no la va a arreglar")
    return _LecturaQ(
        "mixto", "mixed",
        "\n  → **mixto**: los anómalos explican parte de la Q y queda "
        "estructura debajo. Intervén y vuelve a mirar")


def _acf_outlier_contributions(
    w_std: "np.ndarray", outlier_idx: list[int], lags: int
) -> tuple["np.ndarray", "np.ndarray"]:
    """Reparto, POR anómalo, de  r_obs(k) − r_cal(k)  — BUG-0143.

    Devuelve `(contrib, resto)` con

        Σᵢ contrib[i, k−1]  +  resto[k−1]  ==  r_obs(k) − r_cal(k)

    EXACTO, donde `r_cal` es la ACF calibrada del módulo `calibracion`
    —relleno con ceros—, que es la misma que dibuja el panel de la PACF y la
    misma que publica la tabla. Un solo significado del rojo en toda la figura.

    LOS DOS CANALES, que es lo que faltaba
    --------------------------------------
    Un anómalo distorsiona el correlograma por dos vías, y la versión anterior
    sólo medía la primera:

        C_k(p) = [ẑ_p·ẑ_{p+k} + ẑ_{p−k}·ẑ_p] / Σⱼ ẑⱼ²

    Eso es el canal del NUMERADOR: sus productos cruzados con los vecinos. Pero
    el anómalo también **infla σ̂²**, y con ello hunde TODOS los r(k) hacia cero
    — que es el efecto clásico de un atípico aditivo sobre la ACF, y suele ser
    el dominante. Conservar el denominador contaminado lo deja fuera. Sobre
    `RATIO_m10` con tres anómalos de |z|≈2,1 ese canal valía un **19,9%**, y las
    dos lecturas de «la ACF sin el anómalo» diferían hasta **0,191** —casi la
    banda entera— con la diferencia máxima justo en los retardos 4, 8 y 12.

    EL ÁLGEBRA
    ----------
    Con `I` los anómalos, `R` lo retenido, μ_c la media de `R` y c = w − μ_c:

        D_c = Σ_{t∈R} c_t²          D_m = Σ_t c_t² = D_c + Σ_{p∈I} c_p²
        A_k(p) = c_p·c_{p+k}·1{p+k∈R} + c_{p−k}·c_p·1{p−k∈R}
        B_k    = Σ_{p,q∈I, q−p=k} c_p c_q          (pares anómalo-anómalo)

        contrib[p, k] = [ A_k(p) − r_cal(k)·c_p² ] / D_m
                          ╰─numerador─╯   ╰─varianza─╯

    El segundo término es el canal que faltaba, y es el que hace que la suma
    cierre. `resto` recoge lo que NO es atribuible a un anómalo solo:

        resto(k) = [ r_obs(k) − r_m(k) ]  +  B_k / D_m
                     ╰─canal de la media─╯   ╰─pares─╯

    donde r_m es la ACF con la media limpia pero SIN omitir: el eslabón que
    separa el efecto de la media del de la omisión. Se calcula así, con su
    fórmula, y no restando — la prueba comprueba que las dos vías coinciden.
    """
    import numpy as np
    from art.calibracion import _acf_pacf

    w = np.asarray(w_std, dtype=float)
    n = len(w)
    I = sorted({int(p) for p in outlier_idx})
    contrib = np.zeros((len(I), lags))
    resto = np.zeros(lags)
    if not I:
        return contrib, resto

    ret = np.ones(n, dtype=bool)
    ret[np.array(I, dtype=int)] = False
    if ret.sum() < 2:
        return contrib, resto

    # la observada, con la media de TODA la muestra: la de `fue` y la que se
    # dibuja de azul.
    a = w - w.mean()
    d_obs = float(a @ a)
    if d_obs < 1e-15:
        return contrib, resto
    r_obs = np.array([float(a[k:] @ a[:n - k]) / d_obs
                      for k in range(1, lags + 1)])

    # la calibrada, del mismo estimador que la PACF y la tabla
    r_cal, _ = _acf_pacf(w, lags, omitir=set(I))

    # el eslabón: media limpia, sin omitir
    mu_c = float(w[ret].mean())
    c = w - mu_c
    d_m = float(c @ c)
    if d_m < 1e-15:
        return contrib, resto
    r_m = np.array([float(c[k:] @ c[:n - k]) / d_m
                    for k in range(1, lags + 1)])

    for ii, p in enumerate(I):
        for k in range(1, lags + 1):
            A = 0.0
            if p + k < n and ret[p + k]:
                A += c[p] * c[p + k]
            if p - k >= 0 and ret[p - k]:
                A += c[p - k] * c[p]
            contrib[ii, k - 1] = (A - r_cal[k - 1] * c[p] ** 2) / d_m

    B = np.zeros(lags)
    for q in I:
        for p in I:
            k = q - p
            if 1 <= k <= lags:
                B[k - 1] += c[p] * c[q]
    resto = (r_obs - r_m) + B / d_m
    return contrib, resto


# ---------------------------------------------------------------------------
# Pre-identification outlier scan
# ---------------------------------------------------------------------------

def _rejilla_estacional(ax, freq: int, n_lags: int) -> None:
    """Las líneas verticales y los ticks del canónico — BUG-0132.

    Las marcas estacionales salen de pyfug (`panels.seasonal_lags`), la misma
    regla que la ACF/PACF de la figura canónica de diagnosis. Ésta —el gráfico
    de calibración de distorsiones— se lee AL LADO de aquélla: si los retardos
    no coinciden y las marcas estacionales no están en el mismo sitio, comparar
    las dos exige contar barras a mano. Antes era una copia de
    `fue.plots._draw_acf_panel`.
    """
    from pyfug.graphics.panels import seasonal_lags
    grid = seasonal_lags(freq, n_lags)
    for xv in grid:
        ax.axvline(xv, color="0.5", lw=0.8, zorder=1)
    if grid:
        ax.set_xticks(grid)
        ax.set_xticklabels([str(x) for x in grid], fontsize=8)
    ax.set_xlim(0.5, n_lags + 0.5)


def _eje_de_fechas(ax, freq: int, start, desfase: int = 0,
                   max_ticks: int = 9) -> None:
    """Rotula un eje-x de ÍNDICES DE OBSERVACIÓN con fechas de calendario.

    Las figuras del nodo de intervención dibujaban «observación 61» cuando el
    calendario estaba a mano: `model.series` lleva `start` y `freq`, y nadie
    los leía (BUG-0140). El analista discute el suceso por su FECHA —«el
    escalón de 4Q/2008»—, escribe la fecha en el `.inp` (`step 4 2008`) y la
    lee en el `.out`; la figura era el único sitio donde tenía que traducir a
    mano de un índice a un trimestre.

    Parameters
    ----------
    ax      : el eje a rotular.
    freq    : 1 (anual), 4 (trimestral) o 12 (mensual).
    start   : `(año, período)` de la serie ORIGINAL.
    desfase : cuántas observaciones se comió la diferenciación, `d + D·s`. Es
              el que separa los dos espacios de índices de BUG-0067: sobre
              residuos de un modelo diferenciado, la observación 1 de los
              residuos NO es la 1 de la serie.
    """
    from matplotlib.ticker import FuncFormatter, MaxNLocator
    from art.guion import _at_to_date

    try:
        sy, sp = int(start[0]), int(start[1])
    except Exception:                                     # pragma: no cover
        return
    f = int(freq or 1)

    def _fmt(v, _pos):
        at0 = int(round(v)) - 1 + int(desfase)   # 1-based en el eje → 0-based
        if at0 < 0:
            return ""
        return _at_to_date(at0, sy, sp, f)

    ax.xaxis.set_major_locator(MaxNLocator(nbins=max_ticks, integer=True))
    ax.xaxis.set_major_formatter(FuncFormatter(_fmt))


def _criterio_umbral(umbral: float, n: int) -> str:
    """El umbral, dicho con el criterio que lo eligió — BUG-0130.

    La cabecera imprimía sólo el número: «Umbral: |z| > 2.5». Y el número
    cambia entre llamadas **por política**, no por descuido: `policy.THRESHOLDS`
    tiene tres criterios con nombre —`outlier_user` 3.5 para lo que pide el
    analista, `outlier_autonomous` 3.0 para el carril autónomo, y
    `outlier_autoscan` 2.5 para el escaneo latente, más sensible a propósito
    porque su trabajo es no dejar pasar nada—.

    Está bien pensado y se leía como una incoherencia: el analista veía
    `|z| > 2.5` en una llamada y `3.5` en la siguiente, sobre la misma serie, y
    no tenía forma de saber cuál de las dos cosas era.

    Se dice además el **calibrado por n** (BUG-0105): bajo especificación
    correcta el máximo de n normales crece con n, así que un umbral fijo deja de
    significar lo mismo. Con n=83 el criterio calibrado es 3,22 y el fijo del
    usuario 3,5. Ninguno de los tres fijos lo usa hoy; decirlo al lado deja la
    diferencia a la vista sin cambiar ningún veredicto.
    """
    # Sólo la familia `outlier_*`, y por una razón: los valores de
    # `policy.THRESHOLDS` NO son únicos. `intervention_form` vale también 2.5, y
    # `intervention_autoselect`, `mu_drift` e `intervention_vecino` valen 2.0.
    # Un número no identifica un criterio — el criterio se pierde al pasar por
    # la frontera como float pelado, que es la misma enfermedad que el censo de
    # figuras encuentra en todas partes. Lo correcto sería que el criterio
    # VIAJE con el umbral; mientras no lo haga, aquí sólo se nombra lo que se
    # puede nombrar sin equivocarse.
    etiquetas = {
        "outlier_user": "criterio del analista",
        "outlier_autonomous": "criterio del carril autónomo",
        "outlier_autoscan": "escaneo latente, más sensible a propósito",
    }
    try:
        from . import policy
        quien = next((etiquetas[k] for k in etiquetas
                      if abs(policy.THRESHOLDS.get(k, -1) - float(umbral)) < 1e-9), "")
    except Exception:
        quien = ""
    txt = f"|z| > {umbral}" + (f"  ({quien})" if quien else "  (pedido)")
    try:
        from .mcp_server import umbral_extremo
        cal = umbral_extremo(int(n))
        txt += f"  ·  calibrado para n={int(n)}: {cal:.2f} (BUG-0105)"
    except Exception:
        pass
    return txt


def describe_prelim_scan(ts, d: int, D: int, lam: float = 0.0,
                          threshold: float = 3.5,
                          omitir=None, motivo: str = "",
                          q_model=None, estacional: "int | None" = None
                          ) -> Description:
    """
    Scan the differenced series for extreme observations BEFORE ARMA identification.

    **QUÉ SE CALIBRA — BUG-0133.** Éste es el gráfico para CALIBRAR
    DISTORSIONES —no la figura canónica, que es la de residuos + ACF/PACF que
    acompaña a cada modelo— y contesta siempre la misma pregunta con tres
    criterios distintos de qué quitar:

    * `omitir=None` (por defecto) — **por UMBRAL**: se quitan las observaciones
      con `|z| > threshold`. Es el escaneo de siempre.
    * `omitir=["Q2/2020"]` o `omitir=[64]` — **por OBSERVACIÓN**: se quita
      exactamente ésa, la marque el umbral o no.
    * `omitir=["Q4/2008", "Q1/2009", "Q2/2009"]` — **por INCIDENTE**: el
      episodio entero, que es lo que el nodo de intervención necesita antes de
      elegir la forma: «¿cómo quedaría el correlograma sin este suceso?».

    `q_model`: el modelo ajustado cuando lo que se escanea son SUS residuos.
    La Q que se publica es entonces la de la diagnosis —el mismo retardo, los
    mismos grados de libertad, el mismo p (`diagnosis.q_decisive`)—: antes se
    calculaba otra sin descontar los parámetros ARMA y se rotulaba igual, y
    sobre HICP_ES_m02 decía «pasa» (p 0,179) donde la diagnosis decía «falla»
    (p 0,043) — BUG-0195. Sin modelo (la serie antes de identificar) no hay
    nada que descontar: g.l. = retardos.

    `motivo` es el texto que acompaña al criterio en la cabecera y en el título
    de la figura. Sin él, el gráfico no dice qué se ha quitado, y con tres
    criterios posibles eso es justo lo que hay que decir.

    "Lo más obvio primero": if a giant outlier is killing the ACF/PACF, treat it
    before choosing p and q — those tools are not robust to outliers.

    Returns a figure of the standardised ∇ᵈ∇ᴰ series with ±2σ bands and
    outliers marked, plus a list of candidate dates for intervention.
    """
    import numpy as np

    y     = np.asarray(ts.data, dtype=float)
    freq  = ts.freq
    start = getattr(ts, "start", (1, 1))
    name  = ts.name or "series"

    # Transform + difference
    z = boxcox_transform(y, lam)
    w = apply_differences(z, freq, d, D)

    # Standardise
    mu    = w.mean()
    sigma = w.std(ddof=0) if w.std(ddof=0) > 1e-10 else 1.0
    w_std = (w - mu) / sigma

    # Offset of first w observation relative to ts start
    n_lost = d + D * freq      # observations removed by differencing
    t_offset = n_lost          # 0-based index of w[0] in original series

    # Find extreme observations
    extreme_idx = np.where(np.abs(w_std) > threshold)[0]  # relative to w

    # Convert to (period, year) labels
    beg_year   = start[0] if hasattr(start, '__iter__') else int(start)
    beg_period = start[1] if (hasattr(start, '__iter__') and len(start) > 1) else 1

    def _idx_to_date(i_w):
        obs_0 = t_offset + i_w
        offset = beg_period - 1 + obs_0
        yr  = beg_year + offset // freq
        per = offset % freq + 1
        if freq == 12:
            return f"{per:02d}/{yr}"
        elif freq == 4:
            return f"Q{per}/{yr}"
        else:
            return str(yr)

    if omitir is not None:
        # POR OBSERVACIÓN O POR INCIDENTE — BUG-0133. Se admite fecha
        # ("Q2/2020", "03/2011") o índice 0-based sobre la serie diferenciada.
        # Va aquí y no arriba porque `_idx_to_date` se define en medio.
        _sel, _no = [], []
        for x in omitir:
            if isinstance(x, (int, np.integer)):
                _sel.append(int(x))
                continue
            _t = str(x).strip()
            _hit = next((i for i in range(len(w_std))
                         if _idx_to_date(i) == _t), None)
            (_sel if _hit is not None else _no).append(
                _hit if _hit is not None else _t)
        extreme_idx = np.array(
            sorted({i for i in _sel if 0 <= i < len(w_std)}), dtype=int)
        if _no:
            motivo = (motivo or "") + f"  ⚠ fechas no encontradas: {', '.join(map(str, _no))}"

    outliers = [(int(i), float(w_std[i]), _idx_to_date(i)) for i in extreme_idx]

    # ── ACF contributions (computed before figure so we can use them in both) ─
    # RETARDOS DE LA CANÓNICA — BUG-0132. Ésta NO es la figura canónica: la
    # canónica es la de residuos + ACF/PACF (`plot_diagnosis`), la compacta que
    # acompaña a cada modelo. Ésta es el gráfico para CALIBRAR DISTORSIONES, y
    # se lee AL LADO de aquélla: la misma contesta «¿intervengo antes del ARMA
    # o al revés?» y
    # «¿la ACF sucia y la Q grande son por un anómalo o porque falta
    # estructura?». Para poder compararla con la de residuos + ACF/PACF tiene
    # que llevar LOS MISMOS RETARDOS, y llevaba otros: `min(n//3, max(12, 2s))`
    # daba 12 en trimestral donde el canónico da 15 (=3s+3), y en mensual se
    # quedaba en 24 donde el canónico da 39.
    from .identification import _default_lags_fug
    n_lags = min(_default_lags_fug(len(w_std), int(freq)), max(1, len(w_std) - 2))
    acf_full   = _sample_acf_raw(w_std, n_lags)
    # LA MISMA BANDA QUE LA CALIBRACIÓN — BUG-0212. Aquí había 1,96/√n y en
    # `calibracion` 2/√n: un retardo entre las dos líneas contaba como «fuera»
    # para el ACF_max —y empujaba a «distorsión fuerte»— y como «dentro» para
    # el veredicto de la tabla de al lado.
    ci_val     = 2.0 / np.sqrt(len(w_std))

    outl_idx = [i for i, _, _ in outliers]
    # BUG-0143: `contribs` reparte POR anómalo y `resto` cierra la identidad
    # con los pares anómalo-anómalo y el canal de la media. La barra roja es la
    # suma de los dos, y vale EXACTAMENTE r_obs(k) − r_cal(k) — la misma
    # definición que el panel de la PACF y que la tabla.
    contribs, resto_contrib = _acf_outlier_contributions(w_std, outl_idx, n_lags)
    total_contrib = contribs.sum(axis=0) + resto_contrib

    # La PACF, y la parte de ella que ponen los anómalos. La ACF admite una
    # descomposición exacta por pares; la PACF no —es una transformación NO
    # LINEAL de la ACF (Durbin-Levinson)— así que su «contribución» se obtiene
    # por diferencia: observada menos la que sale al OMITIR los anómalos.
    #
    # Y hace falta las dos: la PACF decide el orden AR y la ACF el MA. Con sólo
    # la ACF, media identificación queda a ciegas — y no porque una prediga a la
    # otra sino porque NO la predice: sobre PGAS, en el mismo retardo, la ACF
    # SALIÓ de banda al calibrar mientras la PACF ENTRABA.
    pacf_full = np.zeros(n_lags)
    pacf_contrib = np.zeros(n_lags)
    try:
        from art.calibracion import _acf_pacf
        _, pacf_full = _acf_pacf(w_std, n_lags)
        if outliers:
            # BUG-0131: aquí había `int(i) - 1`. Los índices de `outliers` YA
            # son 0-based —`outliers = [(int(i), …) for i in extreme_idx]`—, así
            # que el -1 omitía las observaciones ANTERIORES a los anómalos: dos
            # observaciones normales. El panel de la PACF llevaba dibujando el
            # efecto de quitar dos datos cualesquiera, que es ~0,01, en vez de la
            # contribución real, que en RATIO_m10 vale -0,11 en el retardo 6.
            om = {int(i) for i, _z, _d in outliers}
            _, pacf_cal = _acf_pacf(w_std, n_lags, omitir=om)
            pacf_contrib = pacf_full - pacf_cal
    except Exception:
        pass

    # LA Q, OBSERVADA Y CALIBRADA — BUG-0132.
    #
    # Es la pregunta que esta figura existe para contestar y que no contestaba:
    # una ACF sucia con Q grande, ¿es por un anómalo o porque falta estructura?
    # Si al quitar los anómalos la Q se derrumba, era el anómalo; si apenas se
    # mueve, falta estructura y intervenir no lo va a arreglar.
    # LA Q, Y EL EFECTO DE OMITIR — BUG-0132.
    #
    # Dos cosas distintas y por eso dos líneas, cada una con su base dicha:
    #
    #   · la Q, calculada como en la figura canónica de diagnosis (Ljung-Box de
    #     `fue`), para que los dos números coincidan y se puedan comparar;
    #   · el EFECTO de omitir, como cociente, calculado con la MISMA ACF
    #     calibrada que la tabla del nodo — `_acf_pacf(..., omitir=)`, que omite
    #     los productos y no empalma la serie.
    #
    # Lo que NO se hace: borrar las observaciones del vector y volver a llamar
    # al Ljung-Box. Eso EMPALMA: los residuos a un lado y otro del hueco pasan a
    # ser adyacentes y fabrican correlación en la costura.
    #
    # Y lo que no se hace tampoco: mezclar las dos bases. `_acf_pacf` y la ACF
    # de `fue` normalizan distinto —sobre RATIO_m10, 26,0 contra 20,8 con los
    # mismos datos—, así que un «observada» de una y un «calibrada» de la otra
    # no se restan.
    #
    # NOTA METODOLÓGICA: omitir un incidente anómalo PUEDE SUBIR la Q, y no es
    # un error.
    #
    # El mecanismo no es sólo que el anómalo infle la varianza: es que
    # **distorsiona retardos concretos**, y en cuáles depende de dónde caiga y
    # de su forma. Si su contribución en el retardo k tiene el signo CONTRARIO
    # a la autocorrelación verdadera, la cancela — y el correlograma observado
    # enseña un cero donde hay estructura. Quitarlo la destapa y la Q sube.
    #
    # Por eso el efecto sobre la Q es un RESUMEN y no el diagnóstico: la Q suma
    # sobre todos los retardos y los signos se compensan. Dónde mirar es el
    # panel por retardo, que dice en cuáles el anómalo pone y en cuáles quita.
    q_obs = None
    efecto = None
    q_lag = None
    q_p = None
    try:
        from fue.diagnostics import ljung_box as _lb
        if q_model is not None:
            from art.diagnosis import q_decisive
            _k, q_df, q_obs, q_p = q_decisive(q_model)
        else:
            _k = min(n_lags, max(1, len(w_std) // 4))
            _lbr = _lb(w_std, [_k])
            q_obs = float(_lbr["statistic"][0])
            q_p = float(_lbr["pvalue"][0])
            q_df = _k
        q_lag = _k
        if outliers:
            from art.calibracion import _acf_pacf as _ap
            _om = {int(i) for i, _z, _d in outliers}
            _a_obs, _ = _ap(w_std, _k)
            _a_cal, _ = _ap(w_std, _k, omitir=_om)
            _n = len(w_std)
            _nc = _n - len(_om)
            _q = lambda a, m: m * (m + 2) * sum(
                (float(a[j]) ** 2) / (m - j - 1)
                for j in range(min(_k, m - 1)))
            _base = _q(_a_obs, _n)
            if _base > 0:
                efecto = 100.0 * (_q(_a_cal, _nc) / _base - 1.0)
    except Exception:
        pass

    # LA LECTURA DE LA Q, EN UN SOLO SITIO — BUG-0153.
    #
    # El pie de la figura y el texto del escaneo clasificaban por su cuenta, con
    # umbrales distintos sobre la misma cifra, y llegaban a conclusiones
    # OPUESTAS en la misma pantalla. Sobre ITCER m00 el pie decía «Q barely
    # drops: structure is missing» mientras el veredicto de la tabla decía que
    # el anómalo FABRICABA la señal.
    #
    # Y ninguno miraba si la Q **pasa**. Con Q(15)=10,4 —adecuada— «falta
    # estructura» es un enunciado sin contenido: no falta nada que la Q pueda
    # ver. La frase venía de otro caso —Q grande que no baja al omitir— y se
    # aplicaba donde no significa lo mismo.
    #
    # Ahora hay UNA función, los dos la llaman, y lo primero que hace es
    # preguntar si hay algo que diagnosticar.
    _lect_q = _lectura_de_la_q(q_obs, q_p, efecto)

    # Lags whose |contribution| is meaningful (> half CI)
    affected_lags = [
        {"lag": k + 1,
         "acf": float(acf_full[k]),
         "contribution": float(total_contrib[k]),
         "pct": float(100.0 * total_contrib[k] / acf_full[k]) if abs(acf_full[k]) > 1e-6 else None}
        for k in range(n_lags)
        if abs(total_contrib[k]) > ci_val * 0.4
    ]

    # ── Figure ────────────────────────────────────────────────────────────────
    label = transform_label(lam, d, D, freq)
    n_w   = len(w_std)
    xs    = np.arange(n_w)

    if not outliers:
        # SIN EXTREMOS, SIN FIGURA — BUG-0130.
        #
        # Había aquí una versión de UN panel: la serie tipificada sola, dibujada
        # a un umbral que los datos ni se acercan a tocar. Las dos líneas de
        # referencia eran decorado y el mensaje entero de la figura era «no hay
        # nada», que el texto dice en una línea. Y la serie con sus bandas ya
        # está en el listado de identificación.
        #
        # Además cambiaba la FORMA de la figura sin avisar: quien esperaba tres
        # paneles veía uno y no sabía si es que no había nada o si la figura
        # había fallado. Ése era el «a veces viene en un formato y a veces en
        # otro» que motivó el censo de figuras.
        b64 = None
    else:
        # TRES paneles: la serie arriba, y debajo la ACF y la PACF. La versión
        # de dos —serie + ACF— se sustituyó un día entero por una de dos paneles
        # SIN los datos, y eso fue una pérdida: el panel de la serie es donde el
        # analista ve DÓNDE está el suceso. Lo que faltaba era añadir la PACF,
        # no quitar los datos.
        fig, (ax, ax2, ax3) = plt.subplots(
            3, 1, figsize=(13, 8.6),
            gridspec_kw={"height_ratios": [2, 1.2, 1.2]}
        )

        # Top panel — standardised series
        ax.axhline(0,          color="black",   lw=0.7)
        ax.axhline(+2,         color="#888888", lw=0.8, ls="--")
        ax.axhline(-2,         color="#888888", lw=0.8, ls="--")
        if omitir is None:
            # Con `omitir` el umbral no interviene: pintar sus líneas sería
            # decorar la figura con un criterio que no se ha usado.
            ax.axhline(+threshold, color="#cc3333", lw=0.9, ls=":")
            ax.axhline(-threshold, color="#cc3333", lw=0.9, ls=":")
        ax.plot(xs, w_std, color="#1f77b4", lw=1.0)

        # LA MARCA DE LO OMITIDO — BUG-0133.
        #
        # Con `omitir` las observaciones del episodio pueden estar en z≈0, así
        # que el punto rojo y su etiqueta se apilan sobre el eje y se solapan
        # entre sí: con un episodio de cinco escalones era ilegible. Lo que
        # importa entonces no es el valor de cada una sino QUÉ TRAMO se ha
        # quitado, así que se sombrea el tramo y se rotula una sola vez.
        if omitir is not None and outliers:
            _ii = sorted(i for i, _z, _d in outliers)
            ax.axvspan(_ii[0] - 0.5, _ii[-1] + 0.5, color="#cc3333",
                       alpha=0.10, zorder=0)
            for i, z_i, _d in outliers:
                ax.plot(i, z_i, "o", color="#cc3333", ms=5, zorder=5)
            _f = [d for i, _z, d in sorted(outliers)]
            _et = _f[0] if len(_f) == 1 else f"{_f[0]} – {_f[-1]}"
            _alto = max(float(np.max(w_std)), 0.0)
            ax.annotate(_et, ((_ii[0] + _ii[-1]) / 2.0, _alto),
                        fontsize=8, color="#cc3333", fontweight="bold",
                        xytext=(0, 8), textcoords="offset points", ha="center")
        else:
            for i, z_i, date in outliers:
                ax.plot(i, z_i, "o", color="#cc3333", ms=7, zorder=5)
                va = "bottom" if z_i >= 0 else "top"
                ax.annotate(date, (i, z_i), fontsize=7.5, color="#cc3333",
                            xytext=(0, 6 if z_i >= 0 else -6),
                            textcoords="offset points", ha="center", va=va)

        ax.fill_between(xs, -2, 2, alpha=0.06, color="#1f77b4")
        # La banda ±2σ tiene que VERSE siempre: sin el umbral pintado el eje se
        # encoge y desaparecía del cuadro, y entonces las dos figuras —la de
        # umbral y la de incidente— no se pueden comparar de un vistazo.
        _lim = max(2.4, float(np.max(np.abs(w_std))) * 1.12)
        ax.set_ylim(-_lim, _lim)
        ax.set_ylabel("z-score", fontsize=9)
        _crit = (f"omitting {motivo or 'the given observations'} "
                 f"({len(extreme_idx)} obs.)"
                 if omitir is not None else f"threshold ±{threshold}σ")
        ax.set_title(f"{name} — {label}  (standardised, {_crit})",
                     fontsize=10, fontweight="bold")
        # EL EJE, EN FECHAS — BUG-0140. Las anotaciones de los anómalos ya
        # decían la fecha («Q2/2020») y el eje debajo decía «60»: dos idiomas
        # en la misma figura. `desfase` es lo que se comió la diferenciación.
        _eje_de_fechas(ax, int(freq), getattr(ts, "start", (1, 1)),
                       int(d) + int(D) * int(freq))
        ax.tick_params(axis="both", labelsize=8)

        # Bottom panel — ACF contributions (only when there are outliers)
        if ax2 is not None:
            lags_x = np.arange(1, n_lags + 1)
            ax2.bar(lags_x, acf_full, color="#9ecae1", alpha=0.85,
                    label="ACF(k)", zorder=2)
            ax2.bar(lags_x, total_contrib, color="#e74c3c", alpha=0.75,
                    label="outlier contribution", zorder=3)
            ax2.axhline(0,       color="black",   lw=0.6)
            ax2.axhline(+ci_val, color="#888888", lw=0.8, ls="--")
            ax2.axhline(-ci_val, color="#888888", lw=0.8, ls="--")
            _rejilla_estacional(ax2, int(freq), n_lags)
            ax2.set_ylabel("r(k)", fontsize=9)
            ax2.set_title(
                "ACF — sets the MA order  ·  red = the outlier's share",
                fontsize=9, fontweight="bold"
            )
            ax2.legend(fontsize=7, loc="upper right", framealpha=0.7)
            ax2.tick_params(axis="both", labelsize=8)

        # Tercer panel — lo mismo para la PACF, que es la que decide el orden AR
        if ax3 is not None:
            lags_x = np.arange(1, n_lags + 1)
            ax3.bar(lags_x, pacf_full, color="#9ecae1", alpha=0.85,
                    label="PACF(k)", zorder=2)
            ax3.bar(lags_x, pacf_contrib, color="#e74c3c", alpha=0.75,
                    label="outlier contribution", zorder=3)
            ax3.axhline(0,       color="black",   lw=0.6)
            ax3.axhline(+ci_val, color="#888888", lw=0.8, ls="--")
            ax3.axhline(-ci_val, color="#888888", lw=0.8, ls="--")
            _rejilla_estacional(ax3, int(freq), n_lags)
            ax3.set_xlabel("lag k", fontsize=9)
            ax3.set_ylabel("φ(k)", fontsize=9)
            ax3.set_title(
                "PACF — sets the AR order  ·  red = the outlier's share",
                fontsize=9, fontweight="bold"
            )
            ax3.legend(fontsize=7, loc="upper right", framealpha=0.7)
            ax3.tick_params(axis="both", labelsize=8)

        # PIE DE LA FIGURA — BUG-0132/0133. La Q con y sin calibrar, y el
        # criterio con el que se ha calibrado. La figura canónica de diagnosis
        # lleva su Q dibujada bajo la ACF; ésta tiene que llevar la suya y, a
        # diferencia de aquélla, decir además QUÉ se ha quitado: con tres
        # criterios posibles —umbral, observación, incidente— el número solo no
        # significa nada.
        _pie = []
        if q_obs is not None:
            _pie.append(f"Q({q_lag} lags, {q_df} df) = {q_obs:.1f}"
                        + (f" (p={q_p:.3f})" if q_p is not None else ""))
            if _lect_q.pie:
                _pie.append(f"omitting: {efecto:+.0f}% ({_lect_q.pie})")
        _pie.append("calibrated by " + (
            f"{motivo or 'the given observations'} ({len(extreme_idx)} obs.)"
            if omitir is not None else f"threshold |z| > {threshold}"))
        fig.text(0.5, 0.005, "     ·     ".join(_pie), ha="center",
                 va="bottom", fontsize=9)
        fig.tight_layout(rect=(0, 0.028, 1, 1))
        b64 = _fig_b64(fig)
        plt.close(fig)

    # ── Summary text ──────────────────────────────────────────────────────────
    lines = [
        f"## Escaneo pre-identificación — {name}  ({label})",
        f"- Serie tipificada: n={len(w_std)}, μ̂={mu:.4f}, σ̂={sigma:.4f}",
        (f"- Calibrado por: {motivo or 'observaciones dadas'} "
         f"({len(extreme_idx)} obs.)"
         if omitir is not None else
         f"- Umbral: {_criterio_umbral(threshold, len(w_std))}"),
    ]
    if q_obs is not None:
        lines.append(
            f"- {q_label(q_lag, q_df)} = **{q_obs:.1f}**"
            + (f" (p={q_p:.3f}) — **{'pasa' if q_p >= 0.05 else 'RECHAZA'}**"
               if q_p is not None else "")
            + ("  (Ljung-Box: la MISMA de la diagnosis — retardo, g.l. y p)"
               if q_model is not None else
               "  (Ljung-Box sobre la serie, sin modelo: nada que descontar)"))
        if efecto is not None:
            lines.append(
                f"- Efecto de omitir sobre la Q: **{efecto:+.0f}%**  "
                f"*(resumen; los signos se compensan entre retardos — el "
                f"detalle está en los paneles)*"
                + _lect_q.texto)

    var_max = 0.0
    max_acf_pct = 0.0
    distortion_level = "none"
    _cal, cambia = None, False          # BUG-0212: la calibración que decide
    if not outliers:
        lines.append("- **Sin observaciones extremas.** Las ACF/PACF reflejan fielmente la estructura ARMA.")
        rec = (
            "No hay outliers que distorsionen la identificación. "
            "Procede directamente a elegir (p, q) a partir de las ACF/PACF."
        )
    else:
        lines.append(
            f"- **{len(outliers)} observación(es) omitida(s)** por el criterio dado:"
            if omitir is not None else
            f"- **{len(outliers)} observación(es) extrema(s)** detectada(s):")
        for _, z_i, date in sorted(outliers, key=lambda x: -abs(x[1])):
            sign = "positivo" if z_i > 0 else "negativo"
            form_hint = "pulse" if abs(z_i) > 5 else "pulse o step"
            lines.append(f"  - **{date}**: z={z_i:+.2f} ({sign}) → forma tentativa: {form_hint}")

        var_max = max(z_i**2 for _, z_i, _ in outliers) / np.sum(w_std**2) * 100
        lines += [
            "",
            f"⚠ El outlier mayor explica aprox. **{var_max:.1f}%** de la varianza tipificada.",
        ]

        max_acf_pct = 0.0
        if affected_lags:
            top = sorted(affected_lags, key=lambda r: -abs(r["contribution"]))[:6]
            lag_strs = []
            n_no_informativos = 0
            for r in top:
                # Only count percentage for lags where ACF itself is significant;
                # when |acf| < CI the denominator is near zero → spuriously huge pct.
                informativo = r["pct"] is not None and abs(r["acf"]) > ci_val
                if informativo:
                    max_acf_pct = max(max_acf_pct, abs(r["pct"]))
                    lag_strs.append(f"k={r['lag']} ({r['pct']:+.0f}%)")
                else:
                    # BUG-0043: el porcentaje es contribución/ACF total, así que
                    # donde la ACF ronda cero el cociente se dispara y no
                    # significa nada — salían cifras como −1162% o −1561% junto a
                    # un ACF_max=0%. El criterio de decisión ya los excluía (ver
                    # arriba); lo que faltaba era no PUBLICARLOS como si midieran
                    # algo. Se enseña la ACF, que es el dato honesto.
                    n_no_informativos += 1
                    lag_strs.append(f"k={r['lag']} (ACF={r['acf']:+.3f}, "
                                    f"dentro de banda)")
            nota_denom = ("  El porcentaje sólo se da donde la ACF sale de la "
                          "banda: es un cociente sobre la ACF total, y donde ésta "
                          "ronda cero se dispara sin significar nada."
                          if n_no_informativos else "")
            lines += [
                "",
                f"**Retardos ACF más afectados**: {', '.join(lag_strs)}.",
                "(Porcentaje = contribución del outlier / ACF total en ese retardo.)"
                + nota_denom,
            ]

            # QUÉ FECHAS HACEN ESOS RETARDOS — BUG-0144.
            #
            # Ésta es la ruta de PRE-IDENTIFICACIÓN: la serie todavía no tiene
            # modelo, así que no hay `describe_calibracion` que acompañe a la
            # figura, y era el único sitio donde la calibración de distorsiones
            # aparecía sin la tabla de pares. Y es donde más falta hace, porque
            # es donde se eligen p y q.
            #
            # Va acotada a los retardos que la línea de arriba ya ha marcado
            # como afectados: no es una sección nueva, es la fila de arriba
            # dicha con nombres. Si no hay retardos afectados no aparece nada.
            try:
                from art.calibracion import (_pares_dominantes,
                                             CUOTA_PAR_DOMINANTE)
                _desf = int(d) + int(D) * int(freq)
                _pd = _pares_dominantes(w_std, n_lags, top=3)

                def _f(i0):
                    from art.guion import _at_to_date
                    try:
                        return _at_to_date(int(i0) + _desf, int(ts.start[0]),
                                           int(ts.start[1]), int(freq))
                    except Exception:
                        return f"obs {int(i0) + 1}"

                _filas = []
                for r in sorted(top, key=lambda r: r["lag"])[:4]:
                    _ps = _pd[r["lag"] - 1]
                    # sólo donde unos pocos pares SE LLEVAN el retardo
                    if not _ps or abs(r["acf"]) < 1e-9 or \
                            abs(_ps[0][2] / r["acf"]) < CUOTA_PAR_DOMINANTE:
                        continue
                    for _m, (i, j, c) in enumerate(_ps):
                        _cab = (f"| **{r['lag']}** | {r['acf']:+.3f} "
                                if _m == 0 else "| | ")
                        _filas.append(f"{_cab}| {_f(i)} – {_f(j)} | {c:+.3f} |")
                if _filas:
                    lines += ["", "| lag | r(k) | fechas | contribución |",
                              "|---|---|---|---|"] + _filas + [
                        "", "*Los pares que HACEN cada retardo. Descomposición "
                        "exacta —suman r(k) sin residuo— y es el bloque "
                        "«Calibration of distortions of the ACF» del `.out`. "
                        "Dice qué dos fechas, no cuánto pone cada anómalo.*",
                        f"*Sólo los retardos donde el par mayor se lleva ≥"
                        f"{100*CUOTA_PAR_DOMINANTE:.0f}% de r(k): ahí el retardo "
                        "es un artefacto de unas fechas.*"]
            except Exception:
                pass

        # ── Criterion: should we intervene? ──────────────────────────────────
        intervene_strong = var_max > 15.0 or max_acf_pct > 30.0
        intervene_mild   = var_max > 5.0  or max_acf_pct > 10.0

        nivel_magnitud = ("strong" if intervene_strong
                          else "moderate" if intervene_mild else "light")

        # UN SOLO VEREDICTO — BUG-0212. La magnitud (var_outlier, ACF_max) y la
        # pregunta que decide —¿cambia algún retardo de veredicto al omitir los
        # anómalos?— se contestaban por separado, y salían «distorsión leve,
        # razonable pasar a ARMA» y «cambia la identificación, interviene
        # antes» en la MISMA salida de `residual_outlier_scan`. La calibración
        # se hace aquí, sobre la misma serie y los mismos omitidos, y el nivel
        # se reconcilia con ella: cambia ⇒ nunca «leve»; no cambia ⇒ nunca
        # «fuerte».
        from art.calibracion import (calibra_correlograma, nivel_coherente,
                                     estacionalidad_del_modelo)
        # LA VENTANA ESTACIONAL — BUG-0212. La calibración decide sobre los
        # retardos 1..12 y, si hay estacionalidad, también s, 2s, 3s. De dónde
        # sale «hay estacionalidad», por orden de limpieza:
        #   1. `estacional` explícito, si quien llama ya lo sabe;
        #   2. el MODELO escaneado (`q_model`): lo que él ya decidió —D, P/Q,
        #      armónicos, ifadf—, que es la fuente más limpia;
        #   3. sin modelo, D ≥ 1 pasado por quien llama;
        #   4. sin modelo y con D=0, el mismo contraste que el paso de
        #      identificación (`detect_seasonality`, F HAC sobre la serie).
        _s_est = estacional
        if _s_est is None:
            try:
                if q_model is not None:
                    _s_est = estacionalidad_del_modelo(q_model)
                elif int(freq) > 1 and int(D) >= 1:
                    _s_est = int(freq)
                elif int(freq) > 1:
                    from art.seasonal_detection import detect_seasonality
                    _sd = detect_seasonality(ts, d=max(int(d), 1), lam=lam)
                    _s_est = int(freq) if _sd.seasonal_detected else 0
                else:
                    _s_est = 0
            except Exception:
                _s_est = 0
        try:
            _cal = calibra_correlograma(
                w_std, umbral=threshold,
                omitir={int(i) for i, _z, _d in outliers}, top_pares=0,
                estacional=int(_s_est or 0))
        except Exception:
            _cal = None
        distortion_level = nivel_coherente(nivel_magnitud, _cal)
        cambia = bool(_cal is not None and _cal.cambia_la_identificacion)
        _flips = ([f"PACF({x.lag})" for x in _cal.flips_ar]
                  + [f"ACF({x.lag})" for x in _cal.flips_ma]) if cambia else []
        _cifras = f"(var_outlier={var_max:.1f}%, ACF_max={max_acf_pct:.0f}%)"

        # Tratar los anómalos ANTES de ARMA es un PUNTO DE DECISIÓN del analista.
        # ART calibra la distorsión y SUGIERE; la decisión es del analista.
        if distortion_level == "strong":
            verdict = (
                f"**Distorsión fuerte sobre la ACF/PACF** {_cifras}: los anómalos "
                "están distorsionando con fuerza la identificación —al omitirlos, "
                f"{', '.join(_flips)} cambia(n) de veredicto— y las ACF/PACF no "
                "son robustas a outliers.\n"
                "→ **Sugerencia:** tratar los anómalos con intervenciones antes de "
                "especificar ARMA.\n"
                "→ **Punto de decisión del analista:** confirma si intervenir ahora o "
                "pasar directamente a ARMA."
            )
        elif distortion_level == "moderate" and cambia:
            # Magnitud pequeña pero decisiva: ACF_max mide lo que el anómalo
            # AÑADE a retardos ya fuera de banda; una señal que el anómalo
            # TAPA, o un cambio en la PACF, no entra en esa cifra.
            verdict = (
                f"**Distorsión moderada sobre la ACF/PACF** {_cifras}, pero "
                f"**decisiva**: al omitir los anómalos {', '.join(_flips)} "
                "cambia(n) de veredicto (ACF_max sólo mide lo que el anómalo "
                "añade a retardos ya significativos, no lo que tapa ni la PACF).\n"
                "→ **Sugerencia:** intervenir antes de fijar los órdenes de esos "
                "retardos.\n"
                "→ **Punto de decisión del analista:** confirma si intervenir ahora."
            )
        elif distortion_level == "moderate":
            # La calibración mira los retardos que identifican el modelo
            # (1..12 y, con estacionalidad, s, 2s, 3s); el ACF_max puede venir
            # de otro (Villaverde m07: k=28, 97 %), que no decide.
            _vent = _cal.ventana_texto if _cal is not None else "ningún retardo"
            _grande = (" La magnitud es grande, pero al" if nivel_magnitud == "strong"
                       else " Al")
            verdict = (
                f"**Distorsión moderada sobre la ACF/PACF** {_cifras}.{_grande} "
                f"omitir los anómalos **ninguno de los retardos que identifican "
                f"el modelo ({_vent}) cambia de veredicto** en la ACF ni en la "
                "PACF: no deciden los órdenes.\n"
                "→ **Sugerencia:** razonable pasar a ARMA; intervenir sigue siendo "
                "opción por adecuación, normalidad o por el suceso en sí.\n"
                "→ **Punto de decisión del analista:** la decisión de intervenir sigue "
                "siendo tuya."
            )
        else:
            verdict = (
                f"**Distorsión leve sobre la ACF/PACF** {_cifras}.\n"
                "→ **Sugerencia:** no hay evidencia clara de distorsión; razonable pasar a "
                "ARMA.\n"
                "→ **Punto de decisión del analista:** la decisión de intervenir sigue "
                "siendo tuya."
            )

        lines += ["", verdict]

        dates = [date for _, _, date in outliers]
        if distortion_level == "strong":
            rec = (
                f"PUNTO DE DECISIÓN (analista): {len(outliers)} anómalo(s) grande(s) en "
                f"{', '.join(dates)} distorsionan FUERTEMENTE la ACF/PACF "
                f"{_cifras} y cambian el veredicto de {', '.join(_flips)}. "
                "Claude debe SUGERIR tratarlos con intervenciones (pulse/step) antes de "
                "identificar (p, q), explicando la distorsión calibrada — pero la decisión "
                "de intervenir ahora vs. pasar a ARMA la confirma el analista."
            )
        elif distortion_level == "moderate" and cambia:
            rec = (
                f"PUNTO DE DECISIÓN (analista): {len(outliers)} anómalo(s) en "
                f"{', '.join(dates)}: distorsión moderada pero decisiva — "
                f"{', '.join(_flips)} cambia(n) de veredicto al omitirlos. "
                "Claude puede sugerir intervenir antes de fijar esos órdenes. "
                "Decide el analista."
            )
        elif distortion_level == "moderate":
            rec = (
                f"Los anómalos en {', '.join(dates)} distorsionan moderadamente la "
                "ACF/PACF pero no cambian el veredicto de ningún retardo. "
                "Razonable pasar a ARMA; la decisión de intervenir es del analista."
            )
        else:
            rec = (
                f"Los anómalos en {', '.join(dates)} tienen impacto leve sobre la ACF/PACF. "
                "Razonable pasar a ARMA; la decisión de intervenir es del analista."
            )

    return Description(
        summary="\n".join(lines),
        figure_b64=b64,
        recommendation=rec,
        data={
            "n_outliers": len(outliers),
            "threshold": threshold,
            "outliers": [{"obs_w": i, "z": z_i, "date": date}
                         for i, z_i, date in outliers],
            "has_distortion": len(outliers) > 0,
            # BUG-0133: los índices REALMENTE omitidos y por qué criterio, para
            # que la tabla de calibración y el veredicto puedan seguir el mismo
            # y no calibrar cada uno por su lado.
            "omitidos": [int(i) for i in extreme_idx],
            "criterio": ("omitir" if omitir is not None else "umbral"),
            "motivo": motivo,
            "acf_contributions": affected_lags,
            "var_outlier_pct": var_max,        # % varianza del mayor anómalo
            "acf_max_pct": max_acf_pct,         # % distorsión ACF en el retardo más afectado
            "distortion_level": distortion_level,  # none|light|moderate|strong
            # BUG-0212: el veredicto de la calibración con el que se ha
            # reconciliado el nivel, para que quien lo presente no calibre
            # por su cuenta y llegue a otro.
            # (None: había anómalos y la calibración no se pudo hacer)
            "ventana": ([x.lag for x in _cal.distorsiones]
                        if _cal is not None else []),          # BUG-0212
            "cambia_la_identificacion": (None if (outliers and _cal is None)
                                         else cambia),
            "flips_ar": [x.lag for x in _cal.flips_ar] if cambia else [],
            "flips_ma": [x.lag for x in _cal.flips_ma] if cambia else [],
            "flips_fabricados": ([x.lag for x in _cal.distorsiones
                                  if "fabricada" in (x.acf_flip, x.pacf_flip)]
                                 if cambia else []),
            "flips_enmascarados": ([x.lag for x in _cal.distorsiones
                                    if "enmascarada" in (x.acf_flip, x.pacf_flip)]
                                   if cambia else []),
            # BUG-0153: la lectura de la Q, una sola, la misma que el pie de la
            # figura. Y su p, que es lo que nadie miraba.
            "q_stat": q_obs, "q_lag": q_lag, "q_pvalue": q_p,
            "q_efecto_pct": efecto,
            "q_lectura": _lect_q.clave,
        },
    )


# ---------------------------------------------------------------------------
# Seasonal parameters (Bloque G)
# ---------------------------------------------------------------------------

def describe_seasonal_params(model) -> Description:
    """
    Visualise estimated cos/sin harmonic coefficients with ±2 SE error bars.

    Two-panel bar chart (cos_k | sin_k) by harmonic index k=1..freq//2.
    Significant bars (|t| > 2) are coloured; non-significant are grey.
    Text table summarises t-ratios and amplitude A_k = sqrt(cos_k²+sin_k²).
    Recommendation flags harmonics that could be dropped.
    """
    import numpy as np

    if model._result is None:
        raise RuntimeError("Model has not been fitted — call model.fit() first.")

    freq = model.series.freq

    # ── extract harmonic parameters in model.params order ──────────────────
    params = list(model.params)
    ses    = list(model.std_errors)
    # BUG-0090: si el modelo vino de un `.pre`, estas SE no son fiables.
    try:
        from art.pipeline import aviso_se_no_fiable
        _origen = aviso_se_no_fiable(model)
    except Exception:
        _origen = ""
    pi_idx = 0
    harmonic_data: dict[int, dict] = {}   # k → {component: (v, se)}

    for itv in (model.interventions or []):
        t    = itv.type
        om   = list(itv.omega)     if itv.omega     else []
        om_f = (list(itv.omega_free)
                if (hasattr(itv, "omega_free") and itv.omega_free)
                else [True] * len(om))
        h    = int(round(getattr(itv, "harmonic", 1)))

        if t in ("cos", "sin", "alter"):
            if om_f[0]:
                v, se = params[pi_idx], ses[pi_idx]
                pi_idx += 1
            else:
                v, se = (om[0] if om else 0.0), 0.0
            k         = (freq // 2) if t == "alter" else h
            component = "cos" if t in ("cos", "alter") else "sin"
            harmonic_data.setdefault(k, {})[component] = (v, se)

        else:
            # El MISMO agujero que en `model_equation`, en el otro recorrido de
            # la misma secuencia: aquí había ramas para `step/pulse/...` y para
            # nada más, así que un `easter` —o cualquier tipo nuevo— no avanzaba
            # el cursor y los armónicos que vinieran DESPUÉS se leían corridos.
            # Un `else` que consume siempre cierra la clase entera (BUG-0097).
            for free in om_f:
                if free:
                    pi_idx += 1

    if not harmonic_data:
        return Description(
            summary="No hay parámetros estacionales (cos/sin) en este modelo.",
            figure_b64=None,
            recommendation="El modelo no contiene armónicos estacionales.",
            data={},
        )

    # ── frequency label helper ──────────────────────────────────────────────
    def _freq_label(k: int) -> str:
        from math import gcd as _gcd
        half = freq // 2
        g    = _gcd(k, half)
        num, den = k // g, half // g
        if den == 1:
            frac = "π" if num == 1 else f"{num}π"
        else:
            frac = f"π/{den}" if num == 1 else f"{num}π/{den}"
        return f"k={k}\n({frac})"

    k_all = sorted(harmonic_data.keys())

    # ── figure ──────────────────────────────────────────────────────────────
    k_cos = [k for k in k_all if "cos" in harmonic_data[k]]
    k_sin = [k for k in k_all if "sin" in harmonic_data[k]]

    # SIN FIGURA — BUG-0128.
    #
    # Aquí había dos paneles de barras, cos y sin, con sus ±2 SE. Se retiran:
    #
    # 1. Era la tabla de abajo, dibujada. Los mismos cos_k, sin_k, SE y t.
    # 2. Y la dibujaba PEOR. Los dos paneles salían con escalas distintas y sin
    #    cero común —uno de 0 a 8, otro de −12 a 0—, así que un sin de −9,22 se
    #    veía como una barra enorme y un cos de +5,11 como una pequeña. La
    #    figura sugería una dominancia que los números no dicen.
    # 3. Y lo único que justificaría dibujar algo aquí —la AMPLITUD A_k, que es
    #    lo que tiene lectura física y lo que se compara entre armónicos— no
    #    estaba en ningún panel. Está en la tabla.
    #
    # El valor de esta herramienta es la tabla y, sobre todo, la advertencia de
    # su docstring: no podar armónicos por el t-ratio antes del MEG (BUG-0010).
    # Eso no necesita dibujo.
    b64 = None

    # ── text table ──────────────────────────────────────────────────────────
    def _fv(v: float) -> str:
        a = abs(v)
        if a == 0:
            return "  0"
        if a >= 0.001:
            return f"{v:+.4f}"   # "+0.1234"  7 chars
        return f"{v:+.2e}"       # "+1.23e-05"  9 chars — use wider col for these

    def _fse(se: float) -> str:
        if se <= 0:
            return "(—)"
        if se >= 0.001:
            return f"({se:.4f})"  # "(0.0456)"  8 chars
        return f"({se:.2e})"      # "(1.23e-05)" 10 chars

    # Use dynamic column widths to accommodate scientific notation for tiny values
    VW = 9   # value column width
    SW = 10  # SE column width

    NA_V  = " " * (VW - 1) + "—"
    NA_SE = " " * (SW - 1) + "—"
    NA_T  = "     —"

    header = (f"{'k':>3}  {'freq':>6}  "
              f"{'cos_k':>{VW}}  {'SE_cos':>{SW}}  {'t_cos':>6}  "
              f"{'sin_k':>{VW}}  {'SE_sin':>{SW}}  {'t_sin':>6}  "
              f"{'A_k':>7}")
    sep = "-" * len(header)
    rows = [header, sep]

    sig_k: list[int] = []
    drop_k: list[int] = []
    table_data = []

    for k in k_all:
        grp = harmonic_data[k]
        cos_v, cos_se = grp.get("cos", (None, None))
        sin_v, sin_se = grp.get("sin", (None, None))

        t_cos = (abs(cos_v) / (cos_se + 1e-12) if cos_v is not None else 0.0)
        t_sin = (abs(sin_v) / (sin_se + 1e-12) if sin_v is not None else 0.0)
        A_k   = math.sqrt(
            (cos_v ** 2 if cos_v is not None else 0.0)
            + (sin_v ** 2 if sin_v is not None else 0.0)
        )

        cos_str = f"{_fv(cos_v):>{VW}}"   if cos_v is not None else NA_V
        cse_str = f"{_fse(cos_se):>{SW}}" if cos_v is not None else NA_SE
        tc_str  = f"{t_cos:>6.2f}"        if cos_v is not None else NA_T
        sin_str = f"{_fv(sin_v):>{VW}}"   if sin_v is not None else NA_V
        sse_str = f"{_fse(sin_se):>{SW}}" if sin_v is not None else NA_SE
        ts_str  = f"{t_sin:>6.2f}"        if sin_v is not None else NA_T

        from math import gcd as _gcd
        half = freq // 2
        g    = _gcd(k, half)
        num, den = k // g, half // g
        frac = (f"π/{den}" if num == 1 else f"{num}π/{den}") if den > 1 else ("π" if num == 1 else f"{num}π")

        rows.append(f"{k:>3}  {frac:>6}  "
                    f"{cos_str}  {cse_str}  {tc_str}  "
                    f"{sin_str}  {sse_str}  {ts_str}  "
                    f"{A_k:>7.4f}")

        sig_cos = cos_v is not None and t_cos > 2
        sig_sin = sin_v is not None and t_sin > 2
        if sig_cos or sig_sin:
            sig_k.append(k)
        else:
            drop_k.append(k)

        table_data.append({
            "k": k, "freq": frac,
            "cos_v": cos_v, "cos_se": cos_se, "t_cos": t_cos if cos_v is not None else None,
            "sin_v": sin_v, "sin_se": sin_se, "t_sin": t_sin if sin_v is not None else None,
            "A_k": A_k,
        })

    name = getattr(model.series, "name", "") or "modelo"
    summary_lines = [
        f"## Parámetros estacionales — {name}  (freq={freq})\n",
        "```",
        *rows,
        "```",
        "",
    ]
    if sig_k:
        summary_lines.append(
            f"**Frecuencias significativas (|t| > 2):** "
            + ", ".join(f"k={k}" for k in sig_k)
        )
    if drop_k:
        summary_lines.append(
            f"**Frecuencias no significativas (|t| ≤ 2 en ambos componentes):** "
            + ", ".join(f"k={k}" for k in drop_k)
        )

    if drop_k:
        # La poda NO está prohibida: está ORDENADA. Un |t| bajo en la frecuencia
        # f no es por sí solo evidencia de que f sobre —también es lo que produce
        # una estacionalidad estocástica, cuya amplitud vaga y promedia hacia
        # cero—, y el modelo nulo del MEG en f ES este armónico. De ahí el orden.
        #
        # Pero hay dos caminos legítimos hasta la poda, y art los ofrecía antes:
        #   * el analista renuncia al MEG y fija la estacionalidad como
        #     determinista: entonces el contraste de simplificación es
        #     exactamente lo que procede;
        #   * el MEG ya corrió y el modelo es mixto: se poda lo que NO declaró
        #     estocástico, y lo que sí se reformula con ifadf[f]=1.
        # Lo que no se hace es podar ANTES y sin decidir cuál de los dos es.
        rec = (
            f"Los armónicos {', '.join(f'k={k}' for k in drop_k)} tienen |t| ≤ 2 "
            f"en ambos componentes. Antes de eliminarlos, decide en qué camino "
            f"estás — un |t| bajo en f también es lo que produce una "
            f"estacionalidad ESTOCÁSTICA en f, y el modelo nulo del MEG en esa "
            f"frecuencia ES este armónico:\n\n"
            f"**(a) Vas a contrastar el MEG** (recomendado si la estacionalidad "
            f"puede evolucionar): **no podes todavía**. Estima un modelo "
            f"adecuado, corre el MEG sobre esas frecuencias, y después poda sólo "
            f"donde NO haya declarado estocástica; las que sí, se reformulan con "
            f"ifadf[f]=1, no se eliminan.\n\n"
            f"**(b) Fijas la estacionalidad como determinista** y renuncias al "
            f"MEG: entonces **procede simplificar ahora** — test RV conjunto del "
            f"Bloque H (`test_seasonal_simplification`) sobre "
            f"{', '.join(f'k={k}' for k in drop_k)}, sobre un modelo cuyos "
            f"residuos no tengan estructura.\n\n"
            f"En un modelo MIXTO ya resuelto, la poda de los armónicos que "
            f"quedan deterministas es el paso final y también procede."
        )
    else:
        rec = (
            "Todos los armónicos son significativos (|t| > 2): no hay "
            "simplificación que proponer por esta vía. Si la estacionalidad "
            "puede evolucionar, la pregunta que queda —si alguna frecuencia es "
            "estocástica— la responde el MEG, no los t-ratios."
        )

    return Description(
        summary="\n".join(summary_lines) + _origen,
        figure_b64=b64,
        recommendation=rec,
        data={"freq": freq, "harmonics": table_data,
              "significant_k": sig_k, "droppable_k": drop_k},
    )


# ---------------------------------------------------------------------------
# Seasonal simplification test (Bloque H)
# ---------------------------------------------------------------------------

def describe_seasonal_simplification(model, freq_list=None,
                                      alpha: float = 0.05) -> Description:
    """
    Joint LR test for eliminating seasonal harmonics from a fitted model.

    H₀: cos_k = sin_k = 0 for all k in freq_list.
    LR ~ χ²(df), df = number of constrained parameters.

    Parameters
    ----------
    model     : fue.Model, already fitted
    freq_list : list[int] | None
        Harmonic indices k to test (None = all free harmonics in model).
    alpha     : significance level (default 0.05)
    """
    from .formal_tests import seasonal_simplification_test
    import scipy.stats as sp_stats

    if model._result is None:
        raise RuntimeError("Model has not been fitted — call model.fit() first.")

    result = seasonal_simplification_test(model, freq_list=freq_list, alpha=alpha)

    freq     = model.series.freq
    name     = getattr(model.series, "name", "") or "modelo"
    ks_str   = ", ".join(f"k={k}" for k in result.harmonics_tested)
    crit_90  = sp_stats.chi2.ppf(0.90, df=result.df)
    crit_95  = sp_stats.chi2.ppf(0.95, df=result.df)
    crit_99  = sp_stats.chi2.ppf(0.99, df=result.df)
    verdict  = ("**RECHAZA H₀** — los armónicos son conjuntamente significativos ✗"
                if result.rejects
                else "**No rechaza H₀** — los armónicos pueden eliminarse ✓")
    stars    = ("***" if result.pvalue < 0.01
                else "** " if result.pvalue < 0.05
                else "*  " if result.pvalue < 0.10
                else "   ")

    lines = [
        f"## Test de simplificación estacional — {name}  (freq={freq})\n",
        f"**H₀:** cos_k = sin_k = 0  para  {ks_str}",
        f"**df** = {result.df}  "
        f"({'2 por armónico regular, 1 para Nyquist' if result.df > 1 else '1 param'})\n",
        "| Estadístico | Valor |",
        "|-------------|-------|",
        f"| logL(libre)       | {result.loglik_free:.4f} |",
        f"| logL(restringido) | {result.loglik_constrained:.4f} |",
        f"| **LR**            | **{result.lr:.4f}** {stars} |",
        f"| p-value           | {result.pvalue:.4f} |",
        "",
        f"Valores críticos χ²({result.df}): "
        f"10%={crit_90:.2f}  5%={crit_95:.2f}  1%={crit_99:.2f}\n",
        f"→ {verdict}",
    ]

    if result.rejects:
        rec = (
            f"Los armónicos {ks_str} son conjuntamente significativos "
            f"(LR={result.lr:.3f} > χ²({result.df}, 5%)={crit_95:.2f}). "
            f"No se pueden eliminar del modelo sin pérdida de ajuste."
        )
    else:
        rec = (
            f"Los armónicos {ks_str} pueden eliminarse: "
            f"LR={result.lr:.3f} < χ²({result.df}, 5%)={crit_95:.2f}, "
            f"p={result.pvalue:.4f}. "
            f"Reformula el modelo sin esos armónicos y reestima."
        )

    return Description(
        summary="\n".join(lines),
        figure_b64=None,
        recommendation=rec,
        data={
            "harmonics_tested": result.harmonics_tested,
            "df": result.df,
            "lr": result.lr,
            "pvalue": result.pvalue,
            "rejects": result.rejects,
            "loglik_free": result.loglik_free,
            "loglik_constrained": result.loglik_constrained,
        },
    )


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _fig_b64(fig) -> str:
    buf = io.BytesIO()
    fig.savefig(buf, format="png", dpi=110, bbox_inches="tight")
    buf.seek(0)
    return base64.b64encode(buf.read()).decode()
