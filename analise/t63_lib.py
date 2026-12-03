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

FS, SDN, TOT = sys.argv[1:4]  # t63_lib: solo las funciones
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


