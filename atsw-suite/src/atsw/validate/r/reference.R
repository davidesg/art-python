# The R reference values of atsw-validate (data/r_reference.json).
#
# A reviewer does not need R: the values are stored. This script is how they
# were made, and how to make them again:
#
#     cd atsw-suite/src/atsw/validate
#     Rscript r/reference.R > data/r_reference.json
#
# R writes the MA operators with a positive sign; Box and Jenkins, Tiao and Box
# and the suite write them with a negative one. The values are stored AS R
# GIVES THEM; atsw-validate translates them (-theta) and says so.
#
# Which R estimators are exact (checked 22-Dec-2026):
#   arima(method = "ML")  exact likelihood (Kalman). On the series already
#                         differenced: with the differences inside the model R
#                         starts them with an approximate diffuse prior and its
#                         logL is 3e-3 higher.
#   urca::ca.jo           Johansen: conditional on the first observations.
#   MTS::VMAe             exact likelihood, pure VMA only (MTS::VARMA and
#                         MTS::VMA are conditional). It returns no logL.
suppressMessages({ library(jsonlite); library(urca); library(MTS) })

out <- list(R = R.version.string,
            urca = as.character(packageVersion("urca")),
            MTS = as.character(packageVersion("MTS")))

# 1. the airline on Box and Jenkins' series G: nabla nabla_12 log z
g <- read.csv("data/airline_serie_G.csv")
w <- diff(diff(log(g$pasajeros)), 12)
f <- arima(w, order = c(0, 0, 1), seasonal = list(order = c(0, 0, 1), period = 12),
           include.mean = FALSE, method = "ML", optim.control = list(reltol = 1e-12))
out$airline <- list(ma1 = unname(f$coef[1]), sma1 = unname(f$coef[2]),
                    se = unname(sqrt(diag(f$var.coef))), sigma2 = f$sigma2,
                    loglik = f$loglik, n = length(w))

# 2. Johansen on Lütkepohl's E1, in logs (drvec's levels), K = 2
e1 <- read.csv("data/e1_levels.csv")
# ecdet = "const": the constant inside the relation, drvec's case 2
j <- ca.jo(e1, type = "trace", ecdet = "const", K = 2, spec = "transitory")
b <- j@V[, 1]; b <- b / b[3]                   # normalised on cons
out$johansen_e1_case2 <- list(beta = unname(b[1:3]),
                              trace = unname(rev(j@teststat)),   # r = 0, 1, 2
                              cval5 = unname(rev(j@cval[, 2])))

# 3. MTS::VMAe, the VMA(1) of 100 nabla log (WTI, CPI) — the series atsw ships
wti <- read.csv("../examples/WTI.csv")$value
cpi <- read.csv("../examples/IPC_ES.csv")$value
z <- 100 * cbind(diff(log(wti)), diff(log(cpi)))
v <- capture.output(m <- VMAe(z, q = 1))
out$vmae_wti_cpi <- list(mu = unname(m$coef[1, ]),
                         Theta = unname(as.vector(t(m$Theta))),        # by rows
                         Sigma = unname(as.vector(m$Sigma)))

cat(toJSON(out, digits = NA, auto_unbox = TRUE, pretty = TRUE), "\n")
