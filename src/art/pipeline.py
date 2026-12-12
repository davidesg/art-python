"""
art.pipeline — execution layer for the Box-Jenkins-Treadway process.

Architectural role (see docs/ARCHITECTURE.md §6): the suite separates
    evidence   (describe.py)
    policy     (policy.py — the decision rules)
    execution  (THIS module — builds, writes, fits and diagnoses a spec)

This module owns the low-level model-construction / .inp I/O primitives
(_make_model, _write_inp, _load_fitted, …) and the two orchestration entry
points used by both the guided and autonomous MCP tools:

    build_and_fit(ts, spec, ...)  — one make→write→fit→diagnose step
    run_full(ts, ...)             — the full autonomous BJT loop

Keeping a single implementation of the outlier-addition loop here removes the
duplication that used to live, copied, inside build_model and batch_build.
"""
from __future__ import annotations

import copy
import os
from dataclasses import dataclass, field, replace


def _load_ts_model(path: str):
    """Load (ts, model) from an .inp file."""
    import fue
    path = os.path.expanduser(path)
    if not os.path.exists(path):
        raise FileNotFoundError(f"File not found: {path}")
    return fue.inp.load(path)


def _campo_anual_nuevo(ts) -> int:
    """El segundo campo de la cabecera de una serie ANUAL nueva.

    No es un periodo: fue (C) lo lee como el número de años que añade ANTES de
    la primera observación en el eje de sus gráficos, para que el eje pueda
    empezar en un año redondo. Para una serie que se carga por primera vez se
    escribe el que lleva el eje a la década: 4 si empieza en 1714 (el eje
    arranca en 1710), 0 si empieza en 1710. La estimación no lo lee.
    Una serie sin fechar conserva el 1.
    """
    if getattr(ts, "numbering", False):
        return 1
    return int(ts.start[0]) % 10


def _write_bare_inp(ts, path: str) -> None:
    """Write a minimal fue .inp with only series data and no model spec."""
    import numpy as np
    freq    = ts.freq
    begyear = int(ts.start[0])
    # El periodo inicial de una serie ANUAL es 1, no el año repetido. `_write_inp`
    # (la otra función de este mismo módulo que emite este formato) ya lo escribía
    # bien; este escritor conservaba la forma antigua — la demostración de por qué
    # dos escritores del mismo formato son un defecto y no una duplicación
    # inocente (BUG-0018).
    begtime = int(ts.start[1]) if freq > 1 else _campo_anual_nuevo(ts)
    n_ifadf = freq // 2 + 1 if freq > 1 else 1
    lines = [
        "************************************************",
        "* Input file for program FUE                   *",
        "* DOCTYPE ATSW-interface SYSTEM                *",
        "************************************************",
        "",
        "** Frequency of time series: either 1(A), 4(Q) or 12(M):",
        f" {freq}",
        "** Number of observations and starting date of time series:",
        f" {ts.nobs} {begtime:2d} {begyear} {ts.name}",
        "** Number of deterministic variables (including seasonal components):",
        " 0",
        "**Number and orders of regular AR operators:",
        " 0",
        "** Number and orders of annual AR operators:",
        " 0",
        "** Number and orders of regular MA operators:",
        " 0",
        "** Number and orders of anual MA operators:",
        " 0",
        "** Number and frequencies of regular AR(2) operators with fixed frequency:",
        " 0",
        "** Number and frequencies of regular MA(2) operators with fixed frequency:",
        " 0",
        "** Mean parameter (mu):",
        "0",
        "** Box-Cox lambda, regular differences and complete annual differences:",
        "1.00 0 0",
        "** Individual factors of the annual difference (from freq 0.0): ",
        " " + " ".join(["0"] * n_ifadf),
        "** ACF/PACF bands (0 Automatic) and reescaling factor: ",
        f" 0 {_RESCALE_FACTOR:.2f}",
        "** Time series (stochastic and non-standard deterministic variables): ",
    ]
    # Los DATOS no son semillas: se escriben con la representación más corta
    # que relee idéntica (BUG-0188). `float()` porque el repr de un np.float64
    # en numpy 2 es «np.float64(…)».
    for v in np.asarray(ts.data, dtype=float):
        lines.append(f"{float(v)!r} ")
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    with open(path, "w") as fh:
        fh.write("\n".join(lines) + "\n")


#: Sello que deja `_load_fitted` en el modelo: de qué clase de fichero viene.
#: Va en el OBJETO y no en una global porque una global mutable ya se demostró
#: el canal equivocado para esto mismo (BUG-0081): con llamadas intercaladas,
#: quien la lee no sabe si es la suya.
ATRIBUTO_ORIGEN = "_art_origen"

# SIN FACTORES — BUG-0168.
#
# Este aviso publicaba cinco cifras con aspecto de magnitud —«al menos 4.23×»,
# «desde 0.46× hasta 4.23×», «de 3.02 y 2.83 a 1.31 y 1.28»— y a continuación
# decía que no hay corrección posible ni cota conocida. Las dos cosas a la vez
# no se sostienen: un número que no se puede aplicar, pegado a una tabla de
# errores típicos, SE APLICA.
#
# Y es lo que pasó. El analista, en la corrida de ES_CPI: «el LLM
# sistemáticamente está observando los SE; aparentemente está calculando el
# sesgo, pero ¿cómo lo hace? No tiene ningún algoritmo para calcular el sesgo de
# los SE.» No lo tiene, y no hacía falta: repetía nuestras cifras.
#
# El proyecto ya rozó esta esquina una vez. La primera versión decía «entre
# 0.46× y 3.47×», se leyó como una cota, y el arreglo fue añadir «al menos» — se
# atacó la FORMA (rango contra cota) y no el fondo, que es publicar una magnitud
# de sesgo que nadie ha calculado.
#
# Lo que el aviso puede afirmar es que el número no sirve, y por qué. Cuánto se
# desvía no se sabe: no hay estimador de eso.
AVISO_SE_DESDE_PRE = (
    "⚠ **Este modelo se estimó desde un `.pre`, así que estas desviaciones "
    "típicas NO son fiables.** Reestimar desde el óptimo hace que BFGS no itere "
    "y la covarianza se quede en la semilla, que es un valor arbitrario (2/n) y "
    "no una medida de la curvatura.\n\n"
    "**No hay forma de saber cuánto se desvían.** La covarianza del BFGS es un "
    "subproducto del CAMINO del optimizador, así que la distancia al valor "
    "correcto depende de por dónde se pasó — no de una cantidad estimable. No "
    "es un sesgo con magnitud: es ruido sin cota. Cualquier cifra que se dé "
    "aquí sería la de un caso, no la de éste.\n\n"
    "**Y cambia decisiones, no sólo números.** Se han visto armónicos pasar de "
    "conservarse a podarse según de dónde viniera la SE — que es exactamente la "
    "decisión del nodo estacional.\n\n"
    "Los **valores** sí son exactos (la verosimilitud coincide a seis "
    "decimales), y por eso residuos, figuras y diagnosis no están afectados. "
    "Lo que está afectado es todo lo que lleve un error típico: razones t, "
    "Wald, intervalos.\n\n"
    "Para tenerlas bien: reestima desde el `.inp` correspondiente, o lee el "
    "`.out` del modelo, que trae la covarianza de aquella estimación "
    "(BUG-0090). La raíz del problema está en `fue/bugs/BUG-0015`."
)


# ── LAS TRES OPERACIONES DEL CONTRATO ────────────────────────────────────────
#
# `_load_fitted` significaba dos cosas a la vez —«estima esto» y «déjame mirar
# esto»— y el contrato de ficheros distingue tres. Que sean tres funciones no es
# ceremonia: hace que **el sitio que llama declare lo que necesita**, y con eso
# el aviso deja de ser genérico.
#
#     estimar(inp)        exige `.inp`; promete desviaciones típicas válidas.
#     mirar(inp|pre)      acepta los dos; NO promete SE. Residuos, figuras,
#                         diagnosis, previsión: todo eso depende de los VALORES,
#                         que en un `.pre` son exactos.
#     art.outfile.lee_out el registro, sin tocar el motor. Es la operación que
#                         no existía y que el `.out` legible hizo posible.
#
# La consecuencia práctica: `mirar` NO avisa, porque no promete nada que el
# `.pre` estropee. Avisar ahí sería ruido, y el ruido cuesta tokens —que es lo
# que abrió esta línea de trabajo—. `estimar` sí avisa (BUG-0090).


class ErrorDeContrato(ValueError):
    """El sitio que llama pidió una operación que el convenio no permite.

    No es un fallo del análisis ni un error de programación: es que se pidió
    estimar desde un `.pre`, o algo equivalente. Lleva su propio tipo para que
    la capa que presenta pueda enseñar EL MENSAJE y no un traceback — un
    rechazo ilegible es peor que el aviso que sustituye (BUG-0159).
    """


def estimar(path: str):
    """Carga y ESTIMA un modelo. Con fue ≥ 0.1.17 acepta `.inp` y `.pre`; con
    un fue anterior **exige `.inp`: un `.pre` se RECHAZA.**

    **Con fue ≥ 0.1.17 (fue/BUG-0015 arreglado).** Los errores típicos salen del
    hessiano EN el óptimo, así que reestimar un `.pre` da los mismos que el
    `.inp` (difieren en 6.5e-9): la razón del rechazo desaparece y el `.pre` se
    acepta. Si en ese óptimo fue tiene que caer al BFGS (frontera, hessiano no
    definido positivo), `se_method` lo dice y `aviso_se_no_fiable` avisa.

    El convenio es `.inp(t−1) → .pre(t−1) → .inp(t) → .pre(t)`: sólo el `.inp`
    se usa para estimar; el `.pre` sirve para modificar y crear el `.inp`
    siguiente, y para saltar a `drtran` o `drvec`.

    **Por qué se rechaza y ya no se avisa — BUG-0159.** Estimar desde un `.pre`
    arranca EN el óptimo: el BFGS no tiene adónde ir, apenas itera y la
    covarianza se queda en la semilla. Los VALORES salen exactos y las
    desviaciones típicas no, así que el fallo es invisible — el fichero parece
    hacer round-trip.

    Esto se avisaba desde BUG-0090 y **siguió dando problemas**, por dos razones
    que se ven juntas: el aviso es un `RuntimeWarning` que ningún carril lee, y
    la función era alcanzable bajo el alias `_load_fitted`, un nombre que se lee
    como «carga el modelo ajustado» y no como «estima». Veinte herramientas la
    llamaban así. **Una regla sostenida por disciplina no es una regla**: si el
    convenio dice que nunca se estima desde un `.pre`, la función que estima
    tiene que negarse.

    Para lo demás está `mirar()`, que acepta los dos porque residuos, figuras,
    diagnosis y previsión dependen de los VALORES, y en un `.pre` son exactos.
    """
    import fue
    path = os.path.expanduser(path)
    if not os.path.exists(path):
        raise FileNotFoundError(f"File not found: {path}")
    from art.diagnosis import fue_calcula_hessiano
    if path.lower().endswith(".pre") and not fue_calcula_hessiano():
        hermano = path[:-4] + ".inp"
        salida = (f"Usa `{os.path.basename(hermano)}`, que está al lado."
                  if os.path.exists(hermano) else
                  "Usa el `.inp` del que salió, o `mirar()` si no necesitas "
                  "desviaciones típicas.")
        raise ErrorDeContrato(
            f"No se estima desde un `.pre` ({os.path.basename(path)}). Un "
            f"`.pre` lleva los valores del ÓPTIMO como semilla: el optimizador "
            f"arranca ahí, apenas itera y la covarianza se queda en la semilla "
            f"del BFGS, así que las desviaciones típicas salen mal mientras los "
            f"valores salen bien — el fallo es invisible. {salida} "
            f"Si sólo vas a mirar residuos, figuras o diagnosis, usa `mirar()`; "
            f"y si lo que quieres son las SE del modelo tal como se estimó, "
            f"léelas del `.out` (art/bugs/BUG-0090, BUG-0159).")
    ts, m = fue.load(path)
    m.fit()
    try:
        setattr(m, ATRIBUTO_ORIGEN,
                "pre" if path.lower().endswith(".pre") else "inp")
    except Exception:                                    # pragma: no cover
        pass
    return ts, m


def mirar(path: str):
    """Carga y ajusta para MIRAR: residuos, figuras, diagnosis, previsión.

    Acepta `.inp` y `.pre` sin avisar, y eso es lo que la distingue de
    `estimar()`. No es laxitud: es que lo que se va a mirar **depende de los
    valores**, y en un `.pre` los valores son exactos —la verosimilitud coincide
    a seis decimales—. Lo único que un `.pre` estropea es la covarianza, y quien
    llama aquí declara que no la va a usar.

    Avisar igualmente sería ruido, y el ruido cuesta tokens: el LLM tiene que
    parar a averiguar si el aviso le concierne. Ése es exactamente el coste que
    este contrato viene a quitar.

    Si acabas necesitando un error típico, no es esta función: es `estimar()`
    sobre el `.inp`, o `art.outfile.lee_out` sobre el `.out`.
    """
    import fue
    path = os.path.expanduser(path)
    if not os.path.exists(path):
        raise FileNotFoundError(f"File not found: {path}")
    ts, m = fue.load(path)
    m.fit()
    try:
        setattr(m, ATRIBUTO_ORIGEN,
                "pre" if path.lower().endswith(".pre") else "inp")
    except Exception:                                    # pragma: no cover
        pass
    return ts, m


#: Nombre histórico de `estimar`. Se conserva porque lo usan 17 herramientas y
#: renombrarlas todas de golpe mezclaría dos cambios en un commit; el contrato
#: ya está declarado en los nombres nuevos.
# El alias que hacía invisible la operación — BUG-0159.
#
# `_load_fitted` se lee como «carga el modelo ajustado». Lo que hace es ESTIMAR.
# Veinte herramientas lo llamaban por ese nombre, y con él la regla «nunca se
# estima desde un `.pre`» dependía de que quien escribiera una herramienta nueva
# supiera que un nombre inocuo escondía una estimación.
#
# Se conserva para no romper llamadores externos, pero heredando el rechazo: lo
# que cambia es que ahora la operación se declara en el sitio que llama.
_load_fitted = estimar


def viene_de_pre(model) -> bool:
    """¿Este modelo se estimó desde un `.pre`? Ver `_load_fitted`."""
    return getattr(model, ATRIBUTO_ORIGEN, None) == "pre"


def aviso_se_no_fiable(model) -> str:
    """El aviso, o "" si no procede. Para pegarlo junto a una tabla de SE.

    Desde fue 0.1.17 el origen ya no basta: si los errores típicos son del
    hessiano en el óptimo (`se_method == "fdhess"`), un `.pre` da los mismos que
    el `.inp` y no hay nada que avisar. Sólo si fue cayó al BFGS —o es un fue
    anterior, sin `se_method`— el `.pre` vuelve a ser la causa del problema.
    """
    from art.diagnosis import se_del_hessiano, _build_param_labels
    if not viene_de_pre(model) or se_del_hessiano(getattr(model, "_result", None)):
        return ""
    # BUG-0248: sin parámetros libres —un (0,1,0) sin deterministas— no hay
    # ninguna desviación típica a la que afecte el aviso.
    try:
        if not _build_param_labels(model):
            return ""
    except Exception:
        pass
    return "\n\n" + AVISO_SE_DESDE_PRE


def _obs_to_date(begyear, begtime, freq, at_0based):
    """Convert 0-based obs index to (period, year) for writing .inp files."""
    offset = begtime - 1 + at_0based
    return offset % freq + 1, begyear + offset // freq


class OptimoSeMovio(ValueError):
    """La reestimación en frío no llegó al mismo óptimo."""


def reestima_en_frio(pre_path: str, output_inp: str, k: float = 1.0,
                     tol: float = 1e-5):
    """Verifica el óptimo de un `.pre` y saca SE de un camino de verdad — BUG-0174.

    **El problema.** Un modelo que converge en pocas iteraciones —porque arrancó
    cerca del óptimo, que es lo que el encadenado por `.pre` hace a propósito—
    deja la covarianza en la semilla del BFGS, √(2/n). Las SE salen mal y los
    valores bien, así que el fallo es invisible (BUG-0027, fue/BUG-0015).

    **La tentación, y por qué es mala.** Reestimar con las semillas a CERO fuerza
    iteraciones y arregla las SE. En el run 4 funcionó — ℓ coincidió a 1,3e-09.
    Pero:

    * con las semillas a 0 el optimizador arranca **fuera de la cuenca** y puede
      caer en otra. Un óptimo distinto con ℓ mejor sería **otro modelo**, no el
      mismo mejor estimado — y se adoptaría creyendo haber «verificado» el
      anterior;
    * y si eso se vuelve práctica, **el `.pre` deja de ser lo que es**. Su
      invariante —reejecutarlo no mueve los números— y la cadena
      `.inp(t−1) → .pre(t−1) → .inp(t)` sólo significan algo si cada eslabón
      arranca donde acabó el anterior.

    **Lo que hace esto.** Perturba cada parámetro libre **una desviación típica**
    —`v ± k·SE`, con signos alternos— reestima, y **compara ℓ**. Una SE es la
    escala natural: lejos para que el optimizador tenga que trabajar, cerca para
    no cambiar de cuenca. Cuando no hay SE utilizable se cae a un 10 % relativo.

    Devuelve `(modelo, informe)` con `informe["veredicto"]` en:

        "verificado"   |Δℓ| ≤ tol — mismo óptimo; las SE nuevas son las buenas
        "mejora"       ℓ sube: el `.pre` NO era el óptimo. Hallazgo, no éxito
        "no_llego"     ℓ baja: la corrida en frío no alcanzó; sus SE no valen

    **Sólo el primero autoriza a usar las SE nuevas**, y por eso el veredicto va
    en el resultado y no en un comentario: la corrida del run 4 acertó y nadie lo
    comprobó, que es la diferencia entre evidencia y suerte.

    **QUÉ verifica exactamente**, que no es lo que parece a primera vista: que el
    arranque PERTURBADO llega al mismo óptimo que el arranque en caliente. NO
    verifica que los valores guardados en el `.pre` sean óptimos — `fue` los
    reajusta al cargarlos, así que si el `.pre` mentía, `ℓ₀` ya es el óptimo
    corregido y la comparación sale «verificado» igualmente. Para lo otro está el
    invariante del convenio: reejecutar un `.pre` no mueve los números.

    Es la pregunta que importa aquí —¿me he cambiado de cuenca?— y conviene no
    confundirla con la otra.

    La perturbación es **determinista** —signos alternos, sin azar— para que dos
    ejecuciones den lo mismo: un instrumento de verificación que no se puede
    repetir no verifica.
    """
    import fue
    import numpy as np

    ts, m0 = fue.load(pre_path)
    if getattr(m0, "_result", None) is None:
        m0.fit()
    l0 = float(m0._result.loglik)
    # `res or []` sobre un ARRAY levanta ValueError: es la trampa de BUG-0158,
    # que allí mató un arreglo entero dentro de un `except` mudo. Aquí no hay
    # `except` que la tape, así que revienta a la cara — que es mejor.
    _se_raw = getattr(m0._result, "std_errors", None)
    se0 = (np.asarray(_se_raw, dtype=float) if _se_raw is not None
           else np.array([], dtype=float))

    m = copy.deepcopy(m0)
    m._result = None

    # Recorrido de los parámetros LIBRES en el orden de `fue`: ω/δ de cada
    # intervención, AR, AR_s, MA, MA_s, μ. El mismo orden que `std_errors`.
    j = 0
    signo = 1.0

    def _tocar(v):
        nonlocal j, signo
        paso = (float(se0[j]) * k if j < len(se0) and se0[j] > 0
                else abs(float(v)) * 0.10)
        if paso <= 0:
            paso = 0.01
        j += 1
        signo = -signo
        return float(v) + signo * paso

    for itv in (m.interventions or []):
        for lst, free in (("omega", "omega_free"), ("delta", "delta_free")):
            vals = list(getattr(itv, lst, None) or [])
            msk = list(getattr(itv, free, None) or [True] * len(vals))
            for i in range(len(vals)):
                if i >= len(msk) or msk[i]:
                    vals[i] = _tocar(vals[i])
            if vals:
                setattr(itv, lst, vals)

    for fac, free in (("ar", "ar_free"), ("ar_s", "ar_s_free"),
                      ("ma", "ma_free"), ("ma_s", "ma_s_free")):
        factores = [list(f) for f in (getattr(m, fac, None) or [])]
        mascaras = list(getattr(m, free, None) or [])
        for kk, f in enumerate(factores):
            msk = (mascaras[kk] if (kk < len(mascaras) and mascaras[kk] is not None)
                   else [True] * len(f))
            for i in range(len(f)):
                if i >= len(msk) or msk[i]:
                    # los operadores viven dentro del círculo: se acota para no
                    # salir de la región admisible al perturbar
                    f[i] = max(-0.98, min(0.98, _tocar(f[i])))
        if factores:
            setattr(m, fac, factores)

    if getattr(m, "estimate_mu", False):
        m.mu0 = _tocar(getattr(m, "mu0", 0.0) or 0.0)

    m.fit()
    l1 = float(m._result.loglik)
    d = l1 - l0
    veredicto = ("verificado" if abs(d) <= tol else
                 "mejora" if d > 0 else "no_llego")

    _write_inp(ts, m, output_inp, refactor=getattr(m, "refactor", None))

    from art.diagnosis import bfgs_seed_var
    sem = bfgs_seed_var(m0._result)
    def _en_la_semilla(r):
        _raw = getattr(r, "std_errors", None)
        se = (np.asarray(_raw, dtype=float) if _raw is not None
              else np.array([], dtype=float))
        if sem is None or sem <= 0 or not se.size:
            return 0
        raiz = float(np.sqrt(sem))
        return int(np.sum(np.abs(se - raiz) / raiz < 0.05))

    return m, {
        "veredicto": veredicto,
        "loglik_pre": l0, "loglik_frio": l1, "delta": d, "tol": tol,
        "niter_pre": int(getattr(m0._result, "niter", 0) or 0),
        "niter_frio": int(getattr(m._result, "niter", 0) or 0),
        "en_la_semilla_antes": _en_la_semilla(m0._result),
        "en_la_semilla_despues": _en_la_semilla(m._result),
        "npar": int(m._result.npar),
        "k": k,
    }


class ErrorDeExtension(ValueError):
    """Lo que se pide no es una EXTENSIÓN de esta serie."""


def extiende_muestra(pre_path: str, datos_nuevos, output_inp: str,
                     tolerancia: float = 1e-8):
    """El mismo modelo sobre una muestra MÁS LARGA — BUG-0173.

    Extender la muestra es una operación **del método**, no una comodidad: es
    como se valida un modelo contra lo que vino después, y como se incorpora un
    episodio nuevo sin rehacer la identificación. El convenio de ficheros lo
    promete cuando dice que el `.pre` encadena modelos; y sin embargo la única
    vía era **editar el `.inp` a mano** —el número de observaciones y el bloque
    de datos—, con dos costes: equivocarse, y que lo editado a mano **no queda
    en el guion**, así que el recorrido pierde el punto donde la muestra cambió.

    Qué conserva: TODO. Deterministas con sus posiciones, ARMA regular y
    estacional, operadores de frecuencia fija, `ifadf`, μ, Box-Cox y `refactor`.
    Los valores estimados siguen siendo las semillas, que es lo que un `.pre` es.

    **Qué NO hace: reestimar.** Extender la muestra y reestimar son dos
    decisiones, y la segunda es del analista.

    Las dos comprobaciones, y las dos son negativas:

    * **La serie nueva tiene que EMPEZAR donde la vieja.** Si empieza antes, las
      posiciones `at` de todas las intervenciones se desplazan y el modelo
      resultante pone cada suceso en otra fecha — que es BUG-0172 por otra vía.
    * **Y tiene que CONTENER a la vieja.** Si los valores del tramo común no
      coinciden, no es la misma serie extendida: es otra serie, y heredar una
      especificación ajustada sobre datos distintos no significa nada.

    Devuelve `(ts_nueva, modelo, n_añadidas)`.
    """
    import fue
    import numpy as np

    ts_old, m = fue.load(pre_path)

    if isinstance(datos_nuevos, fue.TimeSeries):
        ts_new = datos_nuevos
    else:
        y = np.asarray(list(datos_nuevos), dtype=float)
        ts_new = fue.TimeSeries(y.tolist(), freq=ts_old.freq,
                                start=tuple(ts_old.start), name=ts_old.name)

    if tuple(ts_new.start) != tuple(ts_old.start):
        raise ErrorDeExtension(
            f"La serie nueva empieza en {tuple(ts_new.start)} y la del modelo "
            f"en {tuple(ts_old.start)}. Extender por el PRINCIPIO desplaza la "
            f"posición de todas las intervenciones, así que cada suceso "
            f"quedaría en otra fecha. Recorta la serie nueva para que empiece "
            f"donde la del `.pre`.")
    if int(ts_new.freq) != int(ts_old.freq):
        raise ErrorDeExtension(
            f"Frecuencias distintas: {ts_new.freq} contra {ts_old.freq}.")

    n_old, n_new = int(ts_old.nobs), int(ts_new.nobs)
    if n_new < n_old:
        raise ErrorDeExtension(
            f"La serie nueva tiene {n_new} observaciones y la del modelo "
            f"{n_old}: eso no es extender, es recortar.")

    a = np.asarray(ts_old.data, dtype=float)
    b = np.asarray(ts_new.data, dtype=float)[:n_old]
    d = np.abs(a - b)
    mal = int(np.sum(d > tolerancia * np.maximum(1.0, np.abs(a))))
    if mal:
        i = int(np.argmax(d))
        raise ErrorDeExtension(
            f"El tramo común NO coincide: {mal} de {n_old} observaciones "
            f"difieren (la mayor en la posición {i + 1}: {a[i]} contra "
            f"{b[i]}). No es esta serie extendida, es otra — y heredar una "
            f"especificación ajustada sobre otros datos no significa nada.")

    _write_inp(ts_new, m, output_inp,
               refactor=getattr(m, "refactor", None))
    return ts_new, m, n_new - n_old


def _exacto(v, decimales):
    """`v` con `decimales` decimales si así relee idéntico; si no, con los
    mínimos que lo consigan. Para lo que es ESPECIFICACIÓN y no semilla —un
    parámetro FIJO, λ, un armónico, una frecuencia fija—: redondearlo no
    re-siembra, cambia el modelo (fue/bugs/BUG-0021)."""
    v = float(v)
    for d in range(decimales, 18):
        t = f"{v:.{d}f}"
        if float(t) == v:
            return t
    return repr(v)


def _coef(v, free, decimales=6):
    """Semilla libre con su formato de siempre; valor FIJO, exacto."""
    return f"{float(v):.{decimales}f}" if free else _exacto(v, decimales)


def _write_inp(ts, model, output_path: str, refactor: float | None = None) -> None:
    """
    Write a fue .inp file from a (ts, model) pair.

    Replicates the format produced by gtk_fue file_io.c:write_inp_file().
    Handles cos/sin/alter/pulse/step/ramp deterministic variables and
    AR/MA operators (regular and seasonal).

    `refactor` es explícito **a propósito** (BUG-0085). La suite estima sobre
    100·log(y) —`_RESCALE_FACTOR`— y `fue.Model` trae `refactor=1.0` por
    defecto, así que un modelo construido a mano sin pasarlo sale en otra
    escala y esta función lo registraba fielmente. El `getattr` con red que
    había aquí nunca saltaba: encontraba el 1.0 del defecto, que es *truthy*.

    Si no se pasa, se escribe lo que declare el modelo —no se adivina— pero se
    AVISA cuando difiere de la convención, porque ℓ, AIC y BIC no son
    comparables entre escalas: difieren en n·ln(refactor).
    """
    import numpy as np
    freq = ts.freq
    start = ts.start
    start_list = list(start) if hasattr(start, '__iter__') else [int(start), 1]
    beg_year   = start_list[0]
    beg_period = start_list[1] if freq > 1 else 1
    n    = ts.nobs
    name = ts.name or "series"

    itvs = list(model.interventions or [])
    ndet = len(itvs)

    def _itv_line(itv):
        t = itv.type
        if t in ("pulse", "impulse", "compimp"):
            period, year = _obs_to_date(beg_year, beg_period, freq, itv.at)
            c_type = "compimp" if t == "compimp" else "impulse"
            return f"{c_type} {period} {year}" if freq > 1 else f"{c_type} {year}"
        elif t in ("step", "ramp"):
            period, year = _obs_to_date(beg_year, beg_period, freq, itv.at)
            return f"{t} {period} {year}" if freq > 1 else f"{t} {year}"
        elif t in ("cos", "sin"):
            # El armónico es especificación: `int()` convertía un cos 1.5 en
            # cos 1, otro regresor.
            h = getattr(itv, "harmonic", 1)
            return f"{t} {_exacto(h, 0)}"
        elif t == "alter":
            return "alter"
        elif t in ("trend", "easter"):
            return t
        else:
            return t  # unknown: just emit the type name

    lines = [
        "************************************************",
        "* Input file for program FUE                   *",
        "* DOCTYPE ATSW-interface SYSTEM                *",
        "************************************************",
        "",
        "** Frequency of time series: either 1(A), 4(Q) or 12(M):",
        # Una serie SIN FECHAR vuelve como `number`, no como anual con un año
        # inventado (fue/bugs/BUG-0018).
        " number" if getattr(ts, "numbering", False) else f" {freq}",
        "** Number of observations and starting date of time series:",
    ]
    if freq > 1:
        lines.append(f" {n}  {beg_period} {beg_year} {name}")
    else:
        # Anual: se devuelve el campo con que se leyó el fichero, como hace
        # fue (C) (fue/bugs/BUG-0034); 1 si el lector no lo trae.
        lines.append(f" {n}  {int(getattr(ts, 'annual_field', 1))} {beg_year} {name}")

    lines += [
        "** Number of deterministic variables (including seasonal components):",
        f"{ndet}",
    ]

    if ndet > 0:
        lines.append("**")
        for itv in itvs:
            lines.append(_itv_line(itv))
        lines.append("**")

        # Omega orders (MA order of each det var's transfer function)
        omega_orders = []
        for itv in itvs:
            om = itv.omega if hasattr(itv, "omega") and itv.omega else [0.0]
            omega_orders.append(len(om) - 1)
        lines.append(" ".join(str(o) for o in omega_orders))

        # Omega coefs per det var
        for itv in itvs:
            om   = itv.omega      if (hasattr(itv, "omega")      and itv.omega)      else [0.0]
            omf  = itv.omega_free if (hasattr(itv, "omega_free") and itv.omega_free) else [True] * len(om)
            lines.append("**")
            for v, f in zip(om, omf):
                lines.append(f"{_coef(v, f)}  {1 if f else 0}")

        # Delta orders
        lines.append("**")
        delta_orders = []
        for itv in itvs:
            dl = itv.delta if hasattr(itv, "delta") and itv.delta else []
            delta_orders.append(len(dl))
        lines.append(" ".join(str(o) for o in delta_orders))

        # Delta coefs (only where delta_order > 0)
        for itv, dord in zip(itvs, delta_orders):
            if dord > 0:
                dl  = itv.delta
                dlf = itv.delta_free if (hasattr(itv, "delta_free") and itv.delta_free) else [True] * dord
                lines.append("**")
                for v, f in zip(dl, dlf):
                    lines.append(f"{_coef(v, f)}  {1 if f else 0}")

    def _arma_block(factors, free_lists, orders, label):
        n_ops = len(factors)
        if n_ops == 0:
            return [f"** {label}", "0"]
        order_str = " ".join(str(o) for o in orders)
        block = [f"** {label}", f"{n_ops} {order_str}"]
        for coefs, frees in zip(factors, free_lists):
            block.append("**")
            for v, f in zip(coefs, frees):
                block.append(f"{_coef(v, f)}  {1 if f else 0}")
        return block

    def _free_or_default(factors, free_lists):
        """Return free_lists if present, else list of all-True lists matching factors."""
        if free_lists is None:
            return [[True] * len(f) for f in factors]
        return free_lists

    ar   = model.ar   or []
    ar_f = _free_or_default(ar,   model.ar_free)
    ma   = model.ma   or []
    ma_f = _free_or_default(ma,   model.ma_free)
    ar_s = model.ar_s or []
    ar_sf= _free_or_default(ar_s, model.ar_s_free if hasattr(model, "ar_s_free") else None)
    ma_s = model.ma_s or []
    ma_sf= _free_or_default(ma_s, model.ma_s_free if hasattr(model, "ma_s_free") else None)

    def _orders(factors):
        return [len(f) for f in factors]

    # ── EL RODEO DEL SEGFAULT ────────────────────────────────────────────
    # Un `.inp` que declara CERO factores ARMA de todos los tipos mata al
    # binario `fue` con SIGSEGV: es fue/BUG-0013, arreglado en el puente de
    # Python —por eso `estimar()` funciona— y todavía vivo en el ejecutable y en
    # las wheels sin ese desvío.
    #
    # Y no es hipotético: 178 de 4.505 `.inp` del ecosistema no declaran ningún
    # factor, entre ellos ITCER, PGAS y RATIO —las tres series del TFM en curso—.
    # Comprobado contra /usr/local/bin/fue: SIGSEGV.
    #
    # El rodeo es el que los ficheros antiguos ya usaban sin saber por qué:
    # declarar un AR(1) FIJADO EN CERO. Es el mismo modelo —parámetro fijo, no
    # entra en la verosimilitud ni en npar— y no mueve un dígito.
    #
    # Lo que sí cambia, y conviene saberlo: al releer ese fichero el modelo trae
    # `ar=[[0.0]]`, `ar_free=[[False]]`, así que aparece en la spec del guion.
    # Es visible, no silencioso, y alinea a `art` con la convención que el resto
    # del ecosistema ya seguía. El arreglo de fondo —la escritura fuera de rango
    # con p=q=0 en el C— sigue pendiente (fue/BUG-0013, sección TODO).
    if not any((ar, ar_s, ma, ma_s,
                getattr(model, "ar_f", None), getattr(model, "ma_f", None))):
        ar   = [[0.0]]
        ar_f = [[False]]

    lines += _arma_block(ar,   ar_f,  _orders(ar),  "Number and orders of regular AR operators:")
    lines += _arma_block(ar_s, ar_sf, _orders(ar_s), "Number and orders of annual AR operators:")
    lines += _arma_block(ma,   ma_f,  _orders(ma),  "Number and orders of regular MA operators:")
    lines += _arma_block(ma_s, ma_sf, _orders(ma_s), "Number and orders of anual MA operators:")

    # Fixed-frequency AR2/MA2
    ar2f = getattr(model, "ar_f", None) or []
    ma2f = getattr(model, "ma_f", None) or []

    def _ffixed_block(factors, label):
        if not factors:
            return [f"** {label}", "0"]
        freqs_str = " ".join(_exacto(f.freq, 0) for f in factors)
        block = [f"** {label}", f"{len(factors)} {freqs_str}"]
        for f in factors:
            block.append("**")
            block.append(f"{_coef(f.coef, f.free)}  {1 if f.free else 0}")
        return block

    lines += _ffixed_block(ar2f, "Number and frequencies of regular AR(2) operators with fixed frequency:")
    lines += _ffixed_block(ma2f, "Number and frequencies of regular MA(2) operators with fixed frequency:")

    # Mean
    mu      = float(getattr(model, "mu0", 0.0) or 0.0)
    mu_free = bool(getattr(model, "estimate_mu", False) or False)
    lines += ["** Mean parameter (mu):"]
    if mu_free:
        lines.append(f"{mu:.6f} 1")
    elif mu:
        # Una μ FIJA no nula es parte del modelo: con «0» desaparecía al
        # releer (el hermano en art de fue/bugs/BUG-0021).
        lines.append(f"{_exacto(mu, 6)} 0")
    else:
        lines.append("0")

    # Box-Cox and differences
    lam = model.boxlam if model.boxlam is not None else 1.0
    d   = model.d   or 0
    D   = model.D   or 0
    lines += [
        "** Box-Cox lambda, m. Regular differences and complete annual differences:",
        f" {_exacto(lam, 2)}  {d}  {D}",
        "** Individual factors of the annual difference (starting at freq 0.0):",
    ]
    if freq > 1:
        ifadf = getattr(model, "ifadf", None)
        # BUG-0026: `fue.Model` guarda una LISTA VACÍA cuando no se pasa ifadf,
        # no None, así que una guarda `is None` no la cubre y el join emitía la
        # línea VACÍA. `ifadf` indexa las frecuencias desde f=0, de modo que la
        # línea tiene siempre `freq//2 + 1` entradas — «0 0 0» en trimestral,
        # «0 0 0 0 0 0 0» en mensual — y el lector cuenta esas posiciones. Sin
        # ellas se desincroniza y consume la línea del Box-Cox.
        if not ifadf:
            ifadf = [0] * (freq // 2 + 1)
        lines.append(" ".join(str(v) for v in ifadf))
    else:
        lines.append(" 0")

    if refactor is None:
        refactor = float(getattr(model, "refactor", None) or _RESCALE_FACTOR)
        # BUG-0257: se compara con el factor que da la regla para esta serie
        # y esta transformación (100 salvo que deje la serie fuera de la
        # banda), no con 100 a secas.
        _de_regla = factor_de_reescala(ts, getattr(model, "boxlam", 1.0),
                                       getattr(model, "d", 0), getattr(model, "D", 0))
        if abs(refactor - _RESCALE_FACTOR) > 1e-9 and abs(refactor - _de_regla) > 1e-9:
            import warnings
            warnings.warn(
                f"art: se escribe {output_path} con factor de reescala "
                f"{refactor:g}, y la convención de la suite es "
                f"{_RESCALE_FACTOR:g} (estima sobre {_RESCALE_FACTOR:g}·log y, "
                "que es lo que hace que σ̂ₐ se lea en tanto por ciento). Los "
                "ℓ/AIC/BIC de este modelo difieren de los del resto en "
                "n·ln(factor) y NO son comparables con ellos. Si es "
                "deliberado, pasa `refactor=` explícito para silenciar este "
                "aviso (art/bugs/BUG-0085).",
                RuntimeWarning, stacklevel=2)
    cbands = float(getattr(model, "cbands", 0.0) or 0.0)
    lines += [
        "** ACF/PACF bands (0 Automatic) and reescaling factor:",
        (f" {cbands:.2f} " if cbands else " 0 ") + _formato_del_factor(refactor),
        "** Time series (stochastic and non-standard deterministic variables):",
    ]
    # BUG-0187. Detrás de la serie va UNA COLUMNA POR CADA DETERMINISTA NO
    # ESTÁNDAR, en el orden en que se declararon —el que asume el lector—. La
    # etiqueta de la sección lo dice; esta función sólo escribía la primera, y
    # el regresor externo volvía idénticamente cero. Sin datos no se escribe:
    # declarar el determinista y omitir su columna es un fichero que miente.
    cols = []
    for k, itv in enumerate(itvs):
        if itv.type != "custom":
            continue
        dat = getattr(itv, "data", None)
        if dat is None or len(dat) < n:
            raise ValueError(
                f"art: el determinista no estándar #{k + 1} no trae datos para "
                f"las {n} observaciones; sin su columna {output_path} no "
                f"representaría el modelo (BUG-0187).")
        cols.append(np.asarray(dat, dtype=float))
    # BUG-0188. Los DATOS no son semillas: `.6f` los redondeaba para siempre.
    # Se escribe la representación más corta que relee idéntica (`float()`
    # porque el repr de un np.float64 en numpy 2 es «np.float64(…)»).
    for i, v in enumerate(np.asarray(ts.data, dtype=float)):
        lines.append(f"{float(v)!r} " + "".join(f" {float(c[i])!r}" for c in cols))

    # BUG-0084 §3. El directorio se crea. La ruta que el propio nodo guiado
    # sugiere en su «próximo paso» es `cases/<serie>/work/...`, que todavía no
    # existe: la PRIMERA llamada del ciclo reventaba con un FileNotFoundError
    # sobre una ruta que art acababa de proponer.
    _dir = os.path.dirname(output_path)
    if _dir:
        os.makedirs(_dir, exist_ok=True)
    with open(output_path, "w") as fh:
        fh.write("\n".join(lines) + "\n")


# ── ARMA starting values: Yule-Walker (AR) + Hannan-Rissanen (MA) ───────────
# New AR/MA parameters are initialised from data-driven pre-estimations instead
# of crude constants (old: AR 0.0, MA -0.3), so each iterative step starts near
# the optimum. fue stores MA in the Box-Jenkins convention N_t = (1 - θB) a_t
# (θ>0), so Hannan-Rissanen returns θ = -b (b = regression coef on the innovation
# proxy). The MEG over-differencing witness keeps its own rule (coef=-0.9) and is
# NOT touched here.

def _autocov(x, maxlag):
    import numpy as np
    x = np.asarray(x, float)
    x = x[np.isfinite(x)]
    x = x - x.mean()
    n = len(x)
    if n <= maxlag + 1:
        maxlag = max(0, n - 2)
    return np.array([float(np.dot(x[: n - k], x[k:])) / n for k in range(maxlag + 1)])


def _shrink_stationary(coef):
    """Shrink coef geometrically until 1 - Σ coef_k z^k has all roots strictly
    outside the unit circle (stationary AR / invertible MA in fue's convention)."""
    import numpy as np
    coef = np.asarray(coef, float)
    if coef.size == 0 or not np.all(np.isfinite(coef)):
        return np.zeros(coef.shape)
    for c in (1.0, 0.9, 0.8, 0.6, 0.4, 0.2):
        test = coef * (c ** np.arange(1, coef.size + 1))
        # characteristic polynomial 1 - Σ test_k z^k, highest degree first for
        # np.roots; stationary/invertible ⟺ all roots strictly outside unit circle.
        roots = np.roots(np.concatenate([-test[::-1], [1.0]]))
        if roots.size == 0 or np.min(np.abs(roots)) > 1.001:
            return test
    return np.zeros(coef.shape)


def _yw_ar(x, p, s=1):
    """Yule-Walker AR(p) at lag spacing s (s=1 regular, s=freq seasonal).
    Returns φ in (1 - φ₁B^s - … - φ_pB^{ps}); stationary."""
    import numpy as np
    if p <= 0:
        return []
    ac = _autocov(x, p * s)
    g = ac[0::s][: p + 1]
    if g.size < p + 1 or g[0] <= 0:
        return [0.0] * p
    R = np.array([[g[abs(i - j)] for j in range(p)] for i in range(p)])
    try:
        phi = np.linalg.solve(R, g[1: p + 1])
    except np.linalg.LinAlgError:
        return [0.0] * p
    return [float(v) for v in _shrink_stationary(phi)]


def _hr_ma(x, q, s=1):
    """Hannan-Rissanen MA(q) at lag spacing s. Returns θ in fue's Box-Jenkins
    convention (1 - θ₁B^s - …), i.e. θ = -b; invertible."""
    import numpy as np
    if q <= 0:
        return []
    x = np.asarray(x, float)
    x = x[np.isfinite(x)]
    x = x - x.mean()
    n = len(x)
    k = int(min(max(10, 3 * q * s), max(1, n // 4)))
    phi = np.asarray(_yw_ar(x, k), float)
    if phi.size < k:
        phi = np.concatenate([phi, np.zeros(k - phi.size)])
    e = np.zeros(n)
    for t in range(k, n):
        e[t] = x[t] - float(np.dot(phi, x[t - 1:: -1][:k]))
    lags = [j * s for j in range(1, q + 1)]
    maxlag = k + max(lags)
    if n - maxlag < q + 2:
        return [-0.3] * q
    Y = x[maxlag:]
    X = np.column_stack([e[maxlag - L: n - L] for L in lags])
    try:
        b, *_ = np.linalg.lstsq(X, Y, rcond=None)
    except Exception:
        return [-0.3] * q
    return [float(v) for v in _shrink_stationary(-np.asarray(b, float))]


def _arma_starts(resid, p, q, P, Q, s):
    """(ar, ma, ar_s, ma_s) initial-value lists from a residual/differenced series,
    Yule-Walker for AR/AR_s and Hannan-Rissanen for MA/MA_s. Falls back to the old
    constants (AR 0.0, MA -0.3) if resid is unusable."""
    import numpy as np
    # BUG-0112: fallar DICIENDO qué pasa. Antes, un `p` que llegara como cadena
    # —lo que hacía la superficie MCP, que lo publicaba como string— moría en
    # la comparación `p > 0` con un TypeError que no menciona ni el parámetro
    # ni la herramienta, y que costó una sesión rastrear.
    for _nombre, _v in (("p", p), ("q", q), ("P", P), ("Q", Q)):
        if not isinstance(_v, (int, np.integer)) or isinstance(_v, bool):
            raise TypeError(
                f"orden {_nombre} debe ser un entero, recibido "
                f"{type(_v).__name__}: {_v!r}")
    ok = (resid is not None and np.size(resid) > 8
          and np.all(np.isfinite(np.asarray(resid, float))))
    if not ok:
        return ([0.0] * p, [-0.3] * q, [0.0] * P, [-0.3] * Q)
    ar   = (_yw_ar(resid, p)      if p > 0 else []) or [0.0] * p
    ma   = (_hr_ma(resid, q)      if q > 0 else []) or [-0.3] * q
    ar_s = (_yw_ar(resid, P, s=s) if P > 0 else []) or [0.0] * P
    ma_s = (_hr_ma(resid, Q, s=s) if Q > 0 else []) or [-0.3] * Q
    return (ar, ma, ar_s, ma_s)


# Rescaling factor written into every .inp (see _write_inp / the minimal writer).
# fue estimates on  refactor * BoxCox_lam(data)  (fue_api.c: DataMat = refactor *
# transform(data)), so mu lives in this rescaled space and its seed must too.
_RESCALE_FACTOR = 100.0


def _formato_del_factor(refactor) -> str:
    """Dos decimales si es exacto (100 sigue «100.00»), la forma exacta más
    corta si no: con dos decimales 0.001 salía «0.00» y se releía como 1."""
    from fue.scale import format_refactor
    return format_refactor(float(refactor))


def factor_de_reescala(ts, lam, d, D, base=None) -> float:
    """El factor de reescala que se escribe para esta serie y esta
    transformación (BUG-0257). La regla es de `fue.scale`, una para la suite:

    - el del fichero base (`base`), si deja la serie estacionaria en la banda
      en que trabaja el optimizador (dispersión entre 0.1 y 1000);
    - si no, 100, la convención: con logaritmos cae siempre dentro;
    - si tampoco, otra potencia de 10 que el formato aguante.

    Cuando ninguna vale —o lo que falla es la razón nivel/dispersión, que
    ningún factor arregla— se queda en el de costumbre: el aviso lo da la
    ecuación (`describe.aviso_de_escala`), que es donde el analista lo lee.
    """
    from fue.scale import recommended_refactor
    import numpy as np
    try:
        y = np.asarray(getattr(ts, "data", getattr(ts, "values", None)), float)
        f = recommended_refactor(y, lam, d, D, int(getattr(ts, "freq", 1) or 1),
                                 current=base)
    except Exception:
        f = None
    return float(f) if f else float(base or _RESCALE_FACTOR)


def _mu_seed(ts, lam, d, D, estimate_mu, refactor=_RESCALE_FACTOR):
    """Pre-estimate of mu for the .inp: the sample mean of the *transformed,
    differenced* series, in the ``refactor``-rescaled space the model estimates in.

    fue estimates mu on ``refactor * BoxCox_lam(data)`` after ``d`` regular and
    ``D`` seasonal differences.  The seed is that same rescaled sample mean, so it is
    automatically in the model's scale — `refactor` must be the SAME value set on the
    fue.Model (single source of truth; see docs/RESCALING_ARCHITECTURE.md). For d=0
    this is the level mean; for d>=1 a drift. Seeding mu at 0 while the (rescaled) data
    sit far from 0 strands the exact-ML optimiser in a degenerate optimum where a
    near-unit AR root absorbs the level (BUG-0001). Returns 0.0 when mu is not
    estimated or the series is unusable.
    """
    if not estimate_mu:
        return 0.0
    import numpy as np
    try:
        from fue.scale import boxcox as _boxcox_de_fue
        yv = np.asarray(getattr(ts, "data", getattr(ts, "values", None)), float)
        # BUG-0259: la Box-Cox de fue, no una propia. `sign(y)|y|^λ` coincide
        # con ella solo para λ en {0, 1}; con otro λ la semilla caía en otro
        # espacio y fue acababa en el óptimo degenerado de BUG-0001.
        w = np.asarray(_boxcox_de_fue(yv, lam), float)
        freq = int(getattr(ts, "freq", 1) or 1)
        for _ in range(int(d or 0)):
            w = np.diff(w)
        for _ in range(int(D or 0)):
            w = w[freq:] - w[:-freq]
        if w.size == 0 or not np.all(np.isfinite(w)):
            return 0.0
        return float(refactor) * float(np.mean(w))
    except Exception:
        return 0.0


def _build_arma_on_model(m_base, p, q: int,
                         P: int = 0, Q: int = 0,
                         estimate_mu=None, easter: bool = False,
                         trend: bool = False,
                         d: int | None = None,
                         ar_seeds: list | None = None,
                         n_harmonics: int | None = None,
                         seasonal: bool | None = None,
                         ar_f_freqs: list | None = None):
    """
    Return a new unfitted fue.Model that keeps all interventions and harmonics
    from m_base but replaces the ARMA specification with (p, q, P, Q).

    Used by confirm_and_estimate(base_pre_path=...) to add ARMA to a model
    that already has its outlier interventions estimated.

    **The mean is INHERITED, like everything else (BUG-0014).** It used not to
    be: the interventions were copied from the base and `mu` was re-derived in
    the same constructor, so a base fitted with a free mean of 0.154472 produced
    an ARMA step with `mu = 0` — the estimate was not re-seeded, it was thrown
    away — and with `estimate_mu=True` it came back as 0.160085, the sample mean
    of the differenced series rather than the optimum the previous rung had
    found. Re-deriving a parameter that was already estimated is precisely what
    the `.pre` convention exists to avoid.

    `estimate_mu` is therefore three-state:

    * `None` (default) — **inherit** the base's `estimate_mu` and its estimated
      `mu0`. This is the `.pre` contract and should be what callers want.
    * `True` / `False` — an explicit override. When forcing a mean on to a base
      that has none, the seed comes from `_mu_seed` as before.

    **Los operadores de FRECUENCIA FIJA se heredan (BUG-0034).** `fue` guarda en
    bloques propios del `.inp` —"AR(2)/MA(2) operators with fixed frequency"— los
    factores anclados a una frecuencia estacional, que en el modelo llegan como
    `m.ar_f` y `m.ma_f` (listas de `FixedFreqFactor`), NO dentro de `ar_s`/`ma_s`.
    Ahí es donde vive el **testigo MA_f** que `meg_reformulate` añade junto a
    `ifadf[f]=1`, y los dos son un solo objeto: la raíz unitaria estacional más su
    testigo libre es el modelo S de estacionalidad estocástica que contrasta el
    MEG; la misma raíz sin testigo es la forma AR-only, que SOBREDIFERENCIA la
    estacional — σ inflada, Q-test disparado — y que `meg_reformulate` documenta
    como subproducto de diagnóstico y explícitamente NO S.

    Esta función heredaba `interventions`, `ifadf` y `mu`, y no mencionaba
    `ar_f` ni `ma_f` en ninguna parte, así que los perdía en TODO encadenamiento.
    El daño se ve al añadir un ARMA regular a un modelo reformulado por el MEG:
    la raíz unitaria sobrevive, su testigo no. Medido sobre RATIO de la réplica
    de Bolivia: σ̂ₐ 4,1153% → 5,5173%, ℓ −232,20 → −254,60, AIC 474,40 → 519,21,
    y el Q-test pasó de fallar en un retardo a fallar en 2, 4, 8 y 12. Nada en la
    salida lo dijo.

    No llevan interruptor porque no son un orden que el llamador especifique:
    `(p, q, P, Q)` nombran los operadores regulares y de retardo estacional, y
    los de frecuencia fija son estructura, como las intervenciones. Lo que sí
    se puede es AÑADIR AR(2) de frecuencia fija con `ar_f_freqs`, como en el
    modo nuevo (BUG-0252): los heredados se quedan como están.

    **`easter` SÍ lleva interruptor — BUG-0170.** Es el único determinista que
    el analista puede querer AÑADIR a un modelo ya construido, y no había forma:
    `confirm_and_estimate` aceptaba `easter=True` junto a `base_pre_path`, esta
    función no lo recibía, y el modelo salía sin él **en silencio** —ℓ y AIC
    idénticos al anterior, que es la firma de que no se añadió nada—. El
    docstring lo declaraba («ignored when base_pre_path is given»), y una
    limitación escrita en la prosa que la herramienta no menciona al ejecutarse
    es exactamente lo que esta sesión lleva arreglando en otros cinco sitios.

    Y el daño real era de segundo orden: si se ignora al encadenar, la única vía
    para añadirlo es volver al `.inp` fresco —perdiendo todas las intervenciones
    y todas las decisiones tomadas desde entonces—, que es justo lo que el
    convenio de ficheros existe para conservar.

    Se AÑADE, no se sustituye: si el base ya lo trae, se hereda como todo lo
    demás y no se duplica.

    **`d` cambia el orden de integración — BUG-0199.** `None` (por defecto) lo
    hereda del base. Un valor distinto es el candidato d±1 que pide el
    protocolo («antes de mover d, estima el candidato d+1»), conservando los
    deterministas: antes se ignoraba en silencio y la cabecera anunciaba la d
    pedida. Con otra d la media NO se hereda —la media de ∇^d deja de ser la
    misma cantidad—: sin `estimate_mu` explícito no se estima, y con
    `estimate_mu=True` se siembra de nuevo sobre la d nueva. λ y D no se
    cambian aquí (λ cambia la escala de todos los ω; D choca con los armónicos
    o el `ifadf` del base): eso lo rechaza el llamador.

    **`p` es un entero o una lista de órdenes por FACTOR — BUG-0244**, como en
    `_make_model`: `p=[1, 2]` construye (1−φB)(1−φ₁B−φ₂B²). `ar_seeds` son las
    semillas por factor (las de `ar_factorization`); sin ellas, semillas
    neutras, porque las de Yule-Walker son las del operador completo.

    **`n_harmonics` / `seasonal` rehacen el bloque de armónicos — BUG-0245.**
    `None` en los dos (por defecto) lo hereda del base. Si llega alguno, el
    bloque estacional determinista pasa a ser el pedido, con el convenio de
    `_make_model`: `seasonal` decide si hay bloque (por defecto `n_harmonics >
    0`) y `n_harmonics` cuenta PARES cos/sin k = 1…n. El `alter` va con un
    bloque nuevo; si el base ya tiene bloque, se hereda como esté. `seasonal=
    True` sin `n_harmonics` sólo exige que haya bloque: si el base ya lo trae
    se hereda tal cual (con los pares que una simplificación le haya quitado),
    y si no, se añade completo. Los términos que ya estaban
    conservan su ω estimada; los nuevos parten de 0. Antes se descartaban en
    silencio y el modelo «con armónicos» era el base. Con D = 1 no hay bloque
    que añadir: eso lo rechaza el llamador.
    """
    import fue
    import numpy as np

    # Data-driven starting values for the NEW ARMA parameters, from the residuals
    # of the (fitted) base model — Yule-Walker (AR/AR_s), Hannan-Rissanen (MA/MA_s).
    resid = None
    try:
        if getattr(m_base, "_result", None) is None:
            m_base.fit()
        r = m_base.residuals
        resid = np.asarray(getattr(r, "data", getattr(r, "values", r)), float)
    except Exception:
        resid = None
    s_freq = int(getattr(m_base.series, "freq", 12))
    # BUG-0244: `p` llegaba tal cual a `_arma_starts`, que sólo acepta enteros,
    # y una lista de factores moría en un TypeError. Se reparte como en el modo
    # nuevo: semillas del operador TOTAL si hay un solo factor; si hay varios,
    # las del llamador o neutras.
    _ords = ordenes_ar(int(p) if isinstance(p, np.integer) else p)
    ar_i, ma_i, ars_i, mas_i = _arma_starts(resid, sum(_ords), q, P, Q, s_freq)

    if len(_ords) == 1:
        ar   = [ar_i]
        ar_f = [[True] * _ords[0]]
    elif _ords:
        if ar_seeds and len(ar_seeds) == len(_ords):
            ar = [[float(c) for c in fac] for fac in ar_seeds]
        else:
            ar = [[0.0] * o for o in _ords]
        ar_f = [[True] * o for o in _ords]
    elif q == 0 and P == 0 and Q == 0:
        # Sin ARMA: fue necesita un AR de relleno, FIJO a cero. Nunca el del
        # base (BUG-0250): `m_base.ar or ...` heredaba el AR libre, y encadenar
        # p = q = 0 —«vuelve al modelo sin él»— devolvía el mismo modelo.
        ar   = [[0.0]]
        ar_f = [[False]]
    else:
        ar   = []
        ar_f = []

    ma   = [ma_i] if q > 0 else []
    ma_f = [[True]  * q] if q > 0 else []

    ar_s_val  = [ars_i] if P > 0 else []
    ar_sf_val = [[True] * P] if P > 0 else []
    ma_s_val  = [mas_i] if Q > 0 else []
    ma_sf_val = [[True] * Q] if Q > 0 else []

    # BUG-0034: los operadores de FRECUENCIA FIJA son estructura, no órdenes.
    # Ahí vive el testigo MA_f del MEG, que va con el `ifadf` y sin el cual la
    # raíz unitaria estacional es la forma sobrediferenciada. Se copian tal cual,
    # como las intervenciones.
    ar_f_val = list(m_base.ar_f or [])
    ma_f_val = list(m_base.ma_f or [])
    # BUG-0252: `ar_f_freqs` AÑADE los AR(2) de frecuencia fija que pide y que
    # la base no tiene, como en el modo nuevo. Los heredados no se tocan: son
    # estructura (arriba). Antes se descartaba en silencio.
    _hay = {int(f.freq) for f in ar_f_val}
    ar_f_val += [fue.FixedFreqFactor(freq=int(k), coef=-0.5, free=True)
                 for k in dict.fromkeys(ar_f_freqs or []) if int(k) not in _hay]

    # THE MEAN, carried like the interventions above. `mu0` is where fue keeps
    # the mean -- the seed before a fit, the estimate after one -- so inheriting
    # it is inheriting the optimum. A fresh seed is computed only when the base
    # has no mean at all and the caller asked for one.
    d_new = int(m_base.d) if d is None else int(d)
    otra_d = d_new != int(m_base.d)
    base_est = bool(getattr(m_base, "estimate_mu", False)) and not otra_d
    est_mu = base_est if estimate_mu is None else bool(estimate_mu)
    if est_mu and base_est:
        mu_val = float(getattr(m_base, "mu0", 0.0) or 0.0)
    elif est_mu:
        mu_val = _mu_seed(m_base.series, m_base.boxlam, d_new, m_base.D,
                          True, m_base.refactor)
    else:
        mu_val = 0.0

    # EL REGRESOR DE SEMANA SANTA — BUG-0170. Se añade sobre los deterministas
    # heredados; si el base ya lo lleva, no se duplica.
    itvs = list(m_base.interventions or [])
    if easter and not any(getattr(i, "type", "") == "easter" for i in itvs):
        itvs.append(fue.Intervention("easter", at=0, omega=[0.0],
                                     omega_free=[True]))
    # LA TENDENCIA LINEAL — BUG-0266. Igual que `easter`: se añade sobre los
    # deterministas heredados y no se duplica.
    if trend and not any(getattr(i, "type", "") == "trend" for i in itvs):
        itvs.append(fue.Intervention("trend", at=0, omega=[0.0],
                                     omega_free=[True]))

    # LOS ARMÓNICOS — BUG-0245. Se heredaban siempre, y `n_harmonics` /
    # `seasonal` se aceptaban y se descartaban sin decirlo. Si llegan, el
    # bloque pasa a ser el pedido (ver docstring).
    if n_harmonics is not None or seasonal is not None:
        itvs = _rehaz_armonicos(itvs, s_freq, n_harmonics, seasonal)

    return fue.Model(
        m_base.series,
        d=d_new, D=m_base.D, boxlam=m_base.boxlam,
        ar=ar,       ar_free=ar_f       if ar   else None,
        ma=ma,       ma_free=ma_f       if ma   else None,
        ar_s=ar_s_val,  ar_s_free=ar_sf_val if ar_s_val  else None,
        ma_s=ma_s_val,  ma_s_free=ma_sf_val if ma_s_val  else None,
        ar_f=ar_f_val or None,
        ma_f=ma_f_val or None,
        interventions=itvs,
        ifadf=list(m_base.ifadf or []),
        mu=mu_val,
        estimate_mu=est_mu,
        refactor=m_base.refactor,
    )


def terminos_armonicos(itvs) -> list[str]:
    """Los términos del bloque estacional determinista, como «cos 1», «alter»."""
    out = []
    for i in itvs or []:
        t = getattr(i, "type", "")
        if t in ("cos", "sin"):
            out.append(f"{t} {int(round(float(getattr(i, 'harmonic', 0))))}")
        elif t == "alter":
            out.append("alter")
    return out


def _rehaz_armonicos(itvs, freq: int, n_harmonics, seasonal) -> list:
    """`itvs` con el bloque de armónicos que piden `n_harmonics`/`seasonal`.

    El resto de deterministas se deja tal cual y en su orden; de los armónicos
    del base se quedan los pedidos, con su ω, y los que faltan se añaden al
    final con semilla 0 (BUG-0245).
    """
    import fue
    hay = terminos_armonicos(itvs)
    con_bloque = (int(n_harmonics) > 0) if seasonal is None else bool(seasonal)
    if not con_bloque:
        pedidos = []
    elif n_harmonics is None and hay:
        return list(itvs)            # seasonal=True y el base ya lo trae
    else:
        n = (maximo_de_armonicos(freq) if n_harmonics is None
             else tope_de_armonicos(n_harmonics, freq, avisa=True))
        pedidos = [f"{t} {k}" for k in range(1, n + 1) for t in ("cos", "sin")]
        # El `alter` va con el bloque NUEVO; si el base ya tiene bloque, se
        # hereda como esté: `n_harmonics` cuenta pares, y un Nyquist que una
        # simplificación quitó no vuelve por cambiar los pares.
        if ("alter" in hay) if hay else freq >= 2:
            pedidos.append("alter")
    nuevos = [i for i in itvs
              if (terminos_armonicos([i]) or [None])[0] in (None, *pedidos)]
    for term in pedidos:
        if term not in hay:
            t, _, k = term.partition(" ")
            nuevos.append(fue.Intervention(t, at=0, omega=[0.0],
                                           omega_free=[True],
                                           **({"harmonic": float(k)} if k else {})))
    return nuevos


#: EL CONVENIO DE CUENTA DE LOS ARMÓNICOS, en un solo sitio.
#:
#: `n_harmonics` cuenta **PARES cos/sin**, y el armónico de Nyquist —el
#: `alter`, que es un solo término y no un par— va aparte. De ahí el tope
#: `freq//2 - 1`: mensual 5, trimestral 1, semestral 0 (su única frecuencia
#: estacional ES la de Nyquist).
#:
#: No es el único recuento que circula, y ésa era la trampa (revisión externa,
#: hallazgo #7). En `seasonal_detection` la estacionalidad determinista completa
#: son `freq-1` TÉRMINOS —11 en mensual— y el contraste F usa ese número como
#: grados de libertad; en `mcp_server` se cuentan los términos cos/sin/alter de
#: la lista de intervenciones, que también da 11. Mismo modelo, dos cifras: 5 y
#: 11. Un bloque que dice «11 armónicos» leído como `n_harmonics=11` producía
#: un modelo de 5 pares SIN decirlo, porque el tope se aplicaba con un `min`
#: mudo. Medido sobre el corpus, no había ocurrido nunca (0 de 612 entradas por
#: encima del tope), así que era una trampa armada, no una herida.
def maximo_de_armonicos(freq: int) -> int:
    """Cuántos PARES cos/sin caben en esta frecuencia (el Nyquist va aparte)."""
    return max(int(freq) // 2 - 1, 0)


def tope_de_armonicos(n_harmonics: int, freq: int, avisa: bool = False) -> int:
    """`n_harmonics` recortado al máximo que cabe, DICIÉNDOLO."""
    import warnings
    tope = maximo_de_armonicos(freq)
    n = min(int(n_harmonics), tope)
    if avisa and int(n_harmonics) > tope:
        warnings.warn(
            f"art: se han pedido {int(n_harmonics)} armónicos y en frecuencia "
            f"{freq} sólo caben {tope} pares cos/sin (el de Nyquist va aparte, "
            f"como `alter`). Se estiman {n}. Si la cifra {int(n_harmonics)} "
            f"viene de un bloque que cuenta TÉRMINOS (freq-1), el equivalente "
            f"en pares es {tope}.",
            RuntimeWarning, stacklevel=3,
        )
    return n


def es_relleno(factor, libres=None) -> bool:
    """Un factor ARMA que no aporta nada: todo fijo y todo cero.

    Es el AR(1) del rodeo del segfault —`1 1 / 0.0 0`— y también el que llevan
    los 178 `.inp` del ecosistema que esquivaban el fallo sin saberlo. No es un
    término del modelo: no entra en la verosimilitud, no cuenta en `npar` y no
    tiene interpretación.

    Hace falta nombrarlo porque, en cuanto `art` empezó a escribirlo, todo lo
    que preguntaba «¿este fichero lleva un modelo?» mirando si hay factores
    empezó a decir que sí sobre una serie pelada.
    """
    vals = list(factor or [])
    if not vals:
        return True
    fl = list(libres) if libres is not None else [True] * len(vals)
    return all((not f) and abs(float(v)) < 1e-12
               for v, f in zip(vals, fl + [True] * len(vals)))


def tiene_estructura_arma(model) -> bool:
    """Si el modelo lleva ALGÚN factor ARMA que sea de verdad."""
    pares = (("ar", "ar_free"), ("ma", "ma_free"),
             ("ar_s", "ar_s_free"), ("ma_s", "ma_s_free"))
    for attr, attr_free in pares:
        factores = getattr(model, attr, None) or []
        libres = getattr(model, attr_free, None) or []
        for i, fac in enumerate(factores):
            if not es_relleno(fac, libres[i] if i < len(libres) else None):
                return True
    return bool(getattr(model, "ar_f", None) or getattr(model, "ma_f", None))


def ordenes_ar(p) -> list:
    """`p` como lista de órdenes por FACTOR — la forma general.

    `fue` estima el AR regular como un PRODUCTO de factores, y ésa es la forma
    en que esta escuela lee un operador: (1−φB)(1−φ'B)(1−φ₁B−φ₂B²)… Cada factor
    tiene su amortiguamiento y su periodo, y sólo así se pueden contrastar por
    separado.

    `art` exponía únicamente `p: int`, que construye UN operador de orden p sin
    factorizar. La consecuencia no era la falta de comodidad sino que **el paso
    siguiente del procedimiento no existía**: para saber si un factor admite la
    frecuencia estacional hace falta su `d ± SE` y su `periodo ± SE`, y un
    operador sin factorizar no los da. Lo único alcanzable era imponer la
    restricción sin contrastarla (BUG-0103).

        6           un operador de orden 6      ar=[[·,·,·,·,·,·]]
        [1,1,2,2]   cuatro factores             ar=[[·],[·],[·,·],[·,·]]
        0 / [] / None  sin AR regular

    El entero se conserva porque es el caso particular de un solo factor, no
    porque haya dos formas de decir lo mismo: **por dentro sólo hay una**.
    """
    if p is None:
        return []
    # BUG-0112. Una CADENA es iterable, así que caía al `for` de abajo y se
    # descomponía en dígitos: `"12"` daba [1, 2] —dos factores de órdenes 1 y
    # 2— en vez de [12], que es un AR(12). Otro modelo, sin error y sin aviso.
    # No es hipotético: la superficie MCP publicaba `p` como string, así que
    # eso es exactamente lo que llegaba por el camino de modelo fresco.
    if isinstance(p, str):
        import json as _json
        p = p.strip()
        if not p:
            return []
        p = _json.loads(p) if p.startswith("[") else int(p)
    if isinstance(p, bool):                     # True no es un orden
        raise TypeError(f"orden AR no valido: {p!r}")
    if isinstance(p, int):
        return [int(p)] if p > 0 else []
    ords = [int(x) for x in p if int(x) > 0]
    return ords


def _make_model(ts, lam: float, d: int, D: int,
                p, q: int, n_harmonics: int,
                extra_itvs: list | None = None,
                P: int = 0, Q: int = 0,
                estimate_mu: bool = False,
                seasonal: bool | None = None,
                easter: bool = False,
                ar_seeds: list | None = None,
                ar_f_freqs: list | None = None,
                trend: bool = False):
    """
    Build a fue.Model from SARIMA(p,d,q)(P,D,Q)_s spec.

    When D=0 AND seasonal: deterministic seasonal package (cos/sin pairs + the
    Nyquist `alter`) + optional extra interventions.
    When D=0 and NOT seasonal: NO seasonal deterministics (a plain non-seasonal
    ARIMA), only the optional extra interventions.
    When D=1: seasonal AR/MA operators; no harmonics added.

    `seasonal` is the UNAMBIGUOUS switch for the deterministic seasonal block --
    the `alter` (Nyquist) is part of that block, so it appears iff `seasonal`.
    This must NOT be inferred from `n_harmonics` alone: for a semi-annual series
    (freq=2) the ONLY seasonal harmonic IS the Nyquist and `n_harmonics`
    (cos/sin pairs) is 0, so `n_harmonics>0` would wrongly drop it; conversely a
    non-seasonal monthly series also has `n_harmonics=0` but must get nothing
    (BUG-0005). When `seasonal is None` it defaults to `n_harmonics>0`, correct
    for the common freq>=4 case; callers that know the seasonality decision
    (decision != "A") should pass `seasonal` explicitly to cover freq=2.
    extra_itvs : list of (at_0based, form_str) or (at_0based, form_str, n_omega)
                 tuples for pulse/step/ramp. `n_omega`     extra_itvs : list of (at_0based, form_str) tuples for pulse/step/rampgt; 1 es la forma general
                 de un EPISODIO: L+1 escalones en el nivel para un suceso de L
                 períodos (docs/DISENO-nodo-intervencion.md §2.2).

    Known fue C backend bug: combining ar_s (P≥1) AND ma_s (Q≥1) simultaneously
    crashes the C estimator (Aborted/segfault — see fue/TODO.md, AR_s+MA_s entry).
    Only P=0,Q≥1 or P≥1,Q=0 are safe.  Use estimate_py() as workaround if needed.
    """
    import fue
    import numpy as np
    freq = ts.freq

    # Data-driven ARMA starting values (Yule-Walker AR / Hannan-Rissanen MA) from
    # the differenced Box-Cox series.
    #
    # BUG-0006: for a D=0 model with DETERMINISTIC harmonics the differenced series
    # STILL CONTAINS the seasonal pattern, whose seasonal autocorrelation is POSITIVE
    # (it repeats every s: e.g. r(12)=+0.32 for US CPI). Seeding the seasonal AR on it
    # via Yule-Walker then returns a POSITIVE seed (~+0.25) — the WRONG SIGN when the
    # NOISE's seasonal AR is negative (the model estimates the AR of the residual left
    # AFTER the harmonics). A wrong-sign seed starts a multimodal AR(2)×AR(2) fit in
    # the wrong basin; on some builds (Windows) the optimizer never escapes and
    # converges to a spurious optimum. Fix: regress the SAME deterministic harmonics
    # (+ mean) out of the differenced series FIRST, and seed on the residual noise —
    # so the seasonal-AR seed carries the sign of the noise, not of the deterministic
    # seasonality. For D=1 (no harmonics) the ∇^d∇_s series is already clean.
    _seasonal = (n_harmonics > 0) if seasonal is None else seasonal
    _n_harm   = tope_de_armonicos(n_harmonics, freq, avisa=True)
    resid_ref = None
    try:
        from fue.scale import boxcox as _boxcox_de_fue
        yv = np.asarray(getattr(ts, "data", getattr(ts, "values", None)), float)
        w = np.asarray(_boxcox_de_fue(yv, lam), float)     # BUG-0259
        for _ in range(int(d)):
            w = np.diff(w)
        for _ in range(int(D)):
            w = w[freq:] - w[:-freq]
        if D == 0 and _seasonal and freq >= 2 and w.size > 2 * freq:
            # Remove exactly the deterministic terms the model will carry: a
            # constant (mean/drift), the cos/sin pairs k=1..n_harm and the Nyquist
            # alternator. Seed the ARMA on the leftover noise.
            t    = np.arange(w.size)
            cols = [np.ones_like(t, float)]
            for k in range(1, _n_harm + 1):
                cols.append(np.cos(2.0 * np.pi * k * t / freq))
                cols.append(np.sin(2.0 * np.pi * k * t / freq))
            cols.append((-1.0) ** t)
            Xh   = np.column_stack(cols)
            beta = np.linalg.lstsq(Xh, w, rcond=None)[0]
            wr   = w - Xh @ beta
            if np.all(np.isfinite(wr)):
                w = wr
        resid_ref = w
    except Exception:
        resid_ref = None
    _ords = ordenes_ar(p)
    _p_total = sum(_ords)
    ar_i, ma_i, ars_i, mas_i = _arma_starts(resid_ref, _p_total, q, P, Q, freq)

    # Workaround for fue C crash when nar=0 AND nma=0: add AR(1) phi=0 fixed.
    if _ords:
        if len(_ords) == 1:
            ar   = [ar_i]
            ar_f = [[True] * _ords[0]]
        else:
            # VARIOS FACTORES. Las semillas de Yule-Walker son las del operador
            # COMPLETO y no valen para los factores por separado: reparte
            # semillas neutras y deja que el llamante pase las suyas —
            # `ar_factorization` las calcula, que es de donde salen en la
            # práctica.
            if ar_seeds and len(ar_seeds) == len(_ords):
                ar = [[float(c) for c in fac] for fac in ar_seeds]
            else:
                ar = [[0.0] * o for o in _ords]
            ar_f = [[True] * o for o in _ords]
    elif q == 0 and not ar_f_freqs:
        ar   = [[0.0]]
        ar_f = [[False]]
    else:
        ar   = []
        ar_f = []
    ma   = [ma_i] if q > 0 else []
    ma_f = [[True]  * q] if q > 0 else []

    if D == 0:
        # Deterministic SEASONAL PACKAGE: cos/sin pairs (freq 1..freq//2-1) + the
        # Nyquist `alter`=(−1)ᵗ (freq//2). The alter is PART of this package, so it
        # is gated on the seasonality decision, NEVER on n_harmonics: a non-seasonal
        # series (decision "A") and a semi-annual seasonal series (freq=2, where the
        # only harmonic IS the Nyquist and n_harmonics=0) both have n_harmonics=0,
        # yet the first must get nothing and the second must get the alter. Gating
        # on n_harmonics conflated them and injected a spurious alter into
        # non-seasonal ARIMA models (BUG-0005). Default `seasonal` from n_harmonics
        # (correct for freq>=4); callers that know the decision pass it explicitly.
        if seasonal is None:
            seasonal = n_harmonics > 0
        itvs = []
        if seasonal:
            # El mismo tope que arriba, y ÉSTA es la copia que construye los
            # armónicos de verdad: la de arriba sólo prepara la semilla. Estaban
            # las dos escritas a mano con el mismo `min` mudo (BUG-0100). Aquí no
            # avisa porque ya avisó allí, en la misma llamada.
            n_harm = tope_de_armonicos(n_harmonics, freq)
            for k in range(1, n_harm + 1):
                itvs.append(fue.Intervention("cos", at=0, omega=[0.0], omega_free=[True], harmonic=float(k)))
                itvs.append(fue.Intervention("sin", at=0, omega=[0.0], omega_free=[True], harmonic=float(k)))
            if freq >= 2:          # the Nyquist alter exists only for a seasonal period
                itvs.append(fue.Intervention("alter", at=0, omega=[0.0], omega_free=[True]))
        # Stationary stochastic seasonality on top of the deterministic harmonics:
        # a free annual AR/MA operator (no seasonal differencing). YW/HR-initialised.
        ar_s_val  = [ars_i] if P > 0 else []
        ar_sf_val = [[True] * P] if P > 0 else []
        ma_s_val  = [mas_i] if Q > 0 else []
        ma_sf_val = [[True] * Q] if Q > 0 else []
    else:
        itvs = []
        ar_s_val  = [ars_i] if P > 0 else []
        ar_sf_val = [[True] * P] if P > 0 else []
        ma_s_val  = [mas_i] if Q > 0 else []
        ma_sf_val = [[True] * Q]  if Q > 0 else []

    if extra_itvs:
        for spec_itv in extra_itvs:
            # (at, form) o (at, form, n_omega). El par se sigue aceptando para
            # que los `extra_itvs` construidos a mano sigan funcionando.
            at_0, form = spec_itv[0], spec_itv[1]
            n_om = int(spec_itv[2]) if len(spec_itv) > 2 else 1
            itvs.append(fue.Intervention(form, at=int(at_0),
                                         omega=[0.0] * n_om,
                                         omega_free=[True] * n_om))

    # SEMANA SANTA. Es un determinista más —el motor lo genera él mismo: 1,0 en
    # el mes del Domingo de Resurrección, repartido 0,5 marzo + 0,5 abril cuando
    # el Viernes Santo cae en marzo— pero no es un SUCESO: no tiene fecha, es
    # una variable de calendario sobre toda la muestra. Por eso entra aquí, con
    # los armónicos y la media, y no por el nodo de intervenciones, que pide
    # fecha y forma.
    #
    # Sólo tiene sentido en series mensuales: es donde el motor lo construye.
    if easter:
        if int(freq) != 12:
            raise ValueError(
                f"el efecto Semana Santa sólo existe en series MENSUALES "
                f"(freq=12); ésta tiene freq={freq}."
            )
        itvs.append(fue.Intervention("easter", at=0, omega=[0.0],
                                     omega_free=[True]))

    # LA TENDENCIA LINEAL — BUG-0266. El motor la construye él mismo (1, 2, …,
    # n) y, como Semana Santa, no es un suceso: no tiene fecha ni forma. Es el
    # término de la alternativa «estacionario alrededor de una tendencia», así
    # que va con d=0 y D=0 (lo comprueba quien llama: con una diferencia es la
    # media de ∇y).
    if trend:
        itvs.append(fue.Intervention("trend", at=0, omega=[0.0],
                                     omega_free=[True]))

    # LOS AR(2) DE FRECUENCIA FIJA. Un factor (1 − φ₁B − φ₂B²) con la frecuencia
    # CLAVADA en 2πk/s: sólo φ₂ se estima y φ₁ = 2·cos(2πk/s)·√(−φ₂) se deriva.
    #
    # Es la versión CONTRASTABLE de «este factor es estacional»: está anidada en
    # el factor libre, así que la razón de verosimilitudes con 1 g.l. la decide.
    # Sin esto, la única forma de afirmar que un factor es estacional era
    # imponerlo (BUG-0103).
    ar_ff = [fue.FixedFreqFactor(freq=int(k), coef=-0.5, free=True)
             for k in (ar_f_freqs or [])]

    _factor = factor_de_reescala(ts, lam, d, D)

    return fue.Model(
        ts,
        d=d, D=D, boxlam=lam,
        ar=ar, ar_free=ar_f,
        ma=ma, ma_free=ma_f,
        ar_s=ar_s_val, ar_s_free=ar_sf_val if ar_sf_val else None,
        ma_s=ma_s_val, ma_s_free=ma_sf_val if ma_sf_val else None,
        ar_f=ar_ff or None,
        interventions=itvs,
        ifadf=[0] * (freq // 2 + 1),
        mu=_mu_seed(ts, lam, d, D, estimate_mu, _factor), estimate_mu=estimate_mu,
        refactor=_factor,
    )


# ---------------------------------------------------------------------------
# Orchestration layer
# ---------------------------------------------------------------------------

@dataclass
class ModelSpec:
    """A confirmed model specification, ready to build + fit."""
    lam: float
    d: int
    D: int
    p: int
    q: int
    n_harmonics: int
    P: int = 0
    Q: int = 0
    interventions: list = field(default_factory=list)  # list of (at_0based, form)
    estimate_mu: bool = False
    seasonal: bool | None = None   # deterministic seasonal package on/off (BUG-0005);
                                   # None => derive from n_harmonics>0 (freq>=4 ok)


@dataclass
class FitResult:
    """Outcome of a single build→write→fit→diagnose step."""
    model: object        # fitted fue.Model
    diag: object         # art.diagnosis.DiagnosisResult
    spec: ModelSpec


@dataclass
class RoundResult:
    """One round of the autonomous outlier-addition loop."""
    round_num: int
    model: object        # fitted fue.Model for this round
    diag: object
    added: list          # interventions added for the NEXT round: (at_0, form)
    stop_reason: str     # "" | "clean" | "no_new"


@dataclass
class PipelineResult:
    """Full result of run_full(): decisions + every round + the final model."""
    lam: float
    d: int
    D: int
    p: int
    q: int
    n_harmonics: int
    decision: str
    boxcox_data: dict
    seasonality_data: dict
    orders_specs: list
    rounds: list
    final_model: object
    final_diag: object
    interventions: list  # final accumulated (at_0, form)
    estimate_mu: bool = False  # BUG-0013: what the policy decided about the mean
    domain: str = "generic"    # BUG-0015: what KIND of series the policy saw
    P: int = 0                 # BUG-0031: the seasonal pair the policy decided
    Q: int = 0
    # Las dos rutas estacionales y su adjudicación (ver decide_seasonal_route)
    objetivo: str = "univariante"
    route: str | None = None       # "B1" | "B2" | None si no hubo estacionalidad
    route_reason: str = ""
    branches: dict = field(default_factory=dict)


def build_and_fit(ts, spec: ModelSpec, output_path: str,
                  z_threshold: float) -> FitResult:
    """Build the .inp for *spec*, fit it, and diagnose the residuals.

    The single make→write→fit→diagnose step shared by the guided and
    autonomous paths.
    """
    from art.diagnosis import diagnose
    m = _make_model(ts, spec.lam, spec.d, spec.D, spec.p, spec.q,
                    spec.n_harmonics, extra_itvs=spec.interventions,
                    P=spec.P, Q=spec.Q, estimate_mu=spec.estimate_mu,
                    seasonal=spec.seasonal)
    _write_inp(ts, m, output_path)
    _, m_fit = _load_fitted(output_path)
    diag = diagnose(m_fit, z_threshold=z_threshold)
    return FitResult(model=m_fit, diag=diag, spec=spec)


def _outlier_loop(ts, pol, spec_base, output_path, z_threshold, max_rounds):
    """El ciclo estimar → diagnosticar → intervenir, para UNA especificación.

    Extraído de `run_full` porque ahora se recorre una vez por RUTA estacional:
    cuando hay estacionalidad, el carril autónomo estima B1 y B2 y las adjudica
    con el par MEG/DCD_f en vez de elegir una por convención (ver
    `policy.decide_seasonal_route`).

    `max_rounds` cuenta rondas de INTERVENCIÓN y la ronda 1 es la base, sin
    ninguna: por eso 0 y 1 hacen lo mismo --estimar y no añadir nada-- y nunca
    se devuelve un modelo `None` por no haber entrado en el bucle (BUG-0047).

    Devuelve (rounds, modelo_final, diagnosis_final, intervenciones).
    """
    extra_itvs: list = []
    rounds: list = []
    m_fit = None
    diag  = None
    # BUG-0047. `max_rounds` cuenta rondas de INTERVENCIÓN, pero la ronda 1 no
    # interviene: es la estimación BASE, con `extra_itvs` vacío. Con
    # `max_rounds=0` --que un llamante escribe queriendo decir "estima, pero no
    # me añadas nada"-- el rango salía vacío, no se estimaba NADA, y el `None`
    # resultante reventaba aguas abajo en `_write_inp` con un AttributeError
    # sobre `.interventions`. Siempre hay una estimación: sin ella no hay modelo
    # que devolver, y "cero rondas de intervención" es justamente la base sola.
    for round_num in range(1, max(int(max_rounds), 1) + 1):
        spec = replace(spec_base, interventions=list(extra_itvs))
        fr = build_and_fit(ts, spec, output_path, z_threshold)
        m_fit, diag = fr.model, fr.diag

        # El bucle de anómalos pregunta por la FORMA de los residuos, no por la
        # adecuación entera: una intervención arregla un residuo que se porta
        # mal, no una media que falta en el modelo. Consultar `clean` aquí hacía
        # que el autónomo añadiera dos intervenciones en IPC_ES persiguiendo una
        # deriva que ningún dummy puede absorber.
        if pol.should_stop(diag.residuals_ok, len(diag.extreme)):
            rounds.append(RoundResult(round_num, m_fit, diag, [], "clean"))
            break

        # BUG-0030: `diag.extreme` indexa la serie de RESIDUOS, que empieza
        # `d + D*s` observaciones después de la original. Sin ese desfase toda
        # intervención cae antes del anómalo que la disparó.
        new_itvs = pol.decide_interventions(
            diag.extreme, [t[0] for t in extra_itvs],
            offset=int(spec_base.d) + int(spec_base.D) * int(ts.freq),
            d=int(spec_base.d))
        if not new_itvs:
            rounds.append(RoundResult(round_num, m_fit, diag, [], "no_new"))
            break

        extra_itvs.extend(new_itvs)
        rounds.append(RoundResult(round_num, m_fit, diag, new_itvs, ""))
    return rounds, m_fit, diag, extra_itvs


def _meg_verdicts(model):
    """{frecuencia: 'stochastic'|'deterministic'} del MEG, o {} si no aplica."""
    try:
        from art.formal_tests import meg
        from art.full_report import _meg_suitable
        if not _meg_suitable(model):
            return {}
        # `MEGResult` ya trae el veredicto resuelto — y hay un tercer estado que
        # NO es un veredicto: `skipped`, la frecuencia que no se pudo contrastar.
        # Tratarla como determinista sería afirmar lo que no se midió.
        out = {}
        for r in meg(model):
            if getattr(r, "skipped", False):
                continue
            if getattr(r, "stochastic", False):
                out[int(r.freq)] = "stochastic"
            elif getattr(r, "deterministic", False):
                out[int(r.freq)] = "deterministic"
        return out
    except Exception:
        return {}


def _seasonal_ma_invertible(model):
    """¿Es genuina la ∇ₛ de B2, o su MA estacional la cancela?

    Es el otro lado del par que adjudica la ruta estacional: si el MA estacional
    se apila en la frontera de no invertibilidad, `(1 − ΘBˢ)` cancela a
    `(1 − Bˢ)` y la diferencia sobraba — la estacionalidad era determinista.

    Contraste calibrado con la ley que le corresponde (Davis, Chen y Dunsmuir,
    Tabla 3.2), no con la ley desnuda s=1: en la frontera un MA de retardo s pone
    s raíces sobre el círculo a la vez, y sus cuantiles son más exigentes — 2.18
    al 5% para s=4 frente a 1.94. Ver `formal_tests.dcd_s`.

    Devuelve True (invertible, la ∇ₛ es genuina), False (en la frontera, sobra) o
    None si el modelo no tiene MA estacional que mirar.
    """
    try:
        from art.formal_tests import dcd_s
        res = dcd_s(model)
        if not res:
            return None
        return all(r.lr >= r._crit["5%"] for r in res)
    except Exception:
        return None


def run_full(ts, output_path: str, max_rounds: int = 5,
             z_threshold: float | None = None,
             decision_policy=None,
             objetivo: str = "univariante") -> PipelineResult:
    """Box-Jenkins-Treadway pipeline driven by a decision policy.

    *decision_policy* is a policy.Policy instance:
      - DefaultPolicy() (the default) → fully autonomous: the heuristic decides.
      - ClaudePolicy(lam=…, d=…, …)  → guided: uses the analyst/Claude-confirmed
        choices, falling back to the heuristic for anything not provided.
    Both run the SAME engine; only who supplies each decision differs.

    Decides (λ, d, D, harmonics, p, q), then runs the outlier-addition loop
    until the diagnosis is clean, no new interventions are found, or max_rounds.

    Returns a PipelineResult; rendering (text log, figures) is the caller's
    responsibility — this function performs no I/O beyond writing output_path.
    """
    from art.describe import (describe_boxcox, describe_seasonality,
                              describe_unit_root)
    from art.model_detection import suggest_orders
    from art import policy as _policymod

    pol = decision_policy if decision_policy is not None else _policymod.DefaultPolicy()
    if z_threshold is None:
        z_threshold = _policymod.THRESHOLDS["outlier_autonomous"]

    # ── Decisions (evidence → policy) ─────────────────────────────────────
    # BUG-0015: qué CLASE de serie es. La regla índice vivía sólo en la capa
    # guiada, así que el autónomo partía una familia de ocho IPC entre logs y
    # niveles por el signo de un estadístico casi nulo.
    domain = pol.decide_domain(ts)
    bc   = describe_boxcox(ts)
    lam  = pol.decide_lambda(bc.data, domain)
    seas = describe_seasonality(ts)
    D, decision, n_harmonics = pol.decide_seasonal_structure(seas.data, ts.freq)
    urt  = describe_unit_root(ts, lam=lam)
    # BUG-0016: la estacionalidad ya está decidida cuando se pregunta por d, y
    # contamina los tests de raíz unitaria — el ADF no lleva términos
    # estacionales, así que el patrón infla el error típico y sesga hacia "vuelve
    # a diferenciar". Con estacionalidad detectada y sin tratar, d se topa en 1.
    d    = pol.decide_d(urt.data, seasonal=(decision != "A"))
    # BUG-0023, la otra mitad: el tope de un paso es RELATIVO, y `decide_d` ya
    # lo admite (`current_d`) — pero NADIE lo llamaba una segunda vez, así que
    # el carril autónomo no podía alcanzar d=2 NUNCA, ni sobre una serie I(2)
    # limpia. Es el defecto espejo del salto 0→2: donde aquél sobrediferenciaba,
    # éste subdiferencia. Cuando NO hay estacionalidad (decisión "A") no queda
    # contaminación en el ADF, la primera decisión ya está tomada y la segunda
    # es legítima: se pregunta por d+1 con el d actual como origen.
    if decision == "A":
        d = pol.decide_d(urt.data, seasonal=False, current_d=d)
    specs = suggest_orders(ts, d=d, D=D, lam=lam, top_n=5)
    p, q = pol.decide_orders(specs)
    # BUG-0031: `suggest_orders` busca sobre (p,q,P,Q) y los specs que devuelve
    # LLEVAN el par estacional, pero nadie lo leía: el ModelSpec se construía sin
    # tocar P ni Q y se quedaban en 0. El carril autónomo no podía montar un
    # AR/MA estacional NUNCA — ni cuando la identificación lo ponía en cabeza.
    # No era un modelo peor: era un modelo INALCANZABLE.
    P, Q = pol.decide_seasonal_orders(specs)
    # BUG-0013: the autonomous path could not set a mean at all -- `ModelSpec`
    # defaulted `estimate_mu=False` and nothing here ever reconsidered it, so
    # every autonomous model was fitted with mu fixed at zero regardless of the
    # data. The decision now goes through the policy like the other five.
    est_mu = pol.decide_mu(ts, lam, d, D)

    # ── Las DOS rutas estacionales, y su adjudicación ─────────────────────
    # Detectada la estacionalidad, elegir entre B1 (D=0 + armónicos) y B2 (D=1)
    # por convención sería el único nodo del método resuelto por decreto: los dos
    # caminos son contrastables y forman par (MEG sobre B1, DCD_f sobre el MA
    # estacional de B2). Así que se estiman los dos y decide el contraste, con
    # `objetivo` rompiendo el empate cuando no deciden. Ver
    # `policy.decide_seasonal_route`.
    ruta = None
    ruta_razon = ""
    ramas: dict = {}

    if decision == "A":
        spec_base = ModelSpec(lam=lam, d=d, D=0, p=p, q=q, P=P, Q=Q,
                              n_harmonics=n_harmonics, estimate_mu=est_mu,
                              seasonal=False)
        rounds, m_fit, diag, extra_itvs = _outlier_loop(
            ts, pol, spec_base, output_path, z_threshold, max_rounds)
    else:
        stem, ext = os.path.splitext(output_path)
        # B1: D=0 con armónicos en TODAS las frecuencias — el nulo que el MEG
        # necesita. Los órdenes ya identificados sobre ∇^d.
        b1_spec = ModelSpec(lam=lam, d=d, D=0, p=p, q=q, P=P, Q=Q,
                            n_harmonics=n_harmonics, estimate_mu=est_mu,
                            seasonal=True)
        b1 = _outlier_loop(ts, pol, b1_spec, f"{stem}_B1{ext}",
                           z_threshold, max_rounds)
        # B2: D=1. Los órdenes se re-identifican sobre ∇^d∇_s, que es otra
        # serie — usar los de B1 aquí sería identificar sobre lo que no es.
        specs_b2 = suggest_orders(ts, d=d, D=1, lam=lam, top_n=5)
        p2, q2 = pol.decide_orders(specs_b2)
        P2, Q2 = pol.decide_seasonal_orders(specs_b2)
        b2_spec = ModelSpec(lam=lam, d=d, D=1, p=p2, q=q2, P=P2, Q=Q2,
                            n_harmonics=0, estimate_mu=est_mu, seasonal=False)
        b2 = _outlier_loop(ts, pol, b2_spec, f"{stem}_B2{ext}",
                           z_threshold, max_rounds)

        ramas = {"B1": b1, "B2": b2}
        ruta, ruta_razon = pol.decide_seasonal_route(
            _meg_verdicts(b1[1]) if b1[1] is not None else {},
            _seasonal_ma_invertible(b2[1]) if b2[1] is not None else None,
            objetivo=objetivo,
            b1_ok=bool(b1[2] and b1[2].residuals_ok),
            b2_ok=bool(b2[2] and b2[2].residuals_ok))

        rounds, m_fit, diag, extra_itvs = ramas[ruta]
        # `decision` es la etiqueta que viaja a la cabecera y al guion: tiene que
        # decir la ruta ADOPTADA, no la que propuso `decide_seasonal_structure`
        # antes de contrastar nada.
        decision = ruta
        if ruta == "B2":
            D, n_harmonics, p, q, P, Q = 1, 0, p2, q2, P2, Q2
        # La ruta adoptada ocupa `output_path`; la otra se queda en su fichero
        # como rama abandonada, con su razón en el guion.
        _write_inp(ts, m_fit, output_path)

    return PipelineResult(
        lam=lam, d=d, D=D, p=p, q=q, n_harmonics=n_harmonics, decision=decision,
        boxcox_data=bc.data, seasonality_data=seas.data, orders_specs=specs,
        rounds=rounds, final_model=m_fit, final_diag=diag,
        interventions=extra_itvs,
        estimate_mu=est_mu,
        domain=domain,
        P=P, Q=Q,
        objetivo=objetivo, route=ruta, route_reason=ruta_razon, branches=ramas,
    )
