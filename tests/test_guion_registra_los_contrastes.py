"""Los números de los contrastes formales quedan en el guion, sin copiarlos.

`formal_tests` imprimía cada contraste con su estadístico y su crítico AL
ASISTENTE, y al guion llegaba lo que éste escribiera después: «d=1 confirmado
por Shin-Fuller y DCD». El veredicto, sin la cifra que lo sostiene. Quien
escribe luego el caso de la serie —desde el guion— tiene que dar cada contraste
con su hipótesis, su estadístico y su valor crítico, y no los encontraba.

Ahora los escribe la herramienta, en la entrada del modelo:

  · `contrastes`     una fila por contraste ejecutado (`formal_tests`);
  · `factorizacion`  una fila por factor del AR (`ar_factorization`).

Lo que se comprueba aquí:

  1. las cifras registradas son las de los resultados (`ShinFullerResult`,
     `DCDResult`, `MEGResult`), no una transcripción del texto;
  2. repetir la corrida AÑADE —regla del guion, BUG-0058 / BUG-0207—;
  3. un modelo que no está en el guion no registra nada, y la herramienta
     contesta igual: el registro nunca tumba el contraste;
  4. un guion anterior a los campos se sigue leyendo (BUG-0098);
  5. los campos sobreviven a guardar y leer.
"""
import json
import math
import os
import shutil
import warnings

import numpy as np
import pytest

fue = pytest.importorskip("fue")

import art.mcp_server as srv  # noqa: E402
from art.formal_tests import dcd_overdiff_regular, meg, shin_fuller  # noqa: E402
from art.guion import (Guion, GuionEntry, entradas_del_modelo,  # noqa: E402
                       load_guion, registra_resultados, save_guion)
from art.pipeline import _RESCALE_FACTOR, _write_inp, estimar  # noqa: E402

AQUI = os.path.dirname(os.path.abspath(__file__))


def _fn(tool):
    return getattr(tool, "fn", tool)


def _txt(out):
    return "\n".join(x if isinstance(x, str) else getattr(x, "text", "")
                     for x in out)


def _call(tool, *a, **k):
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        return _txt(_fn(tool)(*a, **k))


def _entrada(gp, nombre="m01"):
    return next(e for e in json.load(open(gp, encoding="utf-8"))["entries"]
                if e["name"] == nombre)


def _fila(filas, contraste, corrida=1, **donde):
    return next(f for f in filas
                if f["contraste"] == contraste and f["corrida"] == corrida
                and all(f.get(k) == v for k, v in donde.items()))


@pytest.fixture(scope="module")
def caso(tmp_path_factory):
    """Un índice mensual con estacionalidad determinista y un AR(2) en d=1,
    estimado y REGISTRADO en su guion como `m01`.

    Sobre él corren Shin-Fuller (hay AR con raíz real positiva), el DCD de
    sobrediferenciación y el MEG en las seis frecuencias (D=0 con armónicos).
    """
    d = tmp_path_factory.mktemp("contrastes")
    rng = np.random.default_rng(207)
    n = 168
    a = rng.standard_normal(n) * 0.004
    infl = np.zeros(n)
    for t in range(1, n):
        infl[t] = 0.5 * infl[t - 1] + a[t]
    est = 0.01 * np.sin(2 * np.pi * np.arange(n) / 12)
    y = np.exp(np.log(80) + np.cumsum(infl + 0.002) + est)
    ts = fue.TimeSeries(y.tolist(), freq=12, start=(2005, 1), name="IPCX")
    base = str(d / "IPCX.inp")
    _write_inp(ts, fue.Model(ts, d=1, boxlam=0.0, refactor=_RESCALE_FACTOR), base)
    gp = str(d / "IPCX_guion.json")
    inp = str(d / "m01.inp")
    _call(srv.confirm_and_estimate, base, inp, lam=0, d=1, D=0, p=2, q=0,
          guion_path=gp, guion_name="m01")
    assert _entrada(gp)["contrastes"] == []      # nace vacío: aún no se corrió
    salida = _call(srv.formal_tests, inp, run_meg=True, guion_path=gp)
    return d, inp, gp, salida


# ── 1. Las cifras son las de los resultados ──────────────────────────────

def test_los_contrastes_quedan_en_la_entrada_del_modelo(caso):
    _, _, gp, salida = caso
    filas = _entrada(gp)["contrastes"]
    nombres = [f["contraste"] for f in filas]
    assert "Shin-Fuller" in nombres
    assert "DCD sobrediferenciación" in nombres
    assert nombres.count("MEG") == 6             # una fila por frecuencia
    # cada fila lleva lo que el caso de la serie tiene que dar
    for f in filas:
        for campo in ("contraste", "hipotesis", "estadistico", "critico",
                      "veredicto", "fecha", "corrida", "modelo_adecuado"):
            assert campo in f, f"a «{f['contraste']}» le falta `{campo}`"
        assert f["hipotesis"].startswith("H₀")
        assert f["corrida"] == 1
    # y la herramienta dice, en una línea, que constan y dónde
    assert "registrados en el guion" in salida and "`contrastes`" in salida
    assert "«m01»" in salida


def test_shin_fuller_registrado_es_el_del_resultado(caso):
    _, inp, gp, _ = caso
    _, m = estimar(inp)
    r = shin_fuller(m)
    f = _fila(_entrada(gp)["contrastes"], "Shin-Fuller")
    assert f["estadistico"] == pytest.approx(r.phi_1u, rel=1e-6)
    assert f["nombre_estadistico"] == "Φ̂₁ᵤ"
    assert f["critico"] == pytest.approx(r.crit_5pct)
    assert f["criticos"] == {"10%": pytest.approx(r.crit_10pct),
                             "5%": pytest.approx(r.crit_5pct),
                             "1%": pytest.approx(r.crit_1pct)}
    assert f["gl"] == r.df and f["n"] == r.n
    assert f["estimacion"] == pytest.approx(r.phi_dominant, rel=1e-6)
    assert f"{r.phi_null:.4f}" in f["hipotesis"]
    # el veredicto es la lectura de la herramienta, no otra
    assert ("Estacionario" in f["veredicto"]) == r.stationary


def test_dcd_de_sobrediferenciacion_registrado_es_el_del_resultado(caso):
    _, inp, gp, salida = caso
    _, m = estimar(inp)
    r = dcd_overdiff_regular(m)
    f = _fila(_entrada(gp)["contrastes"], "DCD sobrediferenciación")
    assert f["estadistico"] == pytest.approx(r.lr, rel=1e-5, abs=1e-8)
    assert f["nombre_estadistico"] == "LR"
    assert f["critico"] == pytest.approx(r._crit["5%"])
    assert f["criticos"] == {k: pytest.approx(v) for k, v in r._crit.items()}
    assert f["estimacion"] == pytest.approx(r.coef_free, rel=1e-5)
    assert "θ=1" in f["hipotesis"]
    # lo registrado y lo impreso son la MISMA línea
    assert f"LR={f['estadistico']:.3f} (crít 5%={f['critico']:.2f})" in salida
    assert f["veredicto"] in salida


def test_meg_registrado_por_frecuencia_es_el_del_resultado(caso):
    _, inp, gp, _ = caso
    _, m = estimar(inp)
    filas = _entrada(gp)["contrastes"]
    for r in meg(m):
        f = _fila(filas, "MEG", frecuencia=r.freq)
        assert f["estado"] == r.status and f["veredicto"] == r.status
        assert f["estadistico"] == pytest.approx(r.dcd_result.lr,
                                                 rel=1e-4, abs=1e-6)
        assert f["critico"] == pytest.approx(r.dcd_result._crit["5%"])


# ── 2. Repetir AÑADE ─────────────────────────────────────────────────────

def test_la_segunda_corrida_se_anade_y_no_pisa(caso):
    _, inp, gp, _ = caso
    antes = _entrada(gp)["contrastes"]
    salida = _call(srv.formal_tests, inp, run_meg=False, guion_path=gp)
    ahora = _entrada(gp)["contrastes"]
    assert ahora[:len(antes)] == antes, "la primera corrida ha cambiado"
    nuevas = ahora[len(antes):]
    assert nuevas and {f["corrida"] for f in nuevas} == {2}
    # sin MEG en la segunda: se registra lo que se EJECUTÓ, no lo que cabría
    assert "MEG" not in [f["contraste"] for f in nuevas]
    assert "Shin-Fuller" in [f["contraste"] for f in nuevas]
    assert "corrida 2" in salida
    # las dos constan, y la entrada sigue siendo UNA
    es = [e for e in json.load(open(gp, encoding="utf-8"))["entries"]
          if e["name"] == "m01"]
    assert len(es) == 1


def test_el_pre_del_modelo_lleva_a_la_misma_entrada(caso):
    """La entrada se busca por la huella del `.pre`, no por el nombre que se
    pase: el `.pre` y su `.inp` son el mismo modelo."""
    _, inp, gp, _ = caso
    g = load_guion(gp)
    por_inp = entradas_del_modelo(g, inp)
    por_pre = entradas_del_modelo(g, inp[:-4] + ".pre")
    assert [e.name for e in por_inp] == ["m01"]
    assert [e.version for e in por_pre] == [e.version for e in por_inp]


# ── 3. Fuera del guion no se registra, y la herramienta contesta ─────────

def test_un_modelo_que_no_esta_en_el_guion_no_registra_nada(caso, tmp_path):
    _, inp, gp, _ = caso
    otro = str(tmp_path / "suelto.inp")
    shutil.copy(inp, otro)                      # mismo modelo, sin registrar
    antes = open(gp, encoding="utf-8").read()
    salida = _call(srv.formal_tests, otro, run_meg=False, guion_path=gp)
    assert "Contrastes formales" in salida and "Shin-Fuller" in salida
    assert "sin registrar" in salida and "no es una entrada" in salida
    assert open(gp, encoding="utf-8").read() == antes


def test_sin_guion_la_herramienta_contesta_y_no_crea_ninguno(caso, tmp_path):
    _, inp, _, _ = caso
    otro = str(tmp_path / "suelto.inp")
    shutil.copy(inp, otro)
    salida = _call(srv.formal_tests, otro, run_meg=False)
    assert "Contrastes formales" in salida
    assert "sin registrar: no hay guion" in salida
    assert [f for f in os.listdir(tmp_path) if f.endswith(".json")] == []


def test_un_guion_ilegible_no_tumba_el_contraste(caso, tmp_path):
    """El contraste ya está hecho: un guion roto se avisa, no se paga."""
    _, inp, _, _ = caso
    roto = str(tmp_path / "roto_guion.json")
    with open(roto, "w", encoding="utf-8") as fh:
        fh.write("{esto no es json")
    salida = _call(srv.formal_tests, inp, run_meg=False, guion_path=roto)
    assert "Contrastes formales" in salida and "Shin-Fuller" in salida
    assert "SIN registrar" in salida


def test_una_homonima_con_otra_huella_no_es_el_modelo(tmp_path):
    """Si el `.pre` se reescribió después de registrar la entrada, ya no es
    ese modelo (BUG-0175): colgarle los contrastes de otro sería peor que no
    registrarlos."""
    inp = str(tmp_path / "m01.inp")
    with open(inp[:-4] + ".pre", "w", encoding="utf-8") as fh:
        fh.write("contenido de hoy\n")
    g = Guion(series="X", analyst="", created="2026-12-03")
    g.entries = [
        _modelo(1, "m01", inp, pre_sha="0" * 64),     # huella de OTRO contenido
        _modelo(2, "viejo", inp),                     # sin huella: vale la ruta
    ]
    assert [e.name for e in entradas_del_modelo(g, inp)] == ["viejo"]


# ── 4. Los guiones anteriores a los campos se leen ───────────────────────

def _modelo(version, nombre, inp="", **k):
    return GuionEntry(version=version, name=nombre, inp_path=inp, timestamp="",
                      spec={}, stats=None, equation="", decision="",
                      rationale="", problems_found="", next_version="", **k)


def test_un_guion_antiguo_sin_los_campos_se_lee(tmp_path):
    d = _modelo(1, "m01").to_dict()
    del d["contrastes"], d["factorizacion"]       # como se escribía antes
    gp = str(tmp_path / "viejo_guion.json")
    with open(gp, "w", encoding="utf-8") as fh:
        json.dump({"series": "X", "analyst": "", "created": "2026-10-06",
                   "entries": [d]}, fh)
    e = load_guion(gp).entries[0]
    assert e.contrastes == [] and e.factorizacion == []
    # y un `null` de otro programa es «no consta», no un None que reviente
    d["contrastes"] = None
    assert GuionEntry.from_dict(d).contrastes == []


def test_un_guion_del_repositorio_escrito_antes_se_lee():
    gp = os.path.join(os.path.dirname(AQUI), "bugs", "BUG-0207-repro",
                      "ES_CPI_guion_aula.json")
    if not os.path.exists(gp):
        pytest.skip("el guion de BUG-0207 no está presente")
    g = load_guion(gp)
    assert g.entries and all(e.contrastes == [] for e in g.entries)


# ── 5. Guardar y leer ────────────────────────────────────────────────────

def test_los_campos_sobreviven_a_guardar_y_leer(caso, tmp_path):
    _, _, gp, _ = caso
    g = load_guion(gp)
    e = next(x for x in g.entries if x.name == "m01")
    assert e.contrastes
    copia = str(tmp_path / "copia_guion.json")
    save_guion(g, copia)
    g2 = load_guion(copia)
    e2 = next(x for x in g2.entries if x.name == "m01")
    assert e2.contrastes == e.contrastes
    assert e2.factorizacion == e.factorizacion
    # y otra vuelta no cambia nada: es un punto fijo
    save_guion(g2, copia)
    assert next(x for x in load_guion(copia).entries
                if x.name == "m01").contrastes == e.contrastes


def test_un_estadistico_no_finito_se_guarda_como_no_consta(tmp_path):
    """Un LR de −inf (un ajuste que falló, BUG-0232) no puede escribirse como
    `-Infinity`: no es JSON y revienta en quien lea el guion."""
    g = Guion(series="X", analyst="", created="2026-12-03")
    g.entries = [_modelo(1, "m01")]
    n = registra_resultados(g.entries, "contrastes", [
        {"contraste": "DCD sobrediferenciación", "hipotesis": "H₀: θ=1",
         "estadistico": float("-inf"), "critico": np.float64(1.94),
         "veredicto": "no calculable"}])
    assert n == 1
    gp = str(tmp_path / "g_guion.json")
    save_guion(g, gp)
    crudo = open(gp, encoding="utf-8").read()
    assert "Infinity" not in crudo and "NaN" not in crudo
    f = load_guion(gp).entries[0].contrastes[0]
    assert f["estadistico"] is None and f["critico"] == 1.94
    assert f["veredicto"] == "no calculable" and f["corrida"] == 1
    with pytest.raises(ValueError):
        registra_resultados(g.entries, "rationale", [{"x": 1}])


# ── La factorización del AR, por la misma vía ────────────────────────────

def test_ar_factorization_registra_sus_factores(caso):
    _, inp, gp, _ = caso
    salida = _call(srv.ar_factorization, inp, guion_path=gp)
    filas = _entrada(gp)["factorizacion"]
    assert filas and {f["corrida"] for f in filas} == {1}
    assert "`factorizacion`" in salida and "registrados en el guion" in salida
    for f in filas:
        assert f["tipo"] in ("real", "complejo") and "fecha" in f
        # el coeficiente registrado es el que se imprime
        assert f"a[1] = {f['a1']:12.5f}" in salida
        assert math.isfinite(f["modulo"])
        if f["tipo"] == "complejo":
            assert f"a[2] = {f['a2']:12.5f}" in salida
            assert f["periodo"] > 0 and 0 < f["amortiguamiento"]
    # un AR(2): o dos factores reales o un par complejo
    assert sum(2 if f["tipo"] == "complejo" else 1 for f in filas) == 2
    # y repetir añade
    _call(srv.ar_factorization, inp, guion_path=gp)
    otra = _entrada(gp)["factorizacion"]
    assert otra[:len(filas)] == filas and len(otra) == 2 * len(filas)
    assert {f["corrida"] for f in otra[len(filas):]} == {2}
    # los contrastes no se han tocado
    assert _entrada(gp)["contrastes"]
