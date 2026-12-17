"""BUG-0268: with no rung of the ladder holding, the scalar rung that fails
Treadway is not recommended over the one that passes it; and the declared
nature of the event chooses, within the declared date, the configuration that
extra-sample information fixes."""
import os
import subprocess
import sys

import pytest

from art.configuracion import (Candidato, ConjuntoCandidatos, InfoExtramuestral,
                               describe_configuraciones)

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _repro():
    return subprocess.run([sys.executable, os.path.join(ROOT, "bugs", "BUG-0268-repro", "repro.py")],
                          capture_output=True, text=True, timeout=900,
                          env={**os.environ, "PYTHONPATH": os.path.join(ROOT, "src"),
                               "ART_NO_VIEWER": "1"})


def test_bug_0268_repro_passes():
    """The two manifestations that were fixed, on the series of the report
    (1739): the ladder recommends 1b and Call 2 does not fix a step. The bug
    was reopened on 11 Dec 2026 with a third one, tracked below."""
    r = _repro()
    assert "recommended: 1b" in r.stdout, r.stdout[-2000:] + r.stderr[-2000:]
    assert "recomienda 1a" not in r.stdout
    assert "lo extramuestral fija un escalón por la fecha" not in r.stdout


@pytest.mark.xfail(strict=True, reason="BUG-0268 reopened: with only a step in "
                   "the set, an event declared transitory fixes it and does not say so")
def test_bug_0268_third_manifestation_is_closed():
    r = _repro()
    assert r.returncode == 0 and "CERRADO" in r.stdout


def _cand(n, aic, wald_p, fecha="1739"):
    return Candidato(arranque_resid=10, n_escalones=n, aic=aic, omega_1=-1.0,
                     se_omega_1=0.5, wald_p=wald_p, fecha=fecha, fecha_fin=fecha,
                     etiqueta=f"{fecha}×{n}", model=object())


def _conj(cands, naturaleza):
    return ConjuntoCandidatos(candidatos=cands, info=InfoExtramuestral(
        desde="1739", naturaleza=naturaleza, fuente="prueba sintética de BUG-0268",
        aportada_por="analista"))


#: At the declared date: one step (its only omega far from zero), two steps
#: with a gain not distinct from zero, three steps with a gain that is.
def _tres():
    return [_cand(1, 105.0, 1e-6), _cand(2, 101.0, 0.27), _cand(3, 100.0, 0.001)]


def test_declared_transitory_fixes_the_shortest_that_returns():
    c = _conj(_tres(), "transitorio")
    assert c.fijado_por_lo_extramuestral.etiqueta == "1739×2"
    assert c.concuerda_con_lo_extramuestral is True
    assert "fija la configuración en **1739×2**" in describe_configuraciones(c).summary


def test_declared_permanent_fixes_the_shortest_that_stays():
    c = _conj(_tres(), "permanente")
    assert c.fijado_por_lo_extramuestral.etiqueta == "1739×1"


def test_without_a_nature_the_date_alone_fixes_the_first_as_before():
    c = _conj(_tres(), "")
    assert c.fijado_por_lo_extramuestral.etiqueta == "1739×1"


def test_when_no_configuration_agrees_the_first_stays_and_the_mismatch_is_said():
    """Declared transitory, and every configuration at the date rejects a null
    gain: nothing is invented; the first stays and it does not agree."""
    c = _conj([_cand(1, 100.0, 1e-6), _cand(2, 101.0, 0.001)], "transitorio")
    assert c.fijado_por_lo_extramuestral.etiqueta == "1739×1"
    assert c.concuerda_con_lo_extramuestral is not True


def test_a_fixed_configuration_out_of_band_is_said():
    c = _conj([_cand(1, 100.0, 1e-6), _cand(2, 104.0, 0.27)], "transitorio")
    assert c.fijado_por_lo_extramuestral.etiqueta == "1739×2"
    assert c.lo_fijado_esta_fuera_de_banda
    assert "fuera de la banda de AIC" in describe_configuraciones(c).summary
