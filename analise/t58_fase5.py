"""T58 (fase 5): utilización por sentido en emulación, con lo medido por par y los caminos en vigor, y el retardo de
Ryu en los enlaces de 1,55 Mbit/s, para las 4 corridas a 2x en B, a las 13.

Caminos en vigor en cada ronda de medición:
- IPA y la versión con ajustes (INSTALL_NOW=1, por sentido): el último registro de installed/ terminado antes de la ronda.
- Camino más corto (own-env-py3): k_paths[0] con la instalación de DRSIR original ("orig"), fijo.
- DRSIR original (own-env-py3): se instala en la vuelta del controlador. Cada foto Metrics/NN se escribe justo después
  de esa instalación, así que su hora de modificación marca el fin de la instalación; lo instalado es la última
  versión de history/drl_paths anterior al comienzo de esa vuelta (la hora de la foto menos ~1 s), con "orig".
La carga de un sentido en la ventana que cierra una ronda es la suma de las tasas medidas (trama incluida) de los
pares cuyo camino lo cruza. Solo se usa el régimen: de 20 a 270 s desde el lanzamiento de los clientes.

Uso: python3 -I t58_fase5.py <flowsim> <SDNapps_proac> <carpeta con las corridas>
"""
import glob
import json
import os
import re
import statistics as st
import sys

FLOWSIM, SDN, BASE = sys.argv[1:4]
sys.path.insert(0, FLOWSIM)
from flowsim.net import Network  # noqa: E402

net = Network(SDN)
SLOW = {l for l in net.dlinks if net.cap[tuple(sorted(l))] < 2e6}
shortest = {sd: list(net.kpaths[sd][0]) for sd in net.pairs}


def links(p):
    return list(zip(p[:-1], p[1:]))


def t_clients(run):
    return next(float(l.split("\t")[0]) for l in open(os.path.join(run, "logs/events.tsv")) if "client_01 launched" in l)


def routing_timeline(run, policy):
    """[(desde, {par: camino efectivo})], ordenada por hora."""
    if policy in ("ipa", "san"):
        out = []
        for f in sorted(glob.glob(os.path.join(run, "installed/*.json"))):
            rec = json.load(open(f))
            out.append((rec["t_fin"], {tuple(map(int, k.split("-"))): v for k, v in rec["caminos"].items()}))
        return out
    if policy == "sp":
        return [(0.0, net.effective_paths(shortest, install="orig"))]
    # DRSIR original: versiones del archivo e instalación en la vuelta
    versions = []
    for f in sorted(glob.glob(os.path.join(run, "history/drl_paths/*.json"))):
        t = float(re.match(r"\d+_([0-9.]+)\.json", os.path.basename(f)).group(1))
        d = json.load(open(f))
        dec = {(int(s), int(t_)): list(d[s][t_][0]) for s in d for t_ in d[s] if s != t_}
        versions.append((t, dec))
    out = []
    for f in sorted(glob.glob(os.path.join(run, "Metrics/*_net_metrics.csv")), key=os.path.getmtime):
        t_end = os.path.getmtime(f)
        older = [v for v in versions if v[0] <= t_end - 1.0]
        if older:
            out.append((t_end, net.effective_paths(older[-1][1], install="orig")))
    return out


def in_force(timeline, t):
    cur = None
    for t0, r in timeline:
        if t0 <= t:
            cur = r
    return cur


def utilization(run, policy):
    tc = t_clients(run)
    tl = routing_timeline(run, policy)
    rounds = [json.loads(x) for x in open(os.path.join(run, "measure/rounds.jsonl"))]
    per_round = []
    for prev, r in zip(rounds, rounds[1:]):
        t = r["t_pedido"]
        if not (20 <= t - tc <= 270):
            continue
        rt = in_force(tl, prev["t_pedido"])    # el enrutamiento al empezar la ventana
        if rt is None:
            continue
        load = {}
        for k, bps in r["tasas_bps"].items():
            sd = tuple(map(int, k.split("-")))
            p = rt.get(sd)
            if p is None or bps <= 0:
                continue
            for l in links(p):
                load[l] = load.get(l, 0.0) + bps
        util = {l: x / net.cap[tuple(sorted(l))] for l, x in load.items()}
        top = max(util.items(), key=lambda kv: kv[1])
        per_round.append((round(t - tc), top[0], top[1], sum(1 for x in util.values() if x > 1.0)))
    return per_round


def ryu_delays(run):
    """Retardo de Ryu (ms) en los enlaces de 1,55 Mbit/s, por foto con tráfico en régimen."""
    tc = t_clients(run)
    out = []
    for f in glob.glob(os.path.join(run, "Metrics/*_net_metrics.csv")):
        t = os.path.getmtime(f) - tc
        if not (20 <= t <= 270):
            continue
        rows = [l.strip().split(",") for l in open(f)][1:]
        d155 = [float(x[4]) for x in rows if (int(x[0]), int(x[1])) in SLOW or (int(x[1]), int(x[0])) in SLOW]
        if d155:
            out.append(max(d155))
    return out


for name, policy in (("f5_sp_B2", "sp"), ("f5_dr_B2", "dr"), ("f5_san_B2", "san"), ("f5_ipa_B2", "ipa")):
    run = glob.glob(os.path.join(BASE, "2026-*_%s_r1_13" % name))[0]
    pr = utilization(run, policy)
    us = [u for _, _, u, _ in pr]
    over = [x for x in pr if x[2] > 1.0]
    links_over = {}
    for _, l, u, _ in over:
        links_over[l] = links_over.get(l, 0) + 1
    dl = ryu_delays(run)
    print("%-10s rondas %d; u máx por sentido: mediana %.3f, máx %.3f; rondas con algún sentido > 1: %d (%s); "
          "retardo máx de Ryu en los enlaces de 1,55 Mbit/s por foto: mediana %.1f ms, máx %.1f ms, fotos > 5 ms: %d de %d"
          % (name, len(pr), st.median(us), max(us), len(over),
             ", ".join("%d→%d en %d" % (l[0], l[1], n) for l, n in sorted(links_over.items(), key=lambda kv: -kv[1])) or "-",
             st.median(dl), max(dl), sum(1 for x in dl if x > 5), len(dl)))
    if policy in ("ipa", "sp"):
        from collections import Counter
        c = Counter((l, round(u, 2)) for _, l, u, _ in pr)
        print("           enlace más cargado por ronda (las 5 combinaciones más frecuentes):", c.most_common(5))
