"""Uso: python3 -I headroom.py <SDNapps_proac>
Margen sobre la voraz en el simulador (flowsim 0.4, costo de cost.py).
- voraz: como env.policy_greedy (mayor a menor volumen, menor aumento de costo, empate al menor índice).
- búsqueda local: mejor respuesta demanda por demanda sobre la voraz hasta que nada mejora (asignación entera).
- cota inferior: Frank-Wolfe / desviación de flujo (Fratta, Gerla y Kleinrock, 1973) con flujos divisibles entre
  los mismos 20 caminos; la cota es C(x) + grad·(y - x), válida mientras las cargas queden bajo U_MAX."""
import os, sys, math, statistics as st, time
import numpy as np
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
import flowsim.cost as C
from flowsim.net import Network
from flowsim.traffic import load_demands
net = Network(sys.argv[1])
L = list(net.dlinks); idx = {l: i for i, l in enumerate(L)}
cap = np.array([net.cap[(u, v) if u < v else (v, u)] for (u, v) in L])
tpk = C.PKT_BITS / cap
def link_cost_vec(x):
    u = x / cap; uu = np.minimum(u, C.U_MAX)
    d = C.D_BASE + tpk * uu / (1 - uu)
    loss = np.where(u > 1, 1 - 1 / np.maximum(u, 1e-12), 0.0)
    return u + (d / C.D_BASE - 1) + loss / C.P_REF
def cost(x): return float(link_cost_vec(x).sum())
def grad(x):
    u = x / cap
    g = 1 / cap + (tpk / C.D_BASE) / (1 - np.minimum(u, C.U_MAX)) ** 2 / cap
    g = np.where(u < C.U_MAX, g, 1 / cap)
    return g
P = {sd: [np.array([idx[(a, b)] for a, b in zip(p[:-1], p[1:])]) for p in net.kpaths[sd]] for sd in net.pairs}
H = ["00","01","03","05","07","08","09","10","11","12","13","15","17","19","21","23"]
def run(dem, sc):
    D = sorted(((sd, v * sc) for sd, v in dem.items() if v > 0), key=lambda kv: (-kv[1], kv[0]))
    x = np.zeros(len(L)); choice = {}
    for sd, v in D:  # voraz
        base = link_cost_vec(x)
        best = None
        for a, li in enumerate(P[sd]):
            xn = x[li] + v
            un = xn / cap[li]; uu = np.minimum(un, C.U_MAX)
            cn = un + ((C.D_BASE + tpk[li] * uu / (1 - uu)) / C.D_BASE - 1) + np.where(un > 1, 1 - 1 / np.maximum(un, 1e-12), 0) / C.P_REF
            delta = float((cn - base[li]).sum())
            if best is None or delta < best[0] - 1e-15: best = (delta, a)
        choice[sd] = best[1]; x[P[sd][best[1]]] += v
    g_cost = cost(x); g_choice = dict(choice)
    hops = lambda ch: sum(len(P[sd][ch[sd]]) for sd, _ in D) / sum(len(P[sd][0]) for sd, _ in D)
    g_st = hops(choice); g_mu = float((x / cap).max())
    # búsqueda local (mejor respuesta)
    for it in range(30):
        moved = 0
        for sd, v in D:
            x[P[sd][choice[sd]]] -= v
            base = link_cost_vec(x); best = None
            for a, li in enumerate(P[sd]):
                xn = x[li] + v; un = xn / cap[li]; uu = np.minimum(un, C.U_MAX)
                cn = un + ((C.D_BASE + tpk[li] * uu / (1 - uu)) / C.D_BASE - 1) + np.where(un > 1, 1 - 1 / np.maximum(un, 1e-12), 0) / C.P_REF
                delta = float((cn - base[li]).sum())
                if best is None or delta < best[0] - 1e-12: best = (delta, a)
            if best[1] != choice[sd]:
                # solo se mueve si mejora de verdad frente a quedarse
                li = P[sd][choice[sd]]; xn = x[li] + v; un = xn / cap[li]; uu = np.minimum(un, C.U_MAX)
                stay = float((un + ((C.D_BASE + tpk[li] * uu / (1 - uu)) / C.D_BASE - 1) + np.where(un > 1, 1 - 1 / np.maximum(un, 1e-12), 0) / C.P_REF - base[li]).sum())
                if best[0] < stay - 1e-9: choice[sd] = best[1]; moved += 1
            x[P[sd][choice[sd]]] += v
        if not moved: break
    ls_cost = cost(x); ls_st = hops(choice); ls_mu = float((x / cap).max())
    # Frank-Wolfe con flujos divisibles, desde la voraz
    f = {sd: np.zeros(len(P[sd])) for sd, _ in D}
    for sd, _ in D: f[sd][g_choice[sd]] = 1.0
    vol = dict(D)
    def loads(f):
        x = np.zeros(len(L))
        for sd, w in f.items():
            for a in np.nonzero(w)[0]: x[P[sd][a]] += vol[sd] * w[a]
        return x
    x = loads(f); lb = -math.inf
    for k in range(150):
        gr = grad(x); y = np.zeros(len(L)); ya = {}
        for sd, _ in D:
            c = [gr[li].sum() for li in P[sd]]; a = int(np.argmin(c)); ya[sd] = a; y[P[sd][a]] += vol[sd]
        if (y / cap).max() < C.U_MAX and (x / cap).max() < C.U_MAX:
            lb = max(lb, cost(x) + float(gr @ (y - x)))
        lo, hi = 0.0, 1.0  # búsqueda de oro
        for _ in range(40):
            m1, m2 = lo + (hi - lo) * 0.382, lo + (hi - lo) * 0.618
            if cost(x + m1 * (y - x)) < cost(x + m2 * (y - x)): hi = m2
            else: lo = m1
        al = (lo + hi) / 2
        for sd, _ in D:
            f[sd] *= (1 - al); f[sd][ya[sd]] += al
        x = x + al * (y - x)
    return dict(g=g_cost, gst=g_st, gmu=g_mu, ls=ls_cost, lsst=ls_st, lsmu=ls_mu, fw=cost(x), lb=lb)
t0 = time.time()
# flowsim 0.5.1 (T50, observaciones al hito 04 §3.1): además de la línea de siempre, imprime por hora la cota
# inferior certificada lb y el margen de la voraz y de la búsqueda local sobre ella. lb solo existe en las horas
# en que las cargas quedan bajo U_MAX (convexidad); en las demás se marca "sin cota". Se agrega la escala 2,0.
SCALES = [float(s) for s in os.environ.get('HEADROOM_SCALES', '1.0,1.7,2.0,2.5').split(',')]
for sc in SCALES:
    R = [run(load_demands(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'data', 'geant23_tm_from_iperf3.csv'), 'IntraTM-2005-01-02-%s-00' % h), sc) for h in H]
    m = lambda k: st.mean(r[k] for r in R)
    # el divisible de Frank-Wolfe es una cota inferior aproximada del entero (la exacta, lb, solo existe si todo
    # queda bajo U_MAX); el margen se mide contra él, hora por hora
    gap = st.mean(100 * (r['g'] / r['fw'] - 1) for r in R); lsgap = st.mean(100 * (r['ls'] / r['fw'] - 1) for r in R)
    nlb = sum(1 for r in R if r['lb'] > -math.inf)
    print('x%.1f  voraz %.2f (stretch %.3f, maxu %.2f) | búsqueda local %.2f (stretch %.3f, maxu %.2f) | divisible FW %.2f | voraz sobre el divisible %+.2f %% (media por hora), búsqueda local %+.2f %% | cota exacta en %d de %d horas  [%.0f s]' % (
        sc, m('g'), m('gst'), m('gmu'), m('ls'), m('lsst'), m('lsmu'), m('fw'), gap, lsgap, nlb, len(R), time.time() - t0), flush=True)
    for h, r in zip(H, R):
        if r['lb'] > -math.inf:
            print('   %s  voraz %8.2f  local %8.2f  divisible %8.2f  lb %8.2f  | voraz sobre lb %+7.3f %%  local sobre lb %+7.3f %%  divisible sobre lb %+7.3f %%' % (
                h, r['g'], r['ls'], r['fw'], r['lb'], 100 * (r['g'] / r['lb'] - 1), 100 * (r['ls'] / r['lb'] - 1), 100 * (r['fw'] / r['lb'] - 1)))
        else:
            print('   %s  voraz %8.2f  local %8.2f  divisible %8.2f  lb  sin cota (cargas sobre U_MAX)' % (h, r['g'], r['ls'], r['fw']))
    L_ok = [r for r in R if r['lb'] > -math.inf]
    if L_ok:
        gl = [100 * (r['g'] / r['lb'] - 1) for r in L_ok]
        print('   -> x%.1f: voraz sobre la cota certificada lb: media %+.3f %%, mediana %+.3f %%, máximo %+.3f %% (en %d de %d horas con cota)' % (
            sc, st.mean(gl), st.median(gl), max(gl), len(L_ok), len(R)), flush=True)
