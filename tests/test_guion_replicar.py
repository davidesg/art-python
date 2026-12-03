"""`guion_replicar`: la evidencia de un guion se RECUPERA estimando otra vez.

Desde que `formal_tests` y `ar_factorization` registran sus cifras en la
entrada del modelo, un guion nuevo las tiene — de los modelos sobre los que
alguien las corrió. Los guiones escritos antes sólo tienen prosa («d=1
confirmado por Shin-Fuller y DCD»), y en los nuevos faltan las de los modelos
que nadie contrastó. Pero el guion guarda la ruta de cada modelo y la huella
de su `.pre`: documentar es el fundamento de la replicabilidad, así que lo que
falta se puede volver a calcular.

REPLICAR ES VOLVER A ESTIMAR DESDE DONDE SE EMPEZÓ: desde el `.inp` de la
entrada, con sus valores iniciales, y no desde el `.pre`. El `.pre` es el
óptimo —arrancando en él la búsqueda puede no iterar y la matriz de varianzas
no ser la adecuada— y aquí hace de TESTIGO: sus parámetros son lo que la
reestimación tiene que volver a dar.

Lo que se comprueba:

  1. dos modelos y un nodo: los dos replicados desde su `.inp`, contrastes y
     factorización en los dos, el nodo intacto, el guion guardado y legible;
     y los `.inp`, `.pre` y `.out` del análisis, sin tocar (bytes y fechas);
  2. un `.inp` cuyas semillas no son el óptimo del `.pre` llega al óptimo
     registrado;
  3. sin `.inp` —o con uno que ya no es el de la entrada— se parte del `.pre`
     registrado, y la línea lo dice;
  4. un `.pre` reescrito (otra huella) o ausente deja de ser testigo: con el
     `.inp` se replica contra ℓ y σ̂ₐ, avisando; sin `.inp` tampoco, la entrada
     NO es replicable y no recibe nada. El otro modelo se hace igual;
  5. una ℓ registrada, o unos parámetros, que la reestimación no da es MOVIDO
     y tampoco recibe nada: los contrastes serían los de otro modelo;
  6. repetir AÑADE otra corrida y no pierde la primera;
  7. `versiones=[n]` limita el trabajo a esa entrada.
"""
import json
import os
import shutil
import warnings

import numpy as np
import pytest

fue = pytest.importorskip("fue")

import art.mcp_server as srv  # noqa: E402
from art.guion import load_guion, sha_del_fichero  # noqa: E402
from art.pipeline import _RESCALE_FACTOR, _write_inp, estimar  # noqa: E402


def _fn(tool):
    return getattr(tool, "fn", tool)


def _txt(out):
    return "\n".join(x if isinstance(x, str) else getattr(x, "text", "")
                     for x in out)


def _call(tool, *a, **k):
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        return _txt(_fn(tool)(*a, **k))


def _entradas(gp):
    return json.load(open(gp, encoding="utf-8"))["entries"]


def _entrada(gp, nombre):
    return next(e for e in _entradas(gp) if e["name"] == nombre)


def _linea(salida, nombre):
    """La línea de la tabla de ese modelo."""
    return next(l for l in salida.splitlines()
                if l.startswith("| v") and f"| {nombre} |" in l)


@pytest.fixture(scope="module")
def molde(tmp_path_factory):
    """Un guion con un NODO de decisión y DOS modelos estimados de la misma
    serie —`m01`, AR(2) en d=1, y `m02`, AR(1)—, sobre los que NADIE ha
    corrido los contrastes: es el guion que hay que completar.

    Se construye una vez; cada prueba trabaja sobre su copia (`caso`).
    """
    d = tmp_path_factory.mktemp("molde")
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
    _call(srv.guion_node, gp, nodo="d", decidido="d=1",
          razon="la serie en d=0 no revierte a la media")
    _call(srv.confirm_and_estimate, base, str(d / "m01.inp"), lam=0, d=1, D=0,
          p=2, q=0, guion_path=gp, guion_name="m01")
    _call(srv.confirm_and_estimate, base, str(d / "m02.inp"), lam=0, d=1, D=0,
          p=1, q=0, guion_path=gp, guion_name="m02")
    es = _entradas(gp)
    assert [e["name"] for e in es if e["kind"] == "model"] == ["m01", "m02"]
    assert any(e["kind"] == "node" for e in es)
    assert all(e["contrastes"] == [] and e["factorizacion"] == [] for e in es)
    return d


@pytest.fixture
def caso(molde, tmp_path):
    """Una copia del molde. El guion VIAJA con sus ficheros a otra carpeta,
    que es además como llega un guion antiguo: sus rutas apuntan al sitio
    donde se escribió y la evidencia está a su lado."""
    d = tmp_path / "caso"
    shutil.copytree(molde, d)
    gp = str(d / "IPCX_guion.json")
    # las rutas, a la copia: lo que se toque aquí no puede tocar el molde
    crudo = json.load(open(gp, encoding="utf-8"))
    for e in crudo["entries"]:
        for campo in ("inp_path", "out_path"):
            if e.get(campo):
                e[campo] = os.path.basename(e[campo])
    with open(gp, "w", encoding="utf-8") as fh:
        json.dump(crudo, fh, ensure_ascii=False, indent=2)
    return d, gp


# ── 1. Dos modelos y un nodo ─────────────────────────────────────────────

def test_replica_los_dos_modelos_y_deja_el_nodo_como_estaba(caso):
    d, gp = caso
    nodo_antes = next(e for e in _entradas(gp) if e["kind"] == "node")
    salida = _call(srv.guion_replicar, gp)
    for nombre in ("m01", "m02"):
        e = _entrada(gp, nombre)
        assert "REPLICADO | .inp |" in _linea(salida, nombre)
        assert "óptimo" not in _linea(salida, nombre)
        nombres = [f["contraste"] for f in e["contrastes"]]
        assert "Shin-Fuller" in nombres
        assert "DCD sobrediferenciación" in nombres
        assert "MEG" not in nombres              # run_meg=False por defecto
        assert e["factorizacion"], f"{nombre} tiene AR y no se factorizó"
        for f in e["contrastes"] + e["factorizacion"]:
            assert f["corrida"] == 1 and f["fecha"] and f["instrumento"]
            assert f["origen"] == "guion_replicar" and f["partida"] == "inp"
        # la ℓ registrada y la de ahora, las dos, en la línea del modelo
        assert f"{e['stats']['loglik']:.4f}" in _linea(salida, nombre)
        assert (f"{len(e['contrastes'])} (corrida 1)"
                in _linea(salida, nombre))
    # un AR(2) son dos raíces; un AR(1), una
    assert sum(2 if f["tipo"] == "complejo" else 1
               for f in _entrada(gp, "m01")["factorizacion"]) == 2
    assert len(_entrada(gp, "m02")["factorizacion"]) == 1
    # el nodo no es un modelo: ni se replica ni se toca
    nodo = next(e for e in _entradas(gp) if e["kind"] == "node")
    assert nodo == nodo_antes
    assert "2 replicado(s), 0 movido(s), 0 no replicable(s)" in salida
    assert "guion guardado" in salida
    assert "**No recuperado:** nada" in salida
    # y el guion se vuelve a leer, con lo añadido
    g = load_guion(gp)
    assert [bool(e.contrastes) for e in g.entries if not e.is_node] == [True, True]


def test_lo_registrado_es_lo_que_registran_las_herramientas(caso):
    """Mismas funciones, mismas cifras: lo que deja la réplica en `m01` es lo
    que dejan `formal_tests` y `ar_factorization` llamadas a mano."""
    d, gp = caso
    _call(srv.guion_replicar, gp, versiones=[_entrada(gp, "m01")["version"]])
    e1 = _entrada(gp, "m01")
    inp = str(d / "m01.inp")
    _call(srv.formal_tests, inp, run_meg=False, guion_path=gp)
    _call(srv.ar_factorization, inp, guion_path=gp)
    e2 = _entrada(gp, "m01")
    propios = ("fecha", "corrida", "origen", "partida")
    limpia = lambda fs, c: [{k: v for k, v in f.items() if k not in propios}
                            for f in fs if f["corrida"] == c]
    for campo in ("contrastes", "factorizacion"):
        assert limpia(e2[campo], 1) == limpia(e1[campo], 1)
        assert limpia(e2[campo], 2) == limpia(e2[campo], 1)


def _terna(d):
    """Bytes y fecha de cada fichero del análisis que hay en la carpeta."""
    return {f: (open(os.path.join(d, f), "rb").read(),
                os.stat(os.path.join(d, f)).st_mtime_ns)
            for f in sorted(os.listdir(d))
            if f.endswith((".inp", ".pre", ".out"))}


def test_replicar_no_reescribe_los_ficheros_del_analisis(caso):
    """Se estima en memoria. Un `.pre` reescrito por la réplica dejaría de ser
    el registrado —otra huella— y la segunda réplica ya no lo reconocería."""
    d, gp = caso
    antes = _terna(d)
    assert {"m01.inp", "m01.pre", "m01.out", "m02.pre", "m02.out"} <= set(antes)
    salida = _call(srv.guion_replicar, gp, run_meg=True)
    assert "2 replicado(s)" in salida and ", con MEG" in salida
    assert "MEG" in [f["contraste"] for f in _entrada(gp, "m01")["contrastes"]]
    assert _terna(d) == antes, "la réplica ha tocado un .inp, .pre o .out"
    for nombre in ("m01", "m02"):
        assert (sha_del_fichero(str(d / f"{nombre}.pre"))
                == _entrada(gp, nombre)["pre_sha"])


# ── 2. Desde las semillas se llega al óptimo registrado ──────────────────

def test_un_inp_que_no_parte_del_optimo_llega_al_optimo_registrado(caso):
    """El `.inp` lleva las SEMILLAS y el `.pre` el óptimo: no son el mismo
    punto. La réplica parte del primero y tiene que acabar en el segundo."""
    import fue.cast_us as cu
    d, gp = caso
    semillas = np.array(cu._build_initial_x(fue.load(str(d / "m01.inp"))[1]))
    optimo, nombres = srv._parametros_del_pre(str(d / "m01.pre"))
    assert len(nombres) == len(optimo) == len(semillas)
    assert np.max(np.abs(semillas - np.array(optimo))) > 0.01, \
        "el .inp ya está en el óptimo: la prueba no probaría nada"
    v1 = _entrada(gp, "m01")["version"]
    salida = _call(srv.guion_replicar, gp, versiones=[v1])
    assert "REPLICADO | .inp |" in _linea(salida, "m01")
    assert "sin cotejar" not in _linea(salida, "m01")   # los parámetros, sí
    # y es cierto: estimando desde el .inp, cada parámetro cae en el del .pre
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        _, m = estimar(str(d / "m01.inp"))
    assert m._result.niter > 0                   # se ha buscado, no se partió de él
    assert np.max(np.abs(np.array(m.params) - np.array(optimo))) < 1e-4
    ok, difs, cotejado = srv._coteja_replica(
        load_guion(gp).entries[1].stats, m, str(d / "m01.pre"))
    assert ok and not difs
    assert cotejado == ["ℓ", "σ̂ₐ", "n", "parámetros"]


# ── 3. Sin `.inp` se parte del `.pre`, y se dice ─────────────────────────

def test_sin_inp_se_parte_del_pre_y_la_linea_lo_dice(caso):
    d, gp = caso
    os.remove(str(d / "m01.inp"))
    salida = _call(srv.guion_replicar, gp)
    linea = _linea(salida, "m01")
    assert "REPLICADO | .pre |" in linea
    assert "no está en disco" in linea and srv.NOTA_DESDE_EL_OPTIMO in linea
    assert ("desde el óptimo (.pre): los errores típicos son los de una "
            "corrida que parte del óptimo") in linea
    e1 = _entrada(gp, "m01")
    assert e1["contrastes"] and e1["factorizacion"]
    assert {f["partida"] for f in e1["contrastes"] + e1["factorizacion"]} == {"pre"}
    # el otro, desde su .inp y sin la advertencia
    assert "REPLICADO | .inp |" in _linea(salida, "m02")
    assert "óptimo" not in _linea(salida, "m02")
    assert {f["partida"] for f in _entrada(gp, "m02")["contrastes"]} == {"inp"}
    assert "2 replicado(s) (1 desde el óptimo)" in salida


def test_un_inp_que_ya_no_es_el_de_la_entrada_no_se_usa(caso):
    """El `.inp` de m01 se pisa con el de m02 —otro orden AR—: estimarlo
    daría OTRO modelo. Se reconoce por la especificación y se parte del `.pre`."""
    d, gp = caso
    shutil.copy(str(d / "m02.inp"), str(d / "m01.inp"))
    salida = _call(srv.guion_replicar, gp)
    linea = _linea(salida, "m01")
    assert "REPLICADO | .pre |" in linea
    assert "ya no es el de la entrada" in linea and "difiere en" in linea
    assert srv.NOTA_DESDE_EL_OPTIMO in linea
    assert {f["partida"] for f in _entrada(gp, "m01")["contrastes"]} == {"pre"}
    # la ℓ de ahora es la de m01, no la del .inp intruso
    assert f"{_entrada(gp, 'm01')['stats']['loglik']:.4f}" in linea.split("|")[6]


# ── 4. Un `.pre` reescrito o ausente deja de ser testigo ─────────────────

def test_un_pre_reescrito_no_sirve_de_testigo_ni_de_partida(caso):
    d, gp = caso
    # m02.pre se pisa con el contenido de OTRO modelo: fichero válido, otra
    # huella. Es el caso peligroso — se podría estimar, y sería otro modelo.
    shutil.copy(str(d / "m01.pre"), str(d / "m02.pre"))
    assert sha_del_fichero(str(d / "m02.pre")) != _entrada(gp, "m02")["pre_sha"]
    # CON su .inp: se replica contra ℓ y σ̂ₐ, y se avisa de lo que no se cotejó
    salida = _call(srv.guion_replicar, gp)
    linea = _linea(salida, "m02")
    assert "REPLICADO | .inp |" in linea
    assert "parámetros sin cotejar" in linea and "huella no cuadra" in linea
    assert _entrada(gp, "m02")["contrastes"]
    # SIN su .inp: no queda de dónde partir
    os.remove(str(d / "m02.inp"))
    antes = _entrada(gp, "m02")
    salida = _call(srv.guion_replicar, gp)
    linea = _linea(salida, "m02")
    assert "NO REPLICABLE | — |" in linea
    assert "huella no cuadra" in linea and "`.inp` no está" in linea
    assert _entrada(gp, "m02") == antes          # nada nuevo en su entrada
    assert "REPLICADO" in _linea(salida, "m01")  # y el otro se hace igual
    assert "(corrida 2)" in _linea(salida, "m01")
    assert "1 replicado(s), 0 movido(s), 1 no replicable(s)" in salida
    no = next(l for l in salida.splitlines() if l.startswith("**No recuperado"))
    assert "«m02»" in no and "«m01»" not in no


def test_un_pre_que_falta_no_impide_replicar_desde_el_inp(caso):
    d, gp = caso
    os.remove(str(d / "m01.pre"))
    salida = _call(srv.guion_replicar, gp)
    linea = _linea(salida, "m01")
    assert "REPLICADO | .inp |" in linea
    assert "parámetros sin cotejar" in linea and "`.pre` no está" in linea
    assert _entrada(gp, "m01")["contrastes"]
    assert "sin cotejar" not in _linea(salida, "m02")


def test_sin_inp_y_sin_pre_no_es_replicable_y_el_otro_si(caso):
    d, gp = caso
    os.remove(str(d / "m01.inp"))
    os.remove(str(d / "m01.pre"))
    salida = _call(srv.guion_replicar, gp)
    linea = _linea(salida, "m01")
    assert "NO REPLICABLE" in linea
    assert "`.inp` no está en disco" in linea and "`.pre` no está en disco" in linea
    e1 = _entrada(gp, "m01")
    assert e1["contrastes"] == [] and e1["factorizacion"] == []
    assert "REPLICADO" in _linea(salida, "m02")
    assert _entrada(gp, "m02")["contrastes"]
    no = next(l for l in salida.splitlines() if l.startswith("**No recuperado"))
    assert "«m01»" in no and "no está en disco" in no


def test_si_nada_se_replica_el_guion_no_se_toca(caso):
    d, gp = caso
    for f in ("m01.inp", "m01.pre", "m02.inp", "m02.pre"):
        os.remove(str(d / f))
    antes = open(gp, encoding="utf-8").read()
    salida = _call(srv.guion_replicar, gp)
    assert "0 replicado(s), 0 movido(s), 2 no replicable(s)" in salida
    assert "el guion no se ha tocado" in salida
    assert open(gp, encoding="utf-8").read() == antes


# ── 5. Lo que no cuadra con el registro: MOVIDO ──────────────────────────

def test_una_verosimilitud_que_no_cuadra_es_movido_y_no_registra(caso):
    d, gp = caso
    crudo = json.load(open(gp, encoding="utf-8"))
    e = next(x for x in crudo["entries"] if x["name"] == "m01")
    buena = e["stats"]["loglik"]
    e["stats"]["loglik"] = buena + 1.0           # lo que dice el registro
    with open(gp, "w", encoding="utf-8") as fh:
        json.dump(crudo, fh, ensure_ascii=False, indent=2)
    salida = _call(srv.guion_replicar, gp)
    linea = _linea(salida, "m01")
    assert "MOVIDO" in linea
    # las dos cifras: la registrada y la de la reestimación
    assert f"{buena + 1.0:.4f}" in linea and f"{buena:.4f}" in linea
    e1 = _entrada(gp, "m01")
    assert e1["contrastes"] == [] and e1["factorizacion"] == []
    assert e1["stats"]["loglik"] == buena + 1.0  # el registro no se corrige
    assert "REPLICADO" in _linea(salida, "m02")
    assert "1 replicado(s), 1 movido(s), 0 no replicable(s)" in salida
    no = next(l for l in salida.splitlines() if l.startswith("**No recuperado"))
    assert "«m01»" in no and "ℓ" in no


def test_unos_parametros_que_no_son_los_del_pre_es_movido(caso, tmp_path):
    """La ℓ puede cuadrar y el óptimo ser otro. El testigo son los parámetros
    del `.pre`: se dice CUÁLES se movieron, con las dos cifras."""
    d, gp = caso
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        _, m = estimar(str(d / "m01.inp"))
    st = load_guion(gp).entries[1].stats
    pre = str(d / "m01.pre")
    optimo, nombres = srv._parametros_del_pre(pre)
    # un `.pre` igual salvo el último coeficiente AR, desplazado 0.01
    viejo = f"{optimo[-1]:.4f}"
    texto = open(pre, encoding="utf-8").read()
    assert texto.count(viejo) == 1
    otro = str(tmp_path / "otro.pre")
    with open(otro, "w", encoding="utf-8") as fh:
        fh.write(texto.replace(viejo, f"{optimo[-1] + 0.01:.4f}"))
    ok, difs, _ = srv._coteja_replica(st, m, otro)
    assert not ok and len(difs) == 1
    assert difs[0].startswith("parámetros: " + nombres[-1])
    assert f"{optimo[-1] + 0.01:.4f} → {optimo[-1]:.4f}" in difs[0]
    # y con otro número de parámetros no hay nada que emparejar
    ok, difs, _ = srv._coteja_replica(st, m, str(d / "m02.pre"))
    assert not ok and any(x.startswith("nº de parámetros") for x in difs)


def test_un_guion_sin_huella_coteja_con_el_pre_que_hay(caso):
    """Guiones anteriores a `pre_sha`: el `.pre` vale por su ruta, y entonces
    el cotejo de parámetros es lo que impide dar por bueno uno que no lo es."""
    d, gp = caso
    crudo = json.load(open(gp, encoding="utf-8"))
    for e in crudo["entries"]:
        e["pre_sha"] = ""
    with open(gp, "w", encoding="utf-8") as fh:
        json.dump(crudo, fh, ensure_ascii=False, indent=2)
    shutil.copy(str(d / "m01.pre"), str(d / "m02.pre"))   # el de otro modelo
    salida = _call(srv.guion_replicar, gp)
    assert "REPLICADO | .inp |" in _linea(salida, "m01")
    assert "sin huella" in _linea(salida, "m01")
    assert "MOVIDO" in _linea(salida, "m02")
    assert "nº de parámetros" in _linea(salida, "m02")
    assert _entrada(gp, "m02")["contrastes"] == []


def test_la_tolerancia_es_relativa_y_es_la_declarada(caso):
    """Dentro de 1e-4 relativo es el mismo modelo; fuera, no. Y la n tiene
    que ser idéntica: otra muestra es otra ℓ (BUG-0177)."""
    d, gp = caso
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        _, m = estimar(str(d / "m01.inp"))
    st = load_guion(gp).entries[1].stats
    assert srv.TOL_REPLICA_LOGLIK == 1e-4 and srv.TOL_REPLICA_PARAM == 1e-4
    assert srv._coteja_replica(st, m)[0]
    ll = st.loglik
    st.loglik = ll * (1 + 0.5e-4)
    assert srv._coteja_replica(st, m)[0]
    st.loglik = ll * (1 + 2e-4)
    assert not srv._coteja_replica(st, m)[0]
    st.loglik = ll
    st.nobs = st.nobs + 1
    ok, difs, _ = srv._coteja_replica(st, m)
    assert not ok and difs[0].startswith("n ")


# ── 6. Repetir AÑADE ─────────────────────────────────────────────────────

def test_la_segunda_llamada_anade_otra_corrida_y_no_pierde_nada(caso):
    d, gp = caso
    _call(srv.guion_replicar, gp)
    primera = {n: _entrada(gp, n) for n in ("m01", "m02")}
    salida = _call(srv.guion_replicar, gp)
    assert "(corrida 2)" in _linea(salida, "m01")
    for nombre, antes in primera.items():
        ahora = _entrada(gp, nombre)
        for campo in ("contrastes", "factorizacion"):
            k = len(antes[campo])
            assert ahora[campo][:k] == antes[campo], "la primera ha cambiado"
            assert len(ahora[campo]) == 2 * k
            assert {f["corrida"] for f in ahora[campo][k:]} == {2}
        # y lo demás de la entrada sigue igual
        resto = lambda e: {k: v for k, v in e.items()
                           if k not in ("contrastes", "factorizacion")}
        assert resto(ahora) == resto(antes)
    assert len(_entradas(gp)) == 3               # ni una entrada más


# ── 7. `versiones` limita el trabajo ─────────────────────────────────────

def test_versiones_limita_el_trabajo_a_esa_entrada(caso):
    d, gp = caso
    v2 = _entrada(gp, "m02")["version"]
    salida = _call(srv.guion_replicar, gp, versiones=[v2])
    assert "REPLICADO" in _linea(salida, "m02")
    assert "| m01 |" not in salida
    assert _entrada(gp, "m02")["contrastes"]
    e1 = _entrada(gp, "m01")
    assert e1["contrastes"] == [] and e1["factorizacion"] == []
    assert "1 replicado(s)" in salida


def test_pedir_un_nodo_o_una_version_que_no_existe_se_dice(caso):
    d, gp = caso
    nodo = next(e for e in _entradas(gp) if e["kind"] == "node")["version"]
    v1 = _entrada(gp, "m01")["version"]
    salida = _call(srv.guion_replicar, gp, versiones=[v1, nodo, 99])
    assert "REPLICADO" in _linea(salida, "m01")
    no = next(l for l in salida.splitlines() if l.startswith("**No recuperado"))
    assert f"v{nodo} (es un nodo de decisión" in no
    assert "v99 (no existe" in no


def test_solo_adoptados_deja_fuera_lo_que_no_se_adopto(caso):
    d, gp = caso
    v2 = _entrada(gp, "m02")["version"]
    _call(srv.guion_adopt, gp, v2, why="más parsimonioso")
    salida = _call(srv.guion_replicar, gp, solo_adoptados=True)
    assert "REPLICADO" in _linea(salida, "m02") and "| m01 |" not in salida
    assert _entrada(gp, "m01")["contrastes"] == []


# ── Lo que no aplica se calla ────────────────────────────────────────────

def test_un_modelo_sin_ar_se_replica_y_no_tiene_factorizacion(tmp_path):
    rng = np.random.default_rng(11)
    y = np.exp(np.log(50) + np.cumsum(rng.standard_normal(120) * 0.01))
    ts = fue.TimeSeries(y.tolist(), freq=12, start=(2010, 1), name="PASEO")
    base = str(tmp_path / "PASEO.inp")
    _write_inp(ts, fue.Model(ts, d=1, boxlam=0.0, refactor=_RESCALE_FACTOR), base)
    gp = str(tmp_path / "PASEO_guion.json")
    _call(srv.confirm_and_estimate, base, str(tmp_path / "ma1.inp"), lam=0,
          d=1, D=0, p=0, q=1, guion_path=gp, guion_name="ma1")
    salida = _call(srv.guion_replicar, gp)
    linea = _linea(salida, "ma1")
    assert "REPLICADO" in linea
    e = _entrada(gp, "ma1")
    assert e["factorizacion"] == []              # sin AR no hay qué factorizar
    assert linea.split("|")[8].strip() == "—"    # y la tabla no inventa nada
    assert "**No recuperado:** nada" in salida   # no aplicar no es perder


def test_un_guion_que_no_existe_se_dice(tmp_path):
    salida = _call(srv.guion_replicar, str(tmp_path / "no_hay_guion.json"))
    assert "No hay guion" in salida
    assert [f for f in os.listdir(tmp_path) if f.endswith(".json")] == []
