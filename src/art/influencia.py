"""art.influencia — el análisis de influencia de las intervenciones.

Qué pregunta contesta
---------------------
Que un ω sea significativo no dice que la intervención deba quedarse. La
escuela lo decide con otra regla, la misma en las cinco tesis que dirigió
Treadway (Muñoz Polo 2001; Valbuena 2003; Vicente 2004; Brajín 2004; Guerrero
2008): un término de intervención SE MANTIENE si

    1. hay información extramuestral que lo explique, o
    2. es INFLUYENTE.

Y la influencia se mide así, sobre un modelo ya adecuado: se quita el término,
se reestima y se mira

    a) si cambia la decisión sobre el orden de integración, repitiendo los
       contrastes (Shin-Fuller sobre el AR, DCD sobre el MA) con y sin él;
    b) si algún OTRO parámetro cambia en más de una desviación típica.

Primero cada intervención por separado; después, en bloque, las que caen en
fechas contiguas (un mismo incidente); pares y tríos arbitrarios, a petición.

El criterio de una desviación típica es, en palabras de las tesis, «arbitrario
en varios sentidos» y «se aplica con flexibilidad»: esto da la medida, no el
veredicto. Lo no influyente y sin explicación es candidato a retirarse aunque
sea significativo; reducir σ̂ no justifica una intervención.

Qué NO hace
-----------
No quita nada ni escribe ningún fichero: reestima copias en memoria. La
decisión es del analista.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Sequence

import numpy as np

#: Deterministas que son ESTRUCTURA (estacionalidad, calendario, tendencia) y
#: no sucesos: no se les analiza la influencia, pero cuentan como «otros
#: parámetros» que una intervención puede mover.
ESTRUCTURA = ("cos", "sin", "alter", "easter", "trend")

#: El criterio de las tesis, en desviaciones típicas del modelo CON el término.
UMBRAL_DT = 1.0

#: Hueco máximo, en períodos, para que dos intervenciones cuenten como el mismo
#: incidente y se evalúen también en bloque.
HUECO_INCIDENTE = 2


@dataclass
class CambioParametro:
    etiqueta: str
    con: float          # estimación en el modelo completo
    dt: float           # su desviación típica en el modelo completo
    sin: float          # estimación al quitar el término
    @property
    def en_dt(self) -> float:
        """El cambio, en desviaciones típicas del modelo completo."""
        if not np.isfinite(self.dt) or self.dt <= 0:
            return float("nan")
        return (self.sin - self.con) / self.dt


@dataclass
class Contrastes:
    """Lo que dicen los contrastes de raíz unitaria sobre UN modelo.

    `None` = el contraste no se aplica a este modelo (sin AR libre, sin MA(1)
    libre) o no se pudo calcular; el porqué va en `notas`.
    """
    sf_rechaza: bool | None = None          # SF rechaza la raíz unitaria del AR
    sf_estadistico: float | None = None
    dcd_rechaza: list = field(default_factory=list)   # por factor MA(1)
    dcd_estadistico: list = field(default_factory=list)
    notas: list = field(default_factory=list)

    @property
    def decision(self) -> tuple:
        return (self.sf_rechaza, tuple(self.dcd_rechaza))

    def en_palabras(self) -> str:
        partes = []
        if self.sf_rechaza is not None:
            partes.append(f"SF {self.sf_estadistico:.2f} "
                          + ("rechaza" if self.sf_rechaza else "no rechaza"))
        for k, (r, e) in enumerate(zip(self.dcd_rechaza, self.dcd_estadistico)):
            partes.append(f"DCD{'' if len(self.dcd_rechaza) == 1 else k + 1} "
                          f"{e:.2f} " + ("rechaza" if r else "no rechaza"))
        return "; ".join(partes) if partes else "sin contraste aplicable"


@dataclass
class InfluenciaDeUnGrupo:
    indices: list               # índices 0-based en model.interventions
    etiqueta: str
    cambios: list = field(default_factory=list)       # CambioParametro
    contrastes: Contrastes | None = None              # del modelo SIN el grupo
    cambia_la_decision: bool | None = None            # frente al completo
    sigma_con: float | None = None
    sigma_sin: float | None = None
    error: str = ""

    @property
    def mayor(self) -> CambioParametro | None:
        vivos = [c for c in self.cambios if np.isfinite(c.en_dt)]
        return max(vivos, key=lambda c: abs(c.en_dt)) if vivos else None

    @property
    def movidos(self) -> list:
        """Los parámetros que cambian más del umbral."""
        return [c for c in self.cambios
                if np.isfinite(c.en_dt) and abs(c.en_dt) > UMBRAL_DT]

    @property
    def influyente(self) -> bool | None:
        """Por el criterio de las tesis. None si no se pudo evaluar."""
        if self.error:
            return None
        return bool(self.movidos) or bool(self.cambia_la_decision)

    def razon(self) -> str:
        if self.error:
            return f"no se pudo evaluar: {self.error}"
        r = []
        if self.cambia_la_decision:
            r.append("cambia un contraste de raíz unitaria")
        if self.movidos:
            m = self.mayor
            r.append(f"mueve {len(self.movidos)} parámetro(s) más de "
                     f"{UMBRAL_DT:g} d.t. (el que más, {m.etiqueta}: "
                     f"{m.en_dt:+.2f})")
        if not r:
            m = self.mayor
            return ("ningún parámetro cambia más de "
                    f"{UMBRAL_DT:g} d.t."
                    + (f" (el que más, {m.etiqueta}: {m.en_dt:+.2f})" if m else "")
                    + (" y los contrastes no cambian"
                       if self.cambia_la_decision is False else ""))
        return "; ".join(r)


@dataclass
class AnalisisInfluencia:
    grupos: list                                   # InfluenciaDeUnGrupo
    contrastes_completo: Contrastes | None = None
    etiquetas_itv: dict = field(default_factory=dict)   # índice -> etiqueta

    def del_indice(self, i: int) -> InfluenciaDeUnGrupo | None:
        """La evaluación INDIVIDUAL de la intervención `i`."""
        return next((g for g in self.grupos if g.indices == [i]), None)

    def influyente(self, i: int) -> bool | None:
        """¿Es influyente la intervención `i`, sola o dentro de un bloque?"""
        vistos = [g.influyente for g in self.grupos if i in g.indices]
        if any(v is True for v in vistos):
            return True
        if vistos and all(v is False for v in vistos):
            return False
        return None


def _posiciones_omega(model, idx: int) -> list:
    """Posiciones en `params` de los parámetros libres de la intervención."""
    from art.interventions import _intervention_param_start
    itv = model.interventions[idx]
    k0 = _intervention_param_start(model, idx)
    om = list(itv.omega or [])
    omf = list(itv.omega_free or [True] * len(om))
    dl = list(getattr(itv, "delta", None) or [])
    dlf = list(getattr(itv, "delta_free", None) or [True] * len(dl))
    n = sum(1 for f in omf if f) + sum(1 for f in dlf if f)
    return list(range(k0, k0 + n))


def _contrasta(model) -> Contrastes:
    """SF y DCD sobre el modelo tal como está, los que se le puedan aplicar."""
    from art.formal_tests import shin_fuller, dcd
    c = Contrastes()
    try:
        r = shin_fuller(model)
        c.sf_rechaza = bool(r.stationary)
        c.sf_estadistico = float(r.phi_1u)
    except Exception:
        c.notas.append("Shin-Fuller (no hay AR regular libre)")
    try:
        for r in dcd(model):
            if r.calculable:
                c.dcd_rechaza.append(bool(r.rejects_5pct))
                c.dcd_estadistico.append(float(r.lr))
            else:
                c.notas.append(f"DCD ({r.motivo_no_calculable})")
    except Exception:
        c.notas.append("DCD (no hay MA(1) regular libre)")
    return c


def etiqueta_intervencion(model, idx: int) -> str:
    """`step 1/1739`, con la fecha del calendario de la serie."""
    itv = model.interventions[idx]
    try:
        yr, per = model.series._obs_to_date(int(itv.at) + 1)
        freq = int(getattr(model.series, "freq", 1) or 1)
        fecha = f"{per}/{yr}" if freq > 1 else str(yr)
    except Exception:
        fecha = f"obs {int(getattr(itv, 'at', 0)) + 1}"
    n = len(itv.omega or [])
    return f"{itv.type} {fecha}" + (f" ×{n}" if n > 1 else "")


def de_suceso(model) -> list:
    """Índices de las intervenciones que son sucesos, no estructura."""
    return [i for i, it in enumerate(model.interventions or [])
            if str(getattr(it, "type", "")).lower() not in ESTRUCTURA]


def bloques_de_incidente(model, hueco: int = HUECO_INCIDENTE) -> list:
    """Los grupos de dos o más intervenciones en fechas contiguas."""
    idx = sorted(de_suceso(model), key=lambda i: int(model.interventions[i].at))
    bloques, actual = [], []
    for i in idx:
        it = model.interventions[i]
        fin_prev = None
        if actual:
            p = model.interventions[actual[-1]]
            fin_prev = int(p.at) + max(0, len(p.omega or []) - 1)
        if actual and int(it.at) - fin_prev <= hueco:
            actual.append(i)
        else:
            if len(actual) > 1:
                bloques.append(actual)
            actual = [i]
    if len(actual) > 1:
        bloques.append(actual)
    return bloques


def analiza_influencia(model, grupos: Sequence[Sequence[int]] | None = None,
                       contrastes: bool = True,
                       hueco: int = HUECO_INCIDENTE) -> AnalisisInfluencia:
    """La influencia de cada intervención de suceso del modelo.

    Parameters
    ----------
    model      : fue.Model ya estimado (y adecuado: sobre un modelo que no deja
                 ruido blanco la influencia no se puede leer).
    grupos     : grupos ADICIONALES de índices 0-based a evaluar en bloque
                 (pares, tríos). Siempre se evalúan cada una por separado y los
                 bloques de fechas contiguas.
    contrastes : repetir SF y DCD con y sin cada grupo. Son una reestimación
                 restringida más por contraste y grupo.
    """
    from art.escalera import _clona_con
    from art.diagnosis import diagnose

    if getattr(model, "_result", None) is None:
        raise RuntimeError("el modelo no está estimado")
    itvs = list(model.interventions or [])
    suceso = de_suceso(model)
    params = np.asarray(model._result.params, dtype=float)
    ses = np.asarray(model._result.std_errors, dtype=float)
    try:
        labels = list(diagnose(model).param_labels or [])
    except Exception:
        labels = []
    if len(labels) != len(params):
        labels = [f"x[{k + 1}]" for k in range(len(params))]

    lista = [[i] for i in suceso] + bloques_de_incidente(model, hueco)
    for g in (grupos or []):
        g = sorted({int(i) for i in g})
        if not g or any(i not in suceso for i in g):
            raise ValueError(
                f"grupo {list(g)}: sólo índices de intervenciones de suceso "
                f"({suceso})")
        if g not in lista:
            lista.append(g)

    base = _contrasta(model) if contrastes else None
    try:
        sigma_con = float(np.sqrt(model._result.sigma2))
    except Exception:
        sigma_con = None

    out = AnalisisInfluencia(
        grupos=[], contrastes_completo=base,
        etiquetas_itv={i: etiqueta_intervencion(model, i) for i in suceso})
    for g in lista:
        res = InfluenciaDeUnGrupo(
            indices=list(g),
            etiqueta=" + ".join(out.etiquetas_itv[i] for i in g),
            sigma_con=sigma_con)
        try:
            fuera = set()
            for i in g:
                fuera.update(_posiciones_omega(model, i))
            quedan = [k for k in range(len(params)) if k not in fuera]
            m2 = _clona_con(model, [it for j, it in enumerate(itvs) if j not in g])
            m2.fit()
            p2 = np.asarray(m2._result.params, dtype=float)
            if len(p2) != len(quedan):
                raise RuntimeError(
                    f"el modelo reducido tiene {len(p2)} parámetros y se "
                    f"esperaban {len(quedan)}")
            res.cambios = [CambioParametro(labels[k], float(params[k]),
                                           float(ses[k]), float(p2[j]))
                           for j, k in enumerate(quedan)]
            try:
                res.sigma_sin = float(np.sqrt(m2._result.sigma2))
            except Exception:
                pass
            if contrastes:
                res.contrastes = _contrasta(m2)
                res.cambia_la_decision = (
                    res.contrastes.decision != base.decision)
        except Exception as e:
            res.error = f"{type(e).__name__}: {e}"
        out.grupos.append(res)
    return out


def describe_influencia(a: AnalisisInfluencia,
                        justificadas: dict | None = None,
                        tests: Sequence | None = None,
                        escala: float = 1.0,
                        no_tratados: Sequence | None = None) -> str:
    """El análisis, en texto, y la tabla final de intervenciones.

    justificadas : índice -> fuente extramuestral (del guion).
    tests        : los `InterventionTestResult` del modelo, para dar ω̂ y ĝ con
                   su desviación típica en la tabla final.
    escala       : divisor de presentación de los ω (`escala_omega`).
    no_tratados  : [(fecha, z)] de los residuos extremos que el modelo deja sin
                   intervenir.
    """
    justificadas = justificadas or {}
    por_idx = {t.itv_index: t for t in (tests or [])}
    if not a.grupos:
        return "*No hay intervenciones de suceso en el modelo.*"
    L = ["### Análisis de influencia", "",
         "*Cada intervención se quita, el modelo se reestima y se mira qué "
         "cambia en lo demás: los contrastes de raíz unitaria y los otros "
         f"parámetros, en desviaciones típicas (criterio: más de {UMBRAL_DT:g}; "
         "es una convención y se aplica con flexibilidad). No se ha tocado "
         "ningún fichero.*", ""]
    if a.contrastes_completo is not None:
        L += [f"Modelo completo: {a.contrastes_completo.en_palabras()}.", ""]
    L += ["| se quita | mayor cambio en otro parámetro | contrastes sin ella | σ̂ₐ al quitarla | ¿influyente? |",
          "|---|---|---|---|---|"]
    for g in a.grupos:
        if g.error:
            L.append(f"| {g.etiqueta} | — | — | — | no evaluable: {g.error} |")
            continue
        m = g.mayor
        cam = f"{m.etiqueta}: {m.en_dt:+.2f} d.t." if m else "—"
        con = (g.contrastes.en_palabras() if g.contrastes is not None else "—")
        if g.cambia_la_decision:
            con += " — **cambia**"
        sig = (f"{100.0 * (g.sigma_sin / g.sigma_con - 1.0):+.1f} %"
               if g.sigma_con and g.sigma_sin else "—")
        L.append(f"| {g.etiqueta} | {cam} | {con} | {sig} | "
                 + ("**sí**" if g.influyente else "no") + " |")
    L.append("")
    for g in a.grupos:
        if g.movidos:
            L.append(f"- Al quitar **{g.etiqueta}** cambian más de "
                     f"{UMBRAL_DT:g} d.t.: "
                     + "; ".join(f"{c.etiqueta} {c.con:+.4g} ({c.dt:.4g}) → "
                                 f"{c.sin:+.4g} [{c.en_dt:+.2f}]"
                                 for c in sorted(g.movidos,
                                                 key=lambda c: -abs(c.en_dt))))
    L += ["", "#### ¿Se queda cada una?", "",
          "*La regla de la escuela: un término de intervención se mantiene si "
          "tiene explicación extramuestral o si es influyente. Que su ω sea "
          "significativo no basta, y que reduzca σ̂ₐ tampoco.*", "",
          "| intervención | ω̂ (d.t.) | ĝ (d.t.) | explicación extramuestral | influyente | lectura |",
          "|---|---|---|---|---|---|"]
    for i, et in a.etiquetas_itv.items():
        inf = a.influyente(i)
        fuente = (justificadas.get(i) or "").strip()
        if fuente:
            lectura = "se mantiene: está explicada"
        elif inf:
            lectura = ("se mantiene por influyente; **sin explicación**: "
                       "búscala o dilo")
        elif inf is False:
            lectura = ("**candidata a retirarse**: ni explicada ni influyente. "
                       "Decide el analista")
        else:
            lectura = "sin evaluar"
        t = por_idx.get(i)
        om = gan = "—"
        if t is not None:
            om = ", ".join(f"{w / escala:+.4g} ({s_ / escala:.3g})"
                           for w, s_ in zip(t.omega, t.omega_se))
            if t.entrada == "impulso":
                gan = "0 (impulso)"
            elif len(t.omega) > 1 and t.omega_1 is not None:
                gan = (f"{t.omega_1 / escala:+.4g}"
                       + (f" ({t.se_omega_1 / escala:.3g})"
                          if t.se_omega_1 is not None else ""))
        L.append(f"| {et} | {om} | {gan} | {fuente or '—'} | "
                 + ("sí" if inf else "no" if inf is False else "?")
                 + f" | {lectura} |")
    if no_tratados:
        L += ["", "Residuos extremos que el modelo deja SIN intervenir: "
              + ", ".join(f"{f} ({z:+.2f}σ)" for f, z in no_tratados)
              + ". No intervenir un extremo es una decisión tan válida como "
              "intervenirlo: si no distorsiona la identificación ni tiene "
              "explicación, se deja y se dice."]
    notas = sorted({n for g in a.grupos if g.contrastes for n in g.contrastes.notas}
                   | set(a.contrastes_completo.notas if a.contrastes_completo else []))
    if notas:
        L += ["", "*Contrastes que no se aplican a este modelo tal como está: "
              + " · ".join(notas) + ". La decisión de orden de integración "
              "con y sin una intervención se contrasta con `formal_tests` "
              "sobre los dos modelos.*"]
    return "\n".join(L)
