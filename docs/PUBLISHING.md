# Publicación de la suite ATSW en PyPI

**Reescrito el 2026-09-02.** La versión anterior describía subidas manuales con
`twine`, y **el procedimiento real es por CI desde hace tiempo**: cada paquete
tiene su workflow, se dispara con una etiqueta, y publica con *trusted
publishing* (OIDC) sin credenciales en ninguna máquina.

Se detectó al preparar art-tseries 0.1.12: el documento llevó a subir a TestPyPI
a mano, que no es dañino pero **no valida el camino real** — se salta el smoke
test que el workflow hace antes de publicar.

---

## 0. El mapa

| paquete | repositorio | workflow | etiqueta que dispara | notas |
|---|---|---|---|---|
| **fue** | `atws/fue/fue` | `.github/workflows/wheels.yml` | `v*` | extensión C → **cibuildwheel**, ruedas por plataforma |
| **pyfug** | `atws/fug/pyfug` | `.github/workflows/publish.yml` | `v*` | puro Python; **activo sólo desde el 2026-09-25** (ver abajo) |
| **drvarma** | `drvarma_source/drvarma` | `.github/workflows/publish.yml` | `v*` | verosimilitud exacta compilada → ruedas por plataforma (con GSL) |
| **drvec** | `drvec-python` | `.github/workflows/publish.yml` | `v*` | **desde atsw 2.1.0**; el C (sólo para los bootstraps) va en las ruedas de plataforma, y hay rueda pura de reserva |
| **art-tseries** | `ART/art-python` | `.github/workflows/publish-art.yml` | `art-v*` | **con smoke test** antes de publicar |
| **drtran** | `drtran-python` | `.github/workflows/publish.yml` | `v*` | puro Python, sobre fue y drvarma; servidor `mtram` |
| **sima-tseries** | `sima-python` | `.github/workflows/publish-sima.yml` | `sima-v*` | puro Python, sobre drvarma y drvec; servidor `sima` (su `docs/PUBLISHING.md`) |
| **janus-tseries** | `janus-python` | `.github/workflows/publish.yml` | `v*` | **desde atsw 2.2.0**; puro Python, sin dependencias de la suite: lee los ficheros que escriben los motores; servidor `janus` (su `docs/PUBLISHING.md`) |
| **atsw** | `ART/art-python` (`atsw-suite/`) | `.github/workflows/publish-atsw.yml` | `atsw-v*` | meta-paquete |

**janus, el último en entrar (atsw 2.2.0).** Como drvec en su día, su primera
publicación pide en PyPI un *trusted publisher* **pendiente** (proyecto
`janus-tseries`, propietario `davidesg`, repositorio `janus-python`, workflow
`publish.yml`, entorno `pypi`) y en el repositorio un entorno `pypi`.

**drvec, el anterior.** Su primera publicación necesita en PyPI un
*trusted publisher* **pendiente**, porque el proyecto aún no existe: en
<https://pypi.org/manage/account/publishing/>, *Add a new pending publisher*,
GitHub, proyecto `drvec`, propietario `davidesg`, repositorio `drvec-python`,
workflow `publish.yml`, entorno `pypi`. Y en el repositorio, *Settings →
Environments → New environment*, uno llamado `pypi`. Sin los dos, el job que
publica falla al pedir el token OIDC.

**pyfug: su workflow no funcionó hasta el 2026-09-25.** Estaba en el repo desde
julio, pero GitHub nunca lo registró (la lista de workflows sólo tenía
«Dependency Graph», y `gh workflow run` daba 404): la 2.0.0 se subió a mano, y
pyfug no tenía ningún tag. Se registró tocando el fichero. Si un workflow no
aparece en `gh workflow list`, ése es el remedio. Publicar por él exige un
*trusted publisher* en PyPI para `davidesg/pyfug`, workflow `publish.yml`,
entorno `pypi`.

**Orden de publicación** (respeta dependencias):

```
fue → pyfug → drvarma → drvec → art-tseries → drtran → sima-tseries → janus-tseries → atsw
```

drvarma pide fue; drvec, fue y drvarma; art, fue y pyfug; drtran, fue y
drvarma; sima-tseries, fue, pyfug, drvarma y drvec (y art con `[raw]`); janus-tseries no pide ninguno (su
extra `sheets`, fue y pyfug). Cada
paquete se etiqueta cuando los que pide ya están en PyPI: el smoke test de su
workflow instala desde PyPI, y fallaría. Sólo hace falta el paquete que
cambia; los demás se quedan donde están.

## 1. Validar SIN publicar — `workflow_dispatch`

Los nueve workflows tienen `workflow_dispatch`, y el job que publica está
condicionado a la etiqueta:

```yaml
if: startsWith(github.ref, 'refs/tags/art-v')
```

Así que **lanzarlo a mano construye y valida, y no publica nada**. Es la
comprobación previa correcta:

```bash
gh workflow run publish-art.yml --ref <rama>
gh run watch                     # o: gh run list --workflow=publish-art.yml
```

Qué comprueba el job `build` de art-tseries, y por qué importa:

* construye sdist y rueda;
* **instala la rueda recién construida en un entorno limpio**, la importa, y
  levanta el servidor MCP comprobando que expone ≥ 30 herramientas.

Ese paso no existía. Su ausencia es exactamente cómo se publicó 0.1.3 rota:
declaraba `mcp>=1.0` sin cota, `mcp 2.0.0` quitó `mcp.server.fastmcp`, y
`art-mcp` no podía importarse en un entorno limpio. `python -m build` no lo
habría cazado, porque **el empaquetado estaba bien; lo que fallaba era la
resolución**.

## 2. Publicar — etiqueta y empujón

```bash
git tag art-v0.1.12
git push origin art-v0.1.12
```

El workflow construye, hace el smoke test, y sólo entonces publica con OIDC. Si
el smoke test falla, la publicación **se detiene**, que es lo correcto: mejor una
versión bloqueada que una publicada que nadie puede instalar.

Para fue, pyfug, drvarma, drvec, drtran y janus la etiqueta es `v*` (cada uno es el
único paquete de su repositorio); para sima, `sima-v*`; para `atsw`, `atsw-v*`.

## 3. TestPyPI: cuándo sí y cuándo no

TestPyPI sigue sirviendo para probar **la resolución de dependencias desde cero**
en una máquina limpia, que el smoke test del CI no cubre del todo:

```bash
python -m twine upload --repository testpypi dist/*
pip install -i https://test.pypi.org/simple/ \
            --extra-index-url https://pypi.org/simple/ art-tseries==X.Y.Z
```

El `--extra-index-url` no es opcional: TestPyPI **no tiene las versiones actuales
de las dependencias** —a 2026-09-02 tiene `fue` hasta 0.1.4 mientras art-tseries
exige `>=0.1.10`—, así que sin él la instalación falla por una razón que no tiene
que ver con el paquete que se prueba.

Y una advertencia que cuesta cara: **una versión subida a TestPyPI no se puede
reemplazar**. Si se sube 0.1.12 y luego hay que corregir algo, ese número queda
quemado allí. Por eso la validación normal es el `workflow_dispatch`, y TestPyPI
se reserva para cuando de verdad se quiere probar la instalación.

## 4. El meta-paquete `atsw`

`atsw-suite/pyproject.toml` **fija las versiones mínimas** de los paquetes de la
suite. Publicar una versión nueva de `art-tseries` no obliga a tocar `atsw`, pero
si se quiere que la suite arrastre los arreglos hay que:

1. subir el pin (`art-tseries>=X.Y.Z`),
2. versionar `atsw`,
3. lanzar el *Preflight atsw* (`preflight-atsw.yml`) con `origen = repos`: construye
   desde las cabezas de los repos las ruedas de los motores compilados (fue,
   drvarma y drvec) y las puras, instala atsw en limpio en cada sistema y Python,
   y corre `atsw-check --ci --no-use` (el paquete atsw, `atsw.check`; antes
   `atsw-suite/preflight/pruebas.py`),
4. etiquetar `atsw-v*`,
5. repetir el preflight con `origen = pypi` y `suites` marcado: es la prueba de
   lo publicado, y con `suites` corre además las ocho suites completas en
   macOS (arm64 e Intel) y Windows contra lo que pip instaló (1-2 h). Un job
   que GitHub cancela sin llegar a correrlo («not acquired by Runner… capacity
   constraints», falta de Macs) no es un fallo: se relanza con
   `gh run rerun <id> --failed` hasta que corra,
6. y la prueba en distribuciones Linux, en esta máquina, con podman:
   `atsw-suite/preflight/distros.sh X.Y.Z`. Instala atsw de PyPI en diez
   imágenes —glibc de 2.28 (AlmaLinux 8) a la última (Arch), y musl
   (Alpine)— con el Python de cada una, y corre el mismo `atsw-check --ci --no-use`. Cubre
   lo que GitHub no tiene: libc antiguas y los Python que trae cada
   distribución. Así salieron BUG-0254 de art y BUG-0009 de sima con atsw
   2.1.0.

Los motores compilados son tres desde atsw 2.1.0. drvec se pide explícito
aunque sima-tseries ya lo arrastre, como fue y drvarma: es un motor con su
propia rueda binaria, y la cota del paraguas es la que dice qué motor trae la
suite.

Los comentarios de ese `pyproject` explican por qué cada cota mínima es la que
es. **No las subas sin leerlos**: varias no son mantenimiento sino la frontera de
un fallo concreto.

## 5. Probar en un entorno limpio — con las suites, no sólo con el smoke test

**Añadido el 2026-09-25**, tras encontrar así BUG-0191: la 0.2.1 publicada tenía
rotas tres herramientas en toda instalación limpia (faltaba jinja2), y ni la
suite ni el smoke test del CI podían verlo, porque en el entorno de desarrollo
todo estaba instalado por otra vía.

Y hay una segunda razón: **el entorno de desarrollo envejece**. El 2026-09-25
tenía numpy 1.26 y pandas 2.1; un `pip install` limpio trajo numpy 2.5 y pandas
3.0, y sólo así salieron los tests de fue que no funcionaban con numpy 2.

```bash
D=/ruta/de/pruebas
python -m build --outdir $D/dist                 # en pyfug, fue y art (art: antes
                                                 # tools/sync_material.py)
python -m venv $D/env
$D/env/bin/pip install $D/dist/*.whl pytest
# las suites CONTRA LO INSTALADO — y comprobando que es lo instalado lo que se
# importa (un test canario que mire `art.__file__`, `fue.__file__`…):
cd art-python && $D/env/bin/python -m pytest tests     # art: `-m`, sus tests
                                                       # importan `tests._texto`
cd fue/fue    && $D/env/bin/pytest --import-mode=importlib tests
cp -r fug/pyfug/tests $D/t && cd $D && env/bin/pytest t   # pyfug mete la raíz
                                                          # del repo en sys.path
```

Lo que falle aquí y no en desarrollo es exactamente lo que verá un usuario.

## Checklist previo a cada publicación

- [ ] Versión subida en `pyproject` (y en `__version__` donde aplique).
- [ ] Entrada de `CHANGELOG.md` escrita, con la fecha del día.
- [ ] `dependencies` correctas y mínimas, con su porqué comentado.
- [ ] Suite completa en verde.
- [ ] **Las ruedas instaladas en un entorno limpio, y las suites en verde contra
      ellas** (§5).
- [ ] `python -m build` sin avisos; `twine check dist/*` OK.
- [ ] **Ninguna ruta personal en el sdist**: `tar xzf` y `grep -r /home/`.
- [ ] `bugs/` NO viaja (lo garantiza `prune bugs` en `MANIFEST.in`; compruébalo
      construyendo, no leyendo).
- [ ] `workflow_dispatch` del workflow correspondiente, en verde.
- [ ] Y sólo entonces, la etiqueta.
- [ ] Para `atsw`, después de su etiqueta: el preflight con `origen = pypi` y
      `suites`, y `distros.sh` (§4, pasos 5 y 6).
