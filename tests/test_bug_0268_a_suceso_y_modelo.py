"""BUG-0268 (a): a rung holds if it resolves the EVENT (absorbs its date and
leaves no anomalous neighbour); Q and JB belong to the MODEL, are reported
apart and disqualify no form. And two steps with zero gain at the event date
are recommended as what they are: one impulse (`1b`).

Decided on the study of 2026-11-29 (4,983 simulated events with known truth,
53 real episodes)."""
import numpy as np
import fue

from art.escalera import describe_escalera, escalera_de_ockham
from art.pipeline import _make_model
from art.policy import decide_episodios

N, T = 120, 60


def _caso(verdad, k, theta, ajuste, seed):
    rng = np.random.default_rng(seed)
    a = rng.standard_normal(N + 1)
    y = np.cumsum(a[1:] - theta * a[:-1]) + 100.0
    if verdad == "escalon":
        y[T:] -= k
    elif verdad == "impulso":
        y[T] -= k
    else:                                   # falls k, half of it comes back
        y[T] -= k
        y[T + 1:] -= k / 2
    ts = fue.TimeSeries(y.tolist(), freq=1, start=(1900, 1), name="S")
    m = (fue.Model(ts, d=1, mu=0.0, estimate_mu=False, refactor=1.0)
         if ajuste == "rw" else _make_model(ts, 1.0, 1, 0, 0, 1, 0))
    m.fit()
    r = np.asarray(m._result.residuals, dtype=float)
    z = r / r.std(ddof=0)
    ext = [(i + 1, float(z[i])) for i in range(len(z)) if abs(z[i]) > 3.0]
    obs = T - (N - len(z)) + 1
    ep = next(e for e in decide_episodios(ext, d=1)
              if e.inicio <= obs + 1 and e.fin >= obs)
    return m, ep


def test_a_rung_holds_on_the_event_alone():
    """ARMA omitted: Q rejects under every rung, and the step still holds."""
    m, ep = _caso("escalon", 9.0, 0.6, "rw", 1000)
    esc = escalera_de_ockham(m, ep)
    p = esc.por_nivel("1a")
    assert not p.adecuado and p.se_sostiene
    assert esc.recomendado == "1a"
    assert not any("Inadecuación" in r for r in esc.razones_para_subir)
    assert "MODELO, no del suceso" in esc.falta_estructura
    txt = describe_escalera(esc).summary
    assert "El suceso y el modelo, por separado" in txt
    assert "el modelo es adecuado" not in txt


def test_an_adequate_model_says_nothing_about_missing_structure():
    m, ep = _caso("escalon", 9.0, 0.0, "rw", 1000)
    esc = escalera_de_ockham(m, ep)
    assert esc.recomendado == "1a" and esc.falta_estructura == ""
    assert "el modelo es adecuado" in describe_escalera(esc).summary


def test_a_partial_return_goes_up_although_q_rejects():
    """It fell 9 sigma and half came back, with the ARMA omitted: before,
    rung 2 was disqualified by Q and the ladder fell back to a scalar."""
    hechos = 0
    for seed in range(1000, 1012):
        try:
            m, ep = _caso("parcial", 9.0, 0.6, "rw", seed)
        except StopIteration:
            continue
        esc = escalera_de_ockham(m, ep)
        hechos += esc.recomendado == "2" and esc.por_nivel("2").transitorio is False
    assert hechos >= 8


def test_two_steps_with_zero_gain_are_recommended_as_one_impulse():
    """An impulse under a model with an MA: the residual signature does not
    show the compensated pair, the ladder climbs to rung 2, and rung 2 with
    zero gain is the impulse."""
    reducidos = total = 0
    for seed in range(1000, 1015):
        try:
            m, ep = _caso("impulso", 9.0, 0.6, "ma", seed)
        except StopIteration:
            continue
        esc = escalera_de_ockham(m, ep)
        total += 1
        if esc.reduccion:
            reducidos += 1
            assert esc.recomendado == "1b" and not esc.subio
            assert not esc.ningun_peldano_se_sostiene
            assert esc.por_nivel("2").transitorio and esc.por_nivel("1b").se_sostiene
            assert "forma reducida del peldaño 2" in describe_escalera(esc).summary
    assert total >= 10 and reducidos >= 0.6 * total


def test_a_plain_step_is_not_reduced():
    for seed in range(1000, 1008):
        m, ep = _caso("escalon", 9.0, 0.6, "ma", seed)
        esc = escalera_de_ockham(m, ep)
        assert esc.reduccion == ""
        assert esc.recomendado != "1b"
