# Estudio: `atsw-validate`, la prueba completa para JOSS

*22-dic-2026. Estudio previo a escribir código; las cifras están medidas en
esta fecha con la suite de PyPI (atsw 2.2.1: fue 0.1.23, drvarma 0.4.0,
drtran 0.2.9, drvec 0.1.3, sima 0.2.6), statsmodels 0.15.0 y R 4.3.3.*

## 1. Qué es y en qué se distingue de `atsw-check`

| | `atsw-check` (ya fusionado, art-python #53) | `atsw-validate` (este estudio) |
|---|---|---|
| Pregunta | ¿funciona mi instalación? | ¿son correctos los números? |
| Contra qué | resultados de referencia de la propia suite | oráculos externos y artículos publicados |
| Dependencias | ninguna extra | `atsw[validation]`: statsmodels, pytest |
| Duración | 15 s (`--quick`) a 6 min | minutos; `--full` añade los bootstrap |
| Salida | informe OK/WARN/FAIL | las tablas 3.2 y 3.3 de la propuesta y un `VALIDATION.md` generado |

Mismo esqueleto que `atsw-check`: paquete `atsw.validate`, consola
`atsw-validate`, `python -m atsw.validate`, el `Checker` y el informe
compartidos.

    pip install atsw[validation]
    atsw-validate                 # 3.2 y 3.3 rápidas; imprime las tablas
    atsw-validate --full          # además, los contrastes de rango por bootstrap
    atsw-validate --tests         # además, la batería pytest de cada porte, en su tag
    atsw-validate --write VALIDATION.md

`VALIDATION.md` se **genera**, nunca se escribe a mano. Cada fila lleva tres
datos: la cifra de la fuente, la de atsw y la diferencia. Al pie van la
plataforma, las versiones y la fecha.

## 2. Cada fila comprueba dos cosas

1. **Acuerdo con la fuente.** Se mide con la tolerancia propia de esa fuente:
   - un oráculo que corre en vivo, con tolerancia numérica;
   - un artículo, con la precisión con que está impreso: medio dígito de la
     última cifra.
2. **Regresión.** La cifra de atsw se compara con la registrada en el paquete,
   con tolerancia estrecha.

Donde la fuente difiere y la documentación del ejemplo da la razón, la fila
lo dice («difiere: razón») y no falla. Son los casos de la V(l) bivariante de
Jenkins–Alavi y de la M(l) de Tiao–Box para l ≥ 9. Un convenio distinto no es
una discrepancia: las cifras de la fuente se traducen al convenio de Box y
Jenkins y de Tiao y Box, y tienen que coincidir. Un FAIL significa que **atsw se ha movido**, no que un
artículo redondee de otro modo. Enseñar las discrepancias explicadas es lo que
hace creíble el resto (propuesta §3.4).

## 3. Tabla 3.2: exactitud frente a oráculos

### 3.2.1 El airline: la referencia es Box y Jenkins

La referencia primaria es **Box y Jenkins, serie G**: el modelo
(0,1,1)(0,1,1)₁₂ sobre log(pasajeros) y las estimaciones que imprime el libro.

**Convenio de signo.** La suite sigue el convenio de Box y Jenkins
(θ(B) = 1 − θ₁B) y, en el multivariante, el de Tiao y Box (I − ΘB).
statsmodels y R usan otro convenio, el de signo +. El desvío es de esas
suites, no de la nuestra.

**Las cifras tienen que coincidir.** Una vez traducido su convenio, R y
statsmodels han de dar los mismos números que atsw. La tabla presenta sus
cifras ya traducidas y dice qué traducción se hizo. Una diferencia que no se
explique por el convenio es un fallo.

Medido con fue, `refactor=1`, sin media; cifras de los otros ya traducidas:

| | fue | statsmodels (en vivo) | R `arima` (valores guardados) |
|---|---|---|---|
| θ | 0.401823 | 0.401821 | 0.401823 |
| Θ | 0.556937 | 0.556939 | 0.556936 |
| e.e. θ, Θ | 0.089645, 0.073104 | 0.089660, 0.073109 | 0.089644, 0.073099 |
| logL | 244.696487 | 244.696487 | 244.696487 |
| traducción | — | −θ; BFGS con `gtol=1e-10`; `cov_type="approx"` | −θ; sobre ∇∇₁₂ log y (difusión, abajo) |

Tolerancias de la fila: θ 1e-5, logL 1e-6, e.e. 1e-3 relativo. Las tres traducciones
están comprobadas.

Hay tres hallazgos que el estudio deja escritos.

- **El optimizador de statsmodels.** Con sus valores por defecto para antes:
  da θ 0.401593 y logL 244.696483, 2e-4 y 4e-6 lejos de fue. Con BFGS y
  `gtol=1e-10` llega a fue hasta 2e-6. En el punto de fue, su logL es
  244.6964867, frente a 244.6964869 de fue, una diferencia de 2e-7. Es una
  cuestión de parada, no de verosimilitud.

- **La logL de R.** `arima` con las diferencias dentro del modelo da 3e-3 más.
  No es fue: R trata las diferencias con un arranque difuso aproximado. Sobre la
  serie ya diferenciada, R coincide con fue en 3e-8 y en θ hasta 1e-6.
  Comprobado. La fila de R guarda las dos cifras, con la nota.
- **Los errores estándar de statsmodels.** El valor por defecto
  (`cov_type="opg"`) da 0.0730 y 0.0963, que no son comparables. La hessiana
  numérica (`"approx"`) es la de fue y coincide hasta 2e-4 relativo. El script
  usa `"approx"` y lo dice.

**La fuente: Box y Jenkins, serie G.** El airline está en el libro desde la
primera edición (1970), según David. Las cifras se han leído en la **quinta
edición**: Box, Jenkins, Reinsel y Ljung (2015), §9.2, págs. 322–323. Es la
que hay en local; la primera no se ha podido comprobar.

**Lo que aporta Box y Jenkins es el convenio del signo.** El modelo es
∇∇₁₂ z_t = (1 − θB)(1 − ΘB¹²) a_t, con el MA de signo negativo. Es el
convenio de la suite. El libro lo contrasta él mismo con R en la pág. 323:
«R define los operadores de media móvil con signo positivo, al contrario que
los signos negativos de este texto». La fila de Box y Jenkins es, ante todo,
la referencia del convenio. Las cifras de R y statsmodels se traducen a él.

**Las estimaciones.** Box y Jenkins no usaban la máxima verosimilitud exacta,
sino una aproximación: los mínimos cuadrados incondicionados con
retropredicción, sin el determinante (§7.1.6, «Comment on the
Approximation»). El libro admite que incluir el determinante «puede ser
beneficioso si las raíces del MA están cerca del círculo unidad». La fila
reproduce las dos estimaciones; las dos están medidas:

| | θ | Θ | σ² | atsw |
|---|---|---|---|---|
| Box y Jenkins: mínimos cuadrados (pág. 322) | 0.40 ± 0.08 | 0.61 ± 0.07 | 1.34 × 10⁻³ | 0.3959, 0.6135, 1.3423 × 10⁻³: la suma de cuadrados incondicional, sin el determinante |
| Verosimilitud exacta (salida de R que añade la 5ª ed., pág. 323) | 0.4018 (0.0896) | 0.5569 (0.0731) | 0.001348 | fue: 0.401823 (0.089645), 0.556937 (0.073104), 0.0013481; logL 244.6965 (R: 244.7) |

Las dos coinciden en todas las cifras impresas. Solo las separa el
determinante: Θ 0.61 frente a 0.56. El script calcula la de mínimos cuadrados
con la forma cuadrática exacta (Σ vₜ²/Fₜ de las innovaciones), sin el término
Σ log Fₜ, y lo dice.

Datos: `tests/fixtures/bug_0192/airline_serie_G.csv` ya está en art-python; se
copia a `atsw/validate/data/`.

### 3.2.2 Resto de oráculos

| Caso | Oráculo | Qué se compara | Medido hoy | Tolerancia propuesta |
|---|---|---|---|---|
| WTI–IPC, VAR(1) y VARMA(1,1), 100·∇ln | statsmodels `VARMAX`, en vivo | logL **en el mismo punto** (μ → c = (I−Φ)μ, Σ por Cholesky, MA de statsmodels = −Θ) | 1.17e-7 en los dos | 1e-6 |
| VAR, VMA, VARMA simulados (k = 2, 3) | `VARMAX`, en vivo | logL en el mismo punto; óptimos | por medir (`drvarma.datasets.varma_cases`) | 1e-6 en el punto; 1e-3 en el óptimo |
| Ajuste conjunto diagonal = suma de univariantes | fue | logL | 3.9e-7 (filas de la revisión, drtran) | 1e-6 |
| VEC sin MA, simulado | Johansen (`VECM` de statsmodels; R `urca::ca.jo` guardado) | rango, β normalizado, α | por medir; la revisión dio β 0.5206 frente a 0.5198 | rango igual; β 1e-2 relativo (Johansen es MV condicionada; drvec, exacta) |
| Funciones de transferencia, 7 casos | TASTE | — | **comparado en privado**: sin script ni salidas publicadas | — |

El caso WTI–IPC confirma, en el mismo punto, que la diferencia de logL que
anota `COMPARISON_STATSMODELS.md` (−926.35 frente a −929.73) es de óptimos
distintos, no de la verosimilitud. Su texto se corrige cuando se haga el
script.

**Qué es exacto en cada oráculo** (comprobado el 22-dic):

| Oráculo | Univariante | Multivariante |
|---|---|---|
| statsmodels | exacto: SARIMAX, Kalman con arranque estacionario | exacto: VARMAX, igual a drvarma en 1.2e-7 en el mismo punto |
| R | `arima(method="ML")` exacto (Kalman); el defecto `"CSS-ML"` acaba en él; `"CSS"` es condicionado y da otro modelo (airline: θ 0.377, logL 245.067) | condicionado: `vars::VAR` es MCO, `urca::ca.jo` es Johansen; R base no tiene VARMA exacto; `MTS` (Tsay) estima `VARMA` y `VMA` por verosimilitud condicionada, y solo `VMAe` es exacta, para VMA puros |

Consecuencias:
- R entra como oráculo de **igualdad** solo en el univariante, con
  `method="ML"` sobre la serie ya diferenciada.
- En el multivariante, R y la VECM de statsmodels son oráculos de
  **cercanía**: la diferencia con la MV exacta se espera, y la fila lo dice.
- El VARMA exacto se compara con VARMAX.
- **MTS `VMAe`, medido.** Sobre WTI–IPC, en un VMA(1), MTS usa el convenio de
  Tiao y Box, así que su Θ lleva el mismo signo que drvarma. Sus cifras se
  acercan (1e-3 a 5e-3 en Θ, μ igual en 1e-4), pero su punto se queda corto.
  La logL exacta de VARMAX, que es independiente, da −1306.097459 en el punto
  de MTS y −1306.097194 en el de drvarma: 2.6e-4 menos para MTS. En el punto de
  drvarma, VARMAX y drvarma coinciden. MTS no devuelve la logL. Entra como
  oráculo de cercanía, con esta medida en la fila.

**Los valores de R** se guardan en `atsw/validate/data/r_reference.json`, con
el script R que los produce (`validate/r/*.R`) para regenerarlos. El usuario no
necesita R. Paquetes R presentes aquí: `vars` y `urca`. `MTS` no está.

## 4. Tabla 3.3: replicación de resultados publicados

Los datos de los siete ejemplos viajan ya en la rueda de sima
(`sima/material/examples/*/data` y `art/`). Las llamadas son las funciones de
`sima.mcp_server`, como en cada `run.py`.

| Ejemplo | Qué se reproduce | Coste | Por defecto |
|---|---|---|---|
| Box y Jenkins, serie G | el airline (§3.2.1) | s | sí |
| tiao_box | M(l), Tabla 12, l = 1..8 a la cifra impresa; l ≥ 9 «difiere»; VAR(6) φ₁₁(1); la retroalimentación espuria de la Tabla 14 (LR 32.2); el AR(6) restringido (5.7); pesos de la Tabla 13 | s | sí |
| lutkepohl_poskitt | Tabla 1 (índices de Kronecker); Tabla 2: log\|Σ̃\| (+27.63 de escala), VAR(1) y MA(1) restringidos con e.e. Los artículos que escriben (I + M₁B) usan otro convenio: sus cifras se traducen a (I − ΘB) y entonces deben coincidir; no es una fila «difiere» | s | sí |
| jenkins_alavi | univariantes §4.2; Tabla IV; Tabla VIII univariante | s a 2 min | sí, salvo la Tabla VIII bivariante («difiere», razón escrita) |
| flour_prices | raíz del contraste (Tiao y Tsay 0.88 frente a 0.87) | s | sí; el rango por bootstrap, con `--full` |
| johansen_juselius | vector normalizado en LRM; exogeneidad débil | s | sí; el rango (B = 499), con `--full` |
| lutkepohl_e1 | r̂ = 1, el único resultado del libro | ~47 min en Python puro | solo `--full` |
| martin_manjon_treadway | μ = −0.89 % de R3, a la cifra impresa; los pesos (.48, .63) *difieren* (tabla escaneada difícil de leer; el ejemplo usa 1985–2008); CI(1,1) con `--full` | 40 s | sí |

Los bootstrap usan la semilla fija del C (987654321). Con `--full` pueden usar
la caché que trae el ejemplo **solo** si coincide la plataforma del motor; si
no, se recalcula y se dice.

### 4.1 Cómo se compara una cifra publicada (al implementar, 22-dic)

Una cifra publicada sale de un estimador, una muestra y unos términos
deterministas que no siempre son los de atsw. El criterio depende de qué es
esa cifra:

| Qué es | Criterio | Ejemplo |
|---|---|---|
| Un estadístico calculado como el artículo | la cifra impresa: media unidad de su último dígito | M(l) de Tiao y Box, con su rutina |
| Una estimación con su e.e. impreso | *close*: dentro de **un cuarto del e.e. del artículo** | Lütkepohl y Poskitt, Tabla 2 |
| Una estimación sin e.e. impreso | *close*: dos unidades del último dígito | Tiao y Box, (5.7) |
| Otro estimador u otros deterministas, documentado | *close*: dentro del e.e. de atsw, con la razón en la nota | Johansen y Juselius |
| Una diferencia que explica el ejemplo | *differs*, con la razón | la V(l) bivariante de Jenkins y Alavi |
| Una afirmación que no es un número | *holds* | la retroalimentación espuria de la Tabla 14 |

Un convenio distinto se traduce antes de comparar y nunca es «difiere». Es el
caso de Lütkepohl y Poskitt, que escriben (I + M₁B): se compara Θ = −M₁. La
escala también se traduce: su log det más 27.63, y las varianzas de Tiao y Box
por 10⁻⁴.

**Regresión.** Además de su fuente, cada número se compara con el valor que
atsw registró (`data/recorded.json`, escrito con `--record`), dentro de 1e-4
relativo. Si falla, es que atsw se ha movido.

No sustituye a los goldens de cada motor (`docs/HOMOLOGATION.md` y
`tests/data/homologation.json` de drvarma-python, `test_homologation_c*` de
drtran-python, `tests/data/golden/` de drvec-python). Esos fijan que el porte
es el C. Este fija que las filas de la validación no se mueven. Las baterías de
los goldens las corre `--tests` (§5).

## 5. `--tests`: las baterías de cada porte

Para cada paquete instalado, `--tests`:
1. clona su repo público en el tag de esa versión (`v0.1.23`, `art-v0.2.7`,
   `sima-v0.2.6`, `atsw-v2.2.1`…);
2. corre su pytest contra lo instalado, no contra el árbol clonado.

Necesita git y red. Las baterías del C (`make check`) quedan fuera: piden
compilador y su prueba es el CI de atsw-gui en tres plataformas. La fila lo
dice.

**Riesgo que hay que medir antes de prometerlo.** Algunas pruebas buscan
hermanos privados por variables de entorno (por ejemplo, `c_drtran()` en
drtran-python). Tienen que saltarse limpias sin ellos. Se verifica repo a repo,
y donde no se salten es un arreglo en ese repo, con su PR. Esto enlaza con el
bloqueante «CI con pytest en art-python, drtran-python y pyfug».

drvec vive en atsw-gui: su tag es `drvec-v*`. `--tests` clona solo
`engines/drvec`, con checkout disperso.

## 6. Lo que se genera además de las tablas

- **3.1 Procedencia.** Texto fijo en el paquete, con las referencias completas.
- **3.4 Problemas conocidos.** Una lista mantenida a mano en el paquete. Los
  cuatro de la propuesta del 26-nov hay que revisarlos uno por uno, porque
  alguno puede estar ya arreglado.
- **`--report FILE`.** JSON con cada fila.

## 7. Dónde vive y cómo entra en CI

- **Ubicación.** Ahora en `atsw-suite/src/atsw/validate/`, junto a `check`. Se
  muda con el metapaquete al repo nuevo de JOSS (decisión 3).
- **CI.** El preflight corre `atsw-validate` (el conjunto rápido) en los tres
  sistemas, con Python 3.12, porque las tolerancias numéricas también hay que
  verlas fuera de Linux. `--full` y `--tests` se corren a mano antes de
  publicar. PUBLISHING.md gana ese paso.

## 8. Preguntas para David

Respuestas de David (22-dic): 1, la primera edición; 2, sí; 3, sí; 4, sí.
Las cifras de la serie G se leyeron en la quinta edición (§3.2.1). No queda
ninguna pregunta abierta.

Preguntas originales:

1. **Box y Jenkins.** ¿Qué edición y qué tabla de la serie G cito, y son
   estimaciones de MV exacta o de mínimos cuadrados con retropredicción?
2. **martin_manjon_treadway.** ¿Entra en 3.3? Está en la rueda publicada pero
   no en `main` de sima-python.
3. **Defecto y `--full`.** ¿Conforme con el reparto: rápido por defecto y
   bootstrap solo con `--full`?
4. **Filas «difiere: razón».** ¿Cuentan como superadas cuando la razón está
   documentada?
