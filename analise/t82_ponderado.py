"""T82: el uso máximo por sentido con los caminos ponderados por el tiempo que estuvieron en vigor dentro de cada ventana.

night_compare.py (DD100) evalúa la ventana [ronda anterior, ronda] con los caminos en vigor al empezar la ventana. La IPA
instala ~0,9 s después de pedir la ronda, así que en esa cuenta cada ventana se evalúa con los caminos decididos una
ventana antes de los que estuvieron en vigor durante ~90 % de ella. En B no importa (un solo cambio); en A, donde el
sistema cambia en casi todos los ciclos, sí. Esta variante, que no estaba fijada antes, supone tasas constantes dentro
de la ventana y pondera cada enrutamiento por la fracción de la ventana en que estuvo en vigor. Mismo cálculo de
caminos en vigor que night_compare (installed/ para la IPA; drl_paths y fotos para DRSIR).

Uso: python3 -I t82_ponderado.py <flowsim> <SDNapps_proac> <carpeta con las corridas> <A|B>
"""
import glob
import json
import os
import re
import statistics as st
import sys
from math import comb

FLOWSIM, SDN, BASE, SC = sys.argv[1:5]
sys.path.insert(0, FLOWSIM)
from flowsim.net import Network  # noqa: E402

net = Network(SDN)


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


def maxima(run, policy, weighted):
    tc, tl = t_clients(run), timeline(run, policy)
    R = [json.loads(x) for x in open(os.path.join(run, "measure/rounds.jsonl"))]
    out = []
    for prev, r in zip(R, R[1:]):
        a, b = prev["t_pedido"], r["t_pedido"]
        if not (20 <= b - tc <= 270):
            continue
        start = None
        for t0, routing in tl:
            if t0 <= a:
                start = routing
        if start is None:
            continue
        segs = [(a, start)] + ([(t0, routing) for t0, routing in tl if a < t0 < b] if weighted else [])
        load = {}
        for i, (t0, routing) in enumerate(segs):
            t1 = segs[i + 1][0] if i + 1 < len(segs) else b
            w = (t1 - t0) / (b - a)
            for k, bps in r["tasas_bps"].items():
                p = routing.get(tuple(map(int, k.split("-"))))
                if p is None or bps <= 0:
                    continue
                for l in zip(p[:-1], p[1:]):
                    load[l] = load.get(l, 0.0) + w * bps
        if load:
            out.append(max(x / net.cap[tuple(sorted(l))] for l, x in load.items()))
    return out


runs = {}
for run in glob.glob(os.path.join(BASE, "2026-*_f6b_*_%s1_r1_*" % SC)):
    m = re.search(r"_f6b_([a-z]+)_%s1_r1_(\d\d)$" % SC, run)
    if m:
        runs.setdefault(m.group(2), {})[m.group(1)] = run
print("%s: mediana de los máximos por ronda, IPA / DRSIR original: como night_compare | ponderado por el tiempo en vigor" % SC)
signs = {"nc": [0, 0, 0], "w": [0, 0, 0]}
for h in sorted(runs):
    row = []
    for key, wt in (("nc", False), ("w", True)):
        i = st.median(maxima(runs[h]["ipa"], "ipa", wt))
        d = st.median(maxima(runs[h]["dr"], "dr", wt))
        s = 0 if i < d - 0.005 else (2 if i > d + 0.005 else 1)
        signs[key][s] += 1
        row.append("%.3f / %.3f %s" % (i, d, "+=-"[s]))
    print("  %s | %s | %s" % (h, row[0], row[1]))
for key, name in (("nc", "como night_compare"), ("w", "ponderado")):
    a, e, c = signs[key]
    print("prueba de signo, %s: %d-%d-%d (P = %.3f)" % (name, a, e, c, sum(comb(16, k) for k in range(a, 17)) / 2 ** 16))
