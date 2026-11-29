"""The influence analysis of the interventions and the retention rule.

In the school a term of intervention stays if it has an extra-sample
explanation or if it is INFLUENTIAL: removing it changes a unit-root test or
moves another parameter by more than one standard deviation. Significance
does not decide it. `test_interventions(influencia=True)` measures it and
gives the final table with the reason of each one; the explanation given at
Call 2 of `guided_intervention` is kept in the guion.
"""
import asyncio
import json
import os
import shutil

import numpy as np
import pytest

pytest.importorskip("fue")
os.environ.setdefault("ART_NO_VIEWER", "1")

import art.mcp_server as m
from art.influencia import (CambioParametro, Contrastes, InfluenciaDeUnGrupo,
                            analiza_influencia, bloques_de_incidente,
                            de_suceso, describe_influencia)
from art.pipeline import _load_fitted

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
INP = os.path.join(ROOT, "bugs", "BUG-0267-repro", "AGPROD_ma1.inp")
FUENTE = "cambio de régimen de la minería, prueba sintética"


def _call(tool, **kw):
    out = asyncio.run(m.mcp.call_tool(tool, kw))
    items = out[0] if isinstance(out, tuple) else out
    return "\n".join(getattr(c, "text", "") or "" for c in items)


@pytest.fixture(scope="module")
def flujo(tmp_path_factory):
    """Silver production of New Spain, IMA(1,1): a step at 1803 with its
    extra-sample source declared at Call 2, then an impulse at 1710 without."""
    d = str(tmp_path_factory.mktemp("inf"))
    g = os.path.join(d, "guion.json")
    a, b, c = (os.path.join(d, n) for n in ("A.inp", "A1.inp", "A2.inp"))
    shutil.copy(INP, a)
    _call("guided_intervention", inp_path=a, date="1803", evento_desde="1803",
          evento_naturaleza="permanente", evento_fuente=FUENTE,
          aportada_por="analista", guion_path=g)
    _call("guided_intervention", inp_path=a, date="1803", form="step",
          n_omega=1, output_path=b, guion_path=g)
    _call("guided_intervention", inp_path=b, date="1710", guion_path=g)
    _call("guided_intervention", inp_path=b, date="1710", form="impulse",
          n_omega=1, output_path=c, guion_path=g)
    return d, g, b, c


# ── the measure ────────────────────────────────────────────────────────────

def test_removing_an_intervention_gives_the_model_estimated_without_it(flujo):
    """The reduced model of the analysis is the model one would estimate
    without the term: here, the model that had only the step."""
    _d, _g, b, c = flujo
    _, con_una = _load_fitted(b)
    _, con_dos = _load_fitted(c)
    assert [i.type for i in con_dos.interventions] == ["step", "impulse"]
    an = analiza_influencia(con_dos, contrastes=False)
    g = an.del_indice(1)                       # remove the impulse
    assert not g.error
    sin = [x.sin for x in g.cambios]
    np.testing.assert_allclose(sin, np.asarray(con_una._result.params), rtol=2e-4,
                               atol=2e-4)
    # and the change is measured in the standard deviations of the FULL model
    k = g.cambios[0]
    assert k.en_dt == pytest.approx((k.sin - k.con) / k.dt)


def test_each_event_alone_and_no_structure(flujo):
    _d, _g, _b, c = flujo
    _, mod = _load_fitted(c)
    an = analiza_influencia(mod)
    assert [g.indices for g in an.grupos] == [[0], [1]]
    assert de_suceso(mod) == [0, 1]
    assert an.contrastes_completo.dcd_rechaza            # an MA(1): DCD applies
    assert an.contrastes_completo.sf_rechaza is None     # no AR: SF does not
    assert all(g.contrastes is not None for g in an.grupos)


def test_extra_groups_and_a_wrong_index(flujo):
    _d, _g, _b, c = flujo
    _, mod = _load_fitted(c)
    an = analiza_influencia(mod, grupos=[[1, 0]], contrastes=False)
    assert [g.indices for g in an.grupos] == [[0], [1], [0, 1]]
    assert len(an.grupos[2].cambios) == len(mod._result.params) - 2
    with pytest.raises(ValueError):
        analiza_influencia(mod, grupos=[[7]], contrastes=False)


class _Itv:
    def __init__(self, type, at, n=1):
        self.type, self.at, self.omega = type, at, [0.0] * n


class _Mod:
    def __init__(self, itvs):
        self.interventions = itvs


def test_contiguous_dates_are_one_incident():
    """Steps at 10, 11 and 13 (a quiet period inside) are one block; the one
    at 40 is alone; the harmonics are structure."""
    mod = _Mod([_Itv("cos", 0), _Itv("step", 10), _Itv("step", 11),
                _Itv("impulse", 13), _Itv("step", 40), _Itv("trend", 0)])
    assert de_suceso(mod) == [1, 2, 3, 4]
    assert bloques_de_incidente(mod) == [[1, 2, 3]]
    # a term with several omegas reaches as far as its last one
    mod = _Mod([_Itv("step", 10, n=3), _Itv("step", 14)])
    assert bloques_de_incidente(mod) == [[0, 1]]


# ── the criterion ──────────────────────────────────────────────────────────

def _grupo(cambios, cambia=False):
    return InfluenciaDeUnGrupo(indices=[0], etiqueta="step 1/2000",
                               cambios=cambios, contrastes=Contrastes(),
                               cambia_la_decision=cambia)


def test_more_than_one_standard_deviation_is_influential():
    poco = _grupo([CambioParametro("AR(1)", 0.50, 0.10, 0.58)])      # +0.8
    mucho = _grupo([CambioParametro("AR(1)", 0.50, 0.10, 0.58),
                    CambioParametro("MA(1)", 0.30, 0.05, 0.20)])     # -2.0
    assert poco.influyente is False and not poco.movidos
    assert mucho.influyente is True
    assert mucho.mayor.etiqueta == "MA(1)" and mucho.mayor.en_dt == pytest.approx(-2.0)
    assert "MA(1)" in mucho.razon()


def test_a_changed_unit_root_decision_is_influential_by_itself():
    g = _grupo([CambioParametro("AR(1)", 0.50, 0.10, 0.52)], cambia=True)
    assert g.influyente is True and "raíz unitaria" in g.razon()


def test_what_could_not_be_evaluated_is_not_called_non_influential():
    g = InfluenciaDeUnGrupo(indices=[0], etiqueta="x", error="no convergió")
    assert g.influyente is None


# ── the tool: the record in the guion and the final table ──────────────────

def test_the_source_given_at_call_2_stays_in_the_guion(flujo):
    _d, g, _b, _c = flujo
    nodos = [e for e in json.load(open(g))["entries"]
             if e.get("kind") == "node" and e["node"].get("nodo") == "intervenciones"]
    con = [e for e in nodos if e["node"].get("extramuestral")]
    assert len(con) == 1
    nd = con[0]["node"]
    assert nd["extramuestral"]["fuente"] == FUENTE
    assert nd["extramuestral"]["aportada_por"] == "analista"
    assert nd["at"] == 102 and nd["tipo"] == "step"          # 1803, 0-based
    assert FUENTE in con[0]["rationale"]


def test_the_final_table_gives_each_one_its_reason(flujo):
    _d, g, _b, c = flujo
    t = _call("test_interventions", inp_path=c, influencia=True, guion_path=g)
    assert "### Análisis de influencia" in t and "¿Se queda cada una?" in t
    fila = {l.split("|")[1].strip(): l for l in t.splitlines()
            if l.startswith("| step 1803") or l.startswith("| impulse 1710")}
    # the last two rows found are those of the final table
    assert FUENTE in fila["step 1803"] and "está explicada" in fila["step 1803"]
    assert "candidata a retirarse" in fila["impulse 1710"]
    assert "0 (impulso)" in fila["impulse 1710"]
    assert "SIN intervenir" in t
    assert "No se ha tocado ningún fichero" in t


def test_the_guion_is_found_beside_the_model_by_default(flujo):
    _d, _g, _b, c = flujo
    t = _call("test_interventions", inp_path=c, influencia=True)
    assert FUENTE in t


def test_without_the_option_the_output_is_the_one_it_was(flujo):
    _d, _g, _b, c = flujo
    t = _call("test_interventions", inp_path=c)
    assert "Análisis de influencia" not in t
    assert "Contraste de intervenciones" in t


def test_describe_says_when_there_is_nothing_to_analyse():
    from art.influencia import AnalisisInfluencia
    assert "No hay intervenciones" in describe_influencia(AnalisisInfluencia(grupos=[]))


def test_the_instructions_carry_the_retention_rule():
    t = m.mcp.instructions
    assert "QUÉ INTERVENCIONES SE QUEDAN" in t
    assert "influencia=True" in t
    assert "tu conocimiento general no es información extramuestral" in " ".join(t.split())
