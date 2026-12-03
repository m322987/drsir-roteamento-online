"""T68 (24 nov): cuánto vale cada palanca para mejorar la decisión, antes de rediseñar la DQN. Día de validación.

Uso: python3 -I t68_palancas.py <flowsim> <SDNapps_proac> <carpeta TOTEM>

Todo con la regla base (la voraz en línea, lo no medido por capacidad, DD88), evaluada con lo que llega de verdad.
1. Historia y demora en A (el lanzador): 96 muestras (4 por hora del 9 de enero, orden de hosts y ciclo al azar).
   - P0: lo medido en la última ventana (hoy). Ventanas de 5, 10 y 20 s.
   - P1: lo medido + la historia: los flujos que ya arrancaron, con lo que queda de ellos en la ventana que llega
     (con flujos de duración fija, 2-3 ventanas de historia bastan para saber la edad de cada flujo).
   - Techo: la voraz-oráculo.
   - Demora entre medir e instalar: 11 s (la vuelta de DRSIR, V13) y 1 s (un controlador propio que instala apenas
     decide).
2. Mirar hacia adelante en estado estable (misma, 2,5× y 3×): rollout de un paso sobre la regla base para las
   demandas grandes (90 % del volumen): en cada una se prueban los 5 mejores candidatos, se completa con la base y
   se queda el mejor. Es lo que ganaría una Q perfecta de la regla base, sin información nueva.
3. Cubrirse contra picos no medidos (pico y misma): la base decidiendo como si lo medido fuera (1 + ρ) veces mayor.
"""
import glob
import os
import random
import statistics as st
import sys
import time

import numpy as np

FS, SDN, TOT = sys.argv[1:4]
sys.path.insert(0, FS)
from flowsim.net import Network  # noqa: E402
from flowsim.online import OnlineAssignEnv, policy_greedy_hop, run_pair, totem_times  # noqa: E402
from flowsim.online_eval import VAL_SEED, build_sets  # noqa: E402
from flowsim.traffic import CLIENT_GAP, Schedule, load_totem_xml  # noqa: E402
import flowsim.cost as C  # noqa: E402

LAM = 0.01
net = Network(SDN)
G = policy_greedy_hop(LAM)
times = totem_times(sorted(glob.glob(os.path.join(TOT, "**", "IntraTM-*.xml"), recursive=True)))
day = sorted(t for t in times if t.strftime("%Y-%m-%d") == "2005-01-09" and t.minute == 0)
mats = [(t.strftime("%H"), load_totem_xml(times[t])) for t in day]
t0 = time.time()


def cost(meas, true, sc):
    env = OnlineAssignEnv(net, scale=sc, hop_penalty=LAM)
    r = run_pair(env, G, meas, true)
    return None if r is None else r["cost"]


# ------------------------------------------------------------------ 1. historia y demora en A
rng = random.Random(68)
samples = []
for h, m in mats:
    for j in range(4):
        hosts = list(range(1, 24))
        rng.shuffle(hosts)
        sch = Schedule(m, "A", launch={x: CLIENT_GAP * i for i, x in enumerate(hosts)})
        samples.append((h, sch, rng.randrange(3, 18)))   # ciclos con tráfico antes y después


def started_rest(sch, t, a, b):
    """Lo que llega en [a, b) de los flujos que ya arrancaron antes de t (lo que la historia permite saber)."""
    out = {}
    for sd, bps in sch.dem.items():
        s0, s1 = sch.window(sd)
        if s0 < t:
            ov = min(b, s1) - max(a, s0)
            if ov > 0:
                out[sd] = bps * ov / (b - a)
    return out


res1 = {}
for sc in (1.0, 2.0, 2.5, 3.0):
    for d in (11.0, 1.0):
        rows = []
        for h, sch, k in samples:
            t = 10.0 * k
            true = sch.active_mean(t + d, t + d + 10.0)
            if not true:
                continue
            o = cost(true, true, sc)
            r = {"oracle": o}
            for w in (5.0, 10.0, 20.0):
                meas = sch.active_mean(max(0.0, t - w), t)
                r["P0_w%g" % w] = cost(meas, true, sc) if meas else None
            r["P1"] = cost(started_rest(sch, t, t + d, t + d + 10.0) or {}, true, sc) if started_rest(sch, t, t + d, t + d + 10.0) else None
            rows.append(r)
        res1[(sc, d)] = rows
    print("1: escala %g lista [%.0f s]" % (sc, time.time() - t0), flush=True)

print("\n1. A (el lanzador), 96 muestras: costo / costo de la voraz-oráculo (1 = como si se supiera lo que llega);"
      " mediana y media")
print("   %-6s %-12s %-16s %-16s %-16s %-16s" % ("carga", "demora", "P0 ventana 5 s", "P0 ventana 10 s", "P0 ventana 20 s",
                                                  "P1 (con historia)"))
for (sc, d), rows in res1.items():
    cols = []
    for key in ("P0_w5", "P0_w10", "P0_w20", "P1"):
        r = [x[key] / x["oracle"] for x in rows if x[key] is not None]
        cols.append("%.3f / %.3f" % (st.median(r), st.mean(r)))
    print("   %-6s %-12s %-16s %-16s %-16s %-16s" % ("%gx" % sc, "%g s" % d, *cols))

# ------------------------------------------------------------------ 2. rollout de un paso en estado estable
L = list(net.dlinks)
idx = {l: i for i, l in enumerate(L)}
NL = len(L)
cap = np.array([net.cap[(u, v) if u < v else (v, u)] for (u, v) in L] + [np.inf])
tpk = C.PKT_BITS / cap
MAXL = max(len(p) - 1 for sd in net.pairs for p in net.kpaths[sd])
PI, HOPS = {}, {}
for sd in net.pairs:
    a = np.full((len(net.kpaths[sd]), MAXL), NL)
    for kk, p in enumerate(net.kpaths[sd]):
        li = [idx[(x, y)] for x, y in zip(p[:-1], p[1:])]
        a[kk, :len(li)] = li
    PI[sd] = a
    HOPS[sd] = np.array([len(p) - 1 for p in net.kpaths[sd]])


def f(x, c, tt):
    u = x / c
    uu = np.minimum(u, C.U_MAX)
    dd = C.D_BASE + tt * uu / (1 - uu)
    loss = np.where(u > 1, 1 - 1 / np.maximum(u, 1e-12), 0.0)
    return u + (dd / C.D_BASE - 1) + loss / C.P_REF


def score_cands(x, sd, v):
    li = PI[sd]
    return (f(x[li] + v, cap[li], tpk[li]) - f(x[li], cap[li], tpk[li])).sum(axis=1) + LAM * (HOPS[sd] - HOPS[sd][0])


def complete(x, Q, i0):
    """Completa con la base desde la demanda i0, con la carga x (se modifica una copia). Devuelve la J final."""
    x = x.copy()
    extra = 0
    for sd, v in Q[i0:]:
        kk = int(np.argmin(score_cands(x, sd, v)))
        x[PI[sd][kk]] += v
        x[NL] = 0.0
        extra += HOPS[sd][kk] - HOPS[sd][0]
    return float(f(x[:NL], cap[:NL], tpk[:NL]).sum()), extra


val = build_sets(times, lambda t: load_totem_xml(times[t]), "2005-01-09", VAL_SEED, 2)
res2 = {}
for sc in (2.5, 3.0):
    rr = []
    for iid, m, _ in val["misma"]:
        Q = sorted(((sd, v * sc) for sd, v in m.items() if v > 0), key=lambda kv: (-kv[1], kv[0]))
        vols = np.array([v for _, v in Q])
        n_el = int(np.searchsorted(np.cumsum(vols) / vols.sum(), 0.9) + 1)
        cb, eb = complete(np.zeros(NL + 1), Q, 0)
        x = np.zeros(NL + 1)
        extra = 0
        for i, (sd, v) in enumerate(Q):
            sc_c = score_cands(x, sd, v)
            if i < n_el:
                best = None
                for kk in np.argsort(sc_c, kind="stable")[:5]:
                    x2 = x.copy()
                    x2[PI[sd][kk]] += v
                    x2[NL] = 0.0
                    cj, ej = complete(x2, Q, i + 1)
                    jj = cj + LAM * (ej + HOPS[sd][kk] - HOPS[sd][0])
                    if best is None or jj < best[0] - 1e-12:
                        best = (jj, kk)
                kk = best[1]
            else:
                kk = int(np.argmin(sc_c))
            x[PI[sd][kk]] += v
            x[NL] = 0.0
            extra += HOPS[sd][kk] - HOPS[sd][0]
        cr = float(f(x[:NL], cap[:NL], tpk[:NL]).sum())
        rr.append(((cr + LAM * extra) / (cb + LAM * eb), cr / cb))
    res2[sc] = rr
    print("2: escala %g lista [%.0f s]" % (sc, time.time() - t0), flush=True)
print("\n2. misma (estable), rollout de un paso sobre la base: J / J base y costo / costo base, mediana [mínimo]")
for sc, rr in res2.items():
    print("   %gx: J %.4f [%.4f]; costo %.4f [%.4f]; intervalos con J al menos 0,5 %% mejor: %d de %d" % (
        sc, st.median(r[0] for r in rr), min(r[0] for r in rr), st.median(r[1] for r in rr), min(r[1] for r in rr),
        sum(1 for r in rr if r[0] < 0.995), len(rr)))

# ------------------------------------------------------------------ 3. cubrirse contra picos no medidos
print("\n3. cubrirse contra picos: costo / costo de la base (ρ = 0), mediana (media); el techo es la voraz-oráculo")
for typ in ("pico", "misma"):
    for sc in (1.0, 2.0, 2.5, 3.0):
        base = [cost(m, t, sc) for _, m, t in val[typ]]
        parts = []
        for rho in (0.1, 0.2, 0.3):
            r = [cost({sd: v * (1 + rho) for sd, v in m.items()}, t, sc) / b for (_, m, t), b in zip(val[typ], base)]
            parts.append("ρ %.1f %.4f (%.4f)" % (rho, st.median(r), st.mean(r)))
        o = [cost(t, t, sc) / b for (_, m, t), b in zip(val[typ], base)]
        parts.append("techo %.4f (%.4f)" % (st.median(o), st.mean(o)))
        print("   %-6s %gx  %s" % (typ, sc, " | ".join(parts)))
print("[%.0f s]" % (time.time() - t0))
