"""T82 (6b): comprobación independiente de night_compare.py sobre las 64 corridas y las 2 anclas de la 6b (B y A a 1×).

Misma idea que t58_fase5.py (otro código, escrito para la fase 5), extendida a los 6 sistemas:
- IPA, voraz y la versión con ajustes (INSTALL_NOW=1, por sentido): el último registro de installed/ terminado antes de la ronda.
- Camino más corto (own-env-py3): k_paths[0] con la instalación "orig", fijo.
- DRSIR original (own-env-py3) y camino por capacidad (drsir-ajustes, AJUSTE_INSTALL=dir): se instala en la vuelta del
  controlador; lo instalado es la última versión de history/drl_paths anterior a la foto menos ~1 s ("orig" para
  DRSIR original, "dir" para el camino por capacidad).
La carga de un sentido en la ventana que cierra una ronda es la suma de las tasas medidas de los pares cuyo camino lo
cruza. Régimen: de 20 a 270 s desde el lanzamiento de los clientes. Retardo de Ryu en los enlaces de 1,55 Mbit/s:
máximo por foto; congestión si la mediana de las fotos en régimen pasa de 5 ms.

Uso: python3 -I t82_6b_check.py <flowsim> <SDNapps_proac> <carpeta con las corridas> <B/noche_por_corrida.csv> <A/noche_por_corrida.csv>
Si DETALLE=<texto> está en el entorno, imprime las rondas de las corridas cuyo nombre lo contiene.
"""
import csv
import glob
import json
import os
import re
import statistics as st
import sys
from collections import Counter

FLOWSIM, SDN, BASE, NCB, NCA = sys.argv[1:6]
sys.path.insert(0, FLOWSIM)
from flowsim.net import Network  # noqa: E402

net = Network(SDN)
SLOW = {l for l in net.dlinks if net.cap[tuple(sorted(l))] < 2e6}
shortest = {sd: list(net.kpaths[sd][0]) for sd in net.pairs}
NAME = re.compile(r"^\d{4}-\d{2}-\d{2}_\d{4}_(f6ba?)_([a-z]+)_([AB])1_r(\d)_(\d{2})$")


def links(p):
    return list(zip(p[:-1], p[1:]))


def t_clients(run):
    return next(float(l.split("\t")[0]) for l in open(os.path.join(run, "logs/events.tsv")) if "client_01 launched" in l)


def routing_timeline(run, policy):
    if policy in ("ipa", "on", "san"):
        out = []
        for f in sorted(glob.glob(os.path.join(run, "installed/*.json"))):
            rec = json.load(open(f))
            out.append((rec["t_fin"], {tuple(map(int, k.split("-"))): v for k, v in rec["caminos"].items()}))
        return out
    if policy == "sp":
        return [(0.0, net.effective_paths(shortest, install="orig"))]
    inst = "orig" if policy == "dr" else "dir"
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
            out.append((t_end, net.effective_paths(older[-1][1], install=inst)))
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
        rt = in_force(tl, prev["t_pedido"])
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
        if not load:
            continue
        util = {l: x / net.cap[tuple(sorted(l))] for l, x in load.items()}
        top = max(util.items(), key=lambda kv: kv[1])
        per_round.append((round(t - tc), top[0], top[1], sum(1 for x in util.values() if x > 1.0)))
    return per_round


def ryu_delays(run):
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


nc = {r["run"]: r for f in (NCB, NCA) for r in csv.DictReader(open(f))}
DET = os.environ.get("DETALLE")
worst = {"u_med": 0.0, "d155": 0.0}
mism = []
print("%-32s %6s %6s %3s %-8s %8s %3s | night_compare: %6s %8s  %s" % (
    "corrida", "u_med", "u_máx", ">1", "enlace", "d155", "c", "u_med", "d155", "acuerdo"))
for run in sorted(glob.glob(os.path.join(BASE, "2026-*_f6b*_[AB]1_r*_*")), key=lambda r: (NAME.match(os.path.basename(r)).group(3) if NAME.match(os.path.basename(r)) else "", os.path.basename(r))):
    m = NAME.match(os.path.basename(run))
    if not m:
        continue
    pol = m.group(2)
    pr = utilization(run, pol)
    us = [u for _, _, u, _ in pr]
    top = Counter(l for _, l, _, _ in pr).most_common(1)[0][0]
    dl = ryu_delays(run)
    u_med, d_med = st.median(us), st.median(dl)
    cong = d_med > 5
    ref = nc.get(os.path.basename(run))
    if DET and DET in os.path.basename(run):
        print("   rondas de %s (s, enlace, uso):" % os.path.basename(run)[16:], " ".join("%d:%d→%d:%.3f" % (t, l[0], l[1], u) for t, l, u, n in pr))
    ok = ""
    if ref:
        du = abs(float(ref["u_med"]) - u_med)
        dd = abs(float(ref["d155_med"]) - d_med)
        same_c = (ref["congested"] == "True") == cong
        worst["u_med"] = max(worst["u_med"], du)
        worst["d155"] = max(worst["d155"], dd)
        ok = "sí" if du < 1e-3 and dd < 0.05 and same_c else "NO"
        if ok == "NO":
            mism.append(os.path.basename(run))
    print("%-32s %6.3f %6.3f %3d %-8s %8.1f %3s | %20s %8s  %s" % (
        os.path.basename(run)[16:], u_med, max(us), sum(1 for x in pr if x[2] > 1.0), "%d→%d" % top, d_med,
        "*" if cong else "", ref["u_med"][:6] if ref else "-", ref["d155_med"][:8] if ref else "-", ok))
print("\nmayor diferencia con night_compare: uso %.4f, retardo 1,55 %.3f ms; corridas que no coinciden: %s"
      % (worst["u_med"], worst["d155"], ", ".join(mism) or "ninguna"))
