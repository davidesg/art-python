"""BUG-0271: extra-sample information can declare the DURATION of an event
(`evento_hasta`), and without it the declared nature no longer fixes the
shortest configuration blindly: in band and without an anomalous neighbour
come first."""
import os
import subprocess
import sys

import pytest

from art.configuracion import (Candidato, ConjuntoCandidatos, InfoExtramuestral,
                               describe_configuraciones)

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def test_bug_0271_repro_passes():
    r = subprocess.run([sys.executable, os.path.join(ROOT, "bugs", "BUG-0271-repro", "repro.py")],
                       capture_output=True, text=True, timeout=900,
                       env={**os.environ, "PYTHONPATH": os.path.join(ROOT, "src"),
                            "ART_NO_VIEWER": "1"})
    assert r.returncode == 0, r.stdout[-2000:] + r.stderr[-2000:]
    assert "CERRADO" in r.stdout


def _cand(n, aic, wald_p, vecino=None, fecha="1743"):
    return Candidato(arranque_resid=10, n_escalones=n, aic=aic, omega_1=1.0,
                     se_omega_1=0.5, wald_p=wald_p, fecha=fecha, fecha_fin=fecha,
                     etiqueta=f"{fecha}×{n}", model=object(), deja_vecino=vecino)


#: ACT 1743: ×2 out of band with a neighbour after, ×3 the best, ×4 in band;
#: every gain null (transitory).
def _act():
    return [_cand(2, 103.5, 0.4, vecino="después"), _cand(3, 100.0, 0.5),
            _cand(4, 100.5, 0.6)]


def _conj(cands, naturaleza="transitorio", hasta="", freq=1):
    return ConjuntoCandidatos(candidatos=cands, freq=freq, info=InfoExtramuestral(
        desde="1743", hasta=hasta, naturaleza=naturaleza,
        fuente="prueba sintética de BUG-0271", aportada_por="analista"))


def test_declared_duration_fixes_the_length():
    c = _conj(_act(), hasta="1744")
    assert c.n_escalones_declarado == 3
    assert c.fijado_por_lo_extramuestral.etiqueta == "1743×3"
    assert "fija la configuración en **1743×3**" in describe_configuraciones(c).summary


def test_declared_duration_of_three_years_takes_four_steps():
    assert _conj(_act(), hasta="1745").fijado_por_lo_extramuestral.etiqueta == "1743×4"


def test_permanent_duration_counts_no_return():
    c = _conj([_cand(2, 100.0, 0.001), _cand(3, 100.5, 0.001)],
              naturaleza="permanente", hasta="1744")
    assert c.n_escalones_declarado == 2
    assert c.fijado_por_lo_extramuestral.etiqueta == "1743×2"


def test_without_duration_in_band_and_without_neighbour_before_shortest():
    assert _conj(_act()).fijado_por_lo_extramuestral.etiqueta == "1743×3"


def test_duration_not_built_is_said():
    c = _conj(_act(), hasta="1748")
    assert c.duracion_declarada_sin_construir
    assert "no construyó esa configuración" in describe_configuraciones(c).summary


def test_quarterly_duration_uses_the_frequency():
    c = ConjuntoCandidatos(candidatos=[], freq=4, info=InfoExtramuestral(
        desde="Q3/2008", hasta="Q2/2009", naturaleza="transitorio",
        fuente="x", aportada_por="analista"))
    assert c.n_escalones_declarado == 5


def test_hasta_needs_desde_and_order():
    with pytest.raises(ValueError):
        InfoExtramuestral(hasta="1744")
    with pytest.raises(ValueError):
        InfoExtramuestral(desde="1744", hasta="1743")
