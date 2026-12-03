"""T82 (6b, escenario A): por qué la IPA pierde la mediana del uso en algunas horas de A.

Para cada hora de A, ronda por ronda (de 20 a 270 s desde el lanzamiento de los clientes, solo rondas con tráfico):
- el uso máximo por sentido de la IPA y del DRSIR original, con el mismo cálculo que night_compare (caminos en
  vigor al pedir la ronda anterior, tasas medidas de la ronda);
- en el enlace que manda en la IPA, qué parte de su carga viene de pares "nuevos": sin tasa medida en la ronda
  anterior (la ventana con que decidió el ciclo), que por DD88 van por el camino por capacidad.
Reporta también la mediana y la media de los máximos y el pico, y la cuenta ronda a ronda (IPA mejor / peor que
DRSIR por más de 0,005).

Uso: python3 -I t82_a_rondas.py <flowsim> <SDNapps_proac> <carpeta con las corridas> [hora ...]
"""
import glob
import json
import os
import re
import statistics as st
import sys

FLOWSIM, SDN, BASE = sys.argv[1:4]
HOURS = sys.argv[4:] or None
sys.path.insert(0, FLOWSIM)
from flowsim.net import Network  # noqa: E402
from flowsim.controller import capacity_routing  # noqa: E402

net = Network(SDN)
CAP = capacity_routing(net)


def t_clients(run):
    return next(float(l.split("\t")[0]) for l in open(os.path.join(run, "logs/events.tsv")) if "client_01 launched" in l)


def timeline(run, policy):
    if policy == "ipa":
        out = []
        for f in sorted(glob.glob(os.path.join(run, "installed/*.json"))):
            r = json.load(open(f))
            out.append((r["t_fin"], {tuple(map(int, k.split("-"))): v for k, v in r["caminos"].items()}))
        return out
    versions = []
    for f in sorted(glob.glob(os.path.join(run, "history/drl_paths/*.json"))):
        m = re.match(r"\d+_([0-9.]+)\.json$", os.path.basename(f))
        d = json.load(open(f))
        versions.append((float(m.group(1)), {(int(s), int(t)): list(d[s][t][0]) for s in d for t in d[s] if s != t}))
    out = []
    for f in sorted(glob.glob(os.path.join(run, "Metrics/*_net_metrics.csv")), key=os.path.getmtime):
        t_end = os.path.getmtime(f)
        older = [v for v in versions if v[0] <= t_end - 1.0]
        if older:
            out.append((t_end, net.effective_paths(older[-1][1], install="orig")))
    return out


def rounds_of(run, policy):
    tc, tl = t_clients(run), timeline(run, policy)
    R = [json.loads(x) for x in open(os.path.join(run, "measure/rounds.jsonl"))]
    out = {}
    for prev, r in zip(R, R[1:]):
        t = r["t_pedido"] - tc
        if not (20 <= t <= 270):
            continue
        rt = None
        for t0, routing in tl:
            if t0 <= prev["t_pedido"]:
                rt = routing
        if rt is None:
            continue
        load, contrib = {}, {}
        for k, bps in r["tasas_bps"].items():
            sd = tuple(map(int, k.split("-")))
            p = rt.get(sd)
            if p is None or bps <= 0:
                continue
            before = prev["tasas_bps"].get(k, 0.0)
            new = before <= 0
            for l in zip(p[:-1], p[1:]):
                load[l] = load.get(l, 0.0) + bps
                c = contrib.setdefault(l, [0.0, 0.0, 0.0])
                c[0 if new else 1] += bps
                c[2] += max(0.0, bps - before)   # lo que la ventana de la decisión no vio
        if not load:
            continue
        top = max(load, key=lambda l: load[l] / net.cap[tuple(sorted(l))])
        u = load[top] / net.cap[tuple(sorted(top))]
        out[round(t)] = (u, top, contrib[top][0] / load[top], contrib[top][2] / load[top])
    return out


runs = {}
for run in glob.glob(os.path.join(BASE, "2026-*_f6b_*_A1_r1_*")):
    m = re.search(r"_f6b_([a-z]+)_A1_r1_(\d\d)$", run)
    if m:
        runs.setdefault(m.group(2), {})[m.group(1)] = run
print("hora | mediana IPA / DR | media IPA / DR | pico IPA / DR | rondas IPA mejor-igual-peor | en las rondas peores: enlace de la IPA, parte de su carga que la ventana de la decisión no vio (tasa actual menos la de la ronda anterior)")
for h in sorted(runs):
    if HOURS and h not in HOURS:
        continue
    a, b = rounds_of(runs[h]["ipa"], "ipa"), rounds_of(runs[h]["dr"], "dr")
    common = sorted(set(a) & set(b))
    ua, ub = [a[t][0] for t in a], [b[t][0] for t in b]
    better = sum(1 for t in common if a[t][0] < b[t][0] - 0.005)
    worse = [t for t in common if a[t][0] > b[t][0] + 0.005]
    same = len(common) - better - len(worse)
    detail = " ".join("%ds:%d→%d %.3f/%.3f no visto %.0f%%" % (t, a[t][1][0], a[t][1][1], a[t][0], b[t][0], 100 * a[t][3]) for t in worse)
    print("%s | %.3f / %.3f | %.3f / %.3f | %.3f / %.3f | %d-%d-%d | %s" % (
        h, st.median(ua), st.median(ub), st.mean(ua), st.mean(ub), max(ua), max(ub), better, same, len(worse), detail))
