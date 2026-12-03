"""T63 (24 nov): cuánto espacio hay sobre la voraz en línea, por situación, con el día de validación (9 de enero).

Uso: python3 -I t63_espacio_por_regimen.py <flowsim> <SDNapps_proac> <carpeta TOTEM>

Por intervalo (los conjuntos de validación de online_eval: misma 24, 15min 23, A 48) y escala (1, 2, 2,5, 3):
- voraz en línea: decide con lo medido (lo que usa el sistema; la referencia justa de la DQN).
- búsqueda local con lo medido: la misma información y el mismo objetivo (costo + 0,01 × saltos de más) que la
  voraz en línea, pero sin su miopía (mejor respuesta demanda por demanda hasta que nada mejora, sobre lo medido),
  evaluada con lo que llega. Es lo que en principio
  se puede ganar SIN conocer el futuro.
- voraz-oráculo y búsqueda local con lo verdadero: conocen lo que llega (techos del simulador, no comparables).
Costo: el costo verdadero de la red (flowsim.cost), con los pares sin medida por el camino más corto (DD85).
Comprobación: la voraz en línea recalculada aquí da el mismo costo que OnlineAssignEnv (error relativo < 1e-9).
"""
import glob
import os
import statistics as st
import sys
import time

import numpy as np

FS, SDN, TOT = sys.argv[1:4]
sys.path.insert(0, FS)
import flowsim.cost as C  # noqa: E402
from flowsim.net import Network  # noqa: E402
from flowsim.online import OnlineAssignEnv, policy_greedy_hop, run_pair, totem_times  # noqa: E402
from flowsim.online_eval import VAL_SEED, build_sets  # noqa: E402
from flowsim.traffic import load_totem_xml  # noqa: E402

LAM = 0.01
net = Network(SDN)
L = list(net.dlinks)
idx = {l: i for i, l in enumerate(L)}
NL = len(L)
cap = np.array([net.cap[(u, v) if u < v else (v, u)] for (u, v) in L] + [np.inf])
tpk = C.PKT_BITS / cap
K = {sd: len(net.kpaths[sd]) for sd in net.pairs}
MAXL = max(len(p) - 1 for sd in net.pairs for p in net.kpaths[sd])
PI = {}   # (K, MAXL) índices de enlaces, rellenos con el enlace ficticio NL (capacidad infinita, costo 0)
HOPS = {}
for sd in net.pairs:
    a = np.full((K[sd], MAXL), NL)
    for k, p in enumerate(net.kpaths[sd]):
        li = [idx[(x, y)] for x, y in zip(p[:-1], p[1:])]
        a[k, :len(li)] = li
    PI[sd] = a
    HOPS[sd] = np.array([len(p) - 1 for p in net.kpaths[sd]])


def f(x, c, t):
    u = x / c
    uu = np.minimum(u, C.U_MAX)
    d = C.D_BASE + t * uu / (1 - uu)
    loss = np.where(u > 1, 1 - 1 / np.maximum(u, 1e-12), 0.0)
    return u + (d / C.D_BASE - 1) + loss / C.P_REF


def total(x):
    return float(f(x[:NL], cap[:NL], tpk[:NL]).sum())


def deltas(x, sd, v):
    li = PI[sd]
    c, t = cap[li], tpk[li]
    return (f(x[li] + v, c, t) - f(x[li], c, t)).sum(axis=1)


def greedy(D, lam):
    x = np.zeros(NL + 1)
    ch = {}
    for sd, v in D:
        dl = deltas(x, sd, v) + lam * (HOPS[sd] - HOPS[sd][0])
        k = int(np.argmin(dl))
        ch[sd] = k
        x[PI[sd][k]] += v
    x[NL] = 0.0
    return ch


def local_search(D, ch, lam, iters=30):
    """Mejor respuesta demanda por demanda con el mismo objetivo que la voraz en línea: costo + lam × saltos de más."""
    ch = dict(ch)
    x = np.zeros(NL + 1)
    for sd, v in D:
        x[PI[sd][ch[sd]]] += v
    x[NL] = 0.0
    for _ in range(iters):
        moved = 0
        for sd, v in D:
            x[PI[sd][ch[sd]]] -= v
            x[NL] = 0.0
            dl = deltas(x, sd, v) + lam * (HOPS[sd] - HOPS[sd][0])
            k = int(np.argmin(dl))
            if k != ch[sd] and dl[k] < dl[ch[sd]] - 1e-9:
                ch[sd] = k
                moved += 1
            x[PI[sd][ch[sd]]] += v
            x[NL] = 0.0
        if not moved:
            break
    return ch


def evaluate(ch, true, sc):
    """Costo verdadero (los pares decididos por su camino; los que llegan sin medida, por el más corto), enlaces
    sobre 1 y J = costo + LAM × saltos de más de los pares decididos."""
    x = np.zeros(NL + 1)
    for sd, v in true.items():
        if v > 0:
            x[PI[sd][ch.get(sd, 0)]] += v * sc
    x[NL] = 0.0
    c = total(x)
    extra = sum(int(HOPS[sd][k] - HOPS[sd][0]) for sd, k in ch.items())
    return c, int((x[:NL] / cap[:NL] > 1).sum()), c + LAM * extra


def queue(dem, sc):
    return sorted(((sd, v * sc) for sd, v in dem.items() if v > 0), key=lambda kv: (-kv[1], kv[0]))


times = totem_times(sorted(glob.glob(os.path.join(TOT, "**", "IntraTM-*.xml"), recursive=True)))
val = build_sets(times, lambda t: load_totem_xml(times[t]), "2005-01-09", VAL_SEED, 2)
SCALES = [1.0, 2.0, 2.5, 3.0]
t0 = time.time()
worst = 0.0
rows = {}
for sc in SCALES:
    env = OnlineAssignEnv(net, scale=sc, hop_penalty=LAM)
    for typ in ("misma", "15min", "A"):
        for iid, m, t in val[typ]:
            Dm, Dt = queue(m, sc), queue(t, sc)
            g_on = greedy(Dm, LAM)
            c_on, o_on, j_on = evaluate(g_on, t, sc)
            ref = run_pair(env, policy_greedy_hop(LAM), m, t)["cost"]
            worst = max(worst, abs(c_on - ref) / ref)
            c_lsm, o_lsm, j_lsm = evaluate(local_search(Dm, g_on, LAM), t, sc)
            g_or = greedy(Dt, LAM)
            c_or, o_or, _ = evaluate(g_or, t, sc)
            c_lst, o_lst, _ = evaluate(local_search(Dt, g_or, LAM), t, sc)
            rows[(typ, sc, iid)] = (c_on, o_on, c_lsm, o_lsm, c_or, o_or, c_lst, o_lst, j_on, j_lsm)
    print("escala %g lista (%.0f s)" % (sc, time.time() - t0), flush=True)

print("\nComprobación: voraz en línea recalculada frente a OnlineAssignEnv, error relativo máximo %.1e %s" % (
    worst, "OK (redondeo)" if worst < 1e-6 else "-> DIFERENTE"))
print("\n9 de enero. Costo / costo de la voraz en línea: mediana [mínimo] de los intervalos; entre paréntesis, intervalos con")
print("algún enlace sobre 1 / intervalos. 'Misma información' = búsqueda local con lo medido; los techos conocen lo que llega.\n")
print("%-6s %-5s | %-26s | %-30s | %-26s | %-26s" % ("tipo", "carga", "voraz en línea", "misma información (búsq. local)",
                                                   "techo: voraz-oráculo", "techo: búsq. local oráculo"))
for typ in ("misma", "15min", "A"):
    for sc in SCALES:
        R = [v for k, v in rows.items() if k[0] == typ and k[1] == sc]
        n = len(R)

        def col(i, j):
            r = [x[i] / x[0] for x in R]
            return "%.4f [%.4f] (%d/%d)" % (st.median(r), min(r), sum(1 for x in R if x[j] > 0), n)
        jr = st.median(x[9] / x[8] for x in R)
        print("%-6s %-5s | %-26s | %-30s | %-26s | %-26s" % (
            typ, "%gx" % sc, "1 (%d/%d)" % (sum(1 for x in R if x[1] > 0), n), col(2, 3) + " J %.4f" % jr, col(4, 5), col(6, 7)))
    print()
print("Intervalos donde la misma información gana más de 1 % del costo a la voraz en línea, por tipo y carga:")
for typ in ("misma", "15min", "A"):
    print("  %-6s " % typ + "; ".join("%gx %d" % (sc, sum(1 for k, v in rows.items() if k[0] == typ and k[1] == sc and v[2] < 0.99 * v[0]))
                                   for sc in SCALES))
print("[%.0f s]" % (time.time() - t0))
