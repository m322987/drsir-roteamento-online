"""T64 (24 nov): el modelo del piloto (on_a_s0, mejor punto, episodio 750) con el 9 de enero, a 1×, 2×, 2,5× y 3×,
sin margen y con el margen δ; y la curva del piloto con el puntaje nuevo (media por tipo y escala de ΣJ/ΣJ voraz).

Uso: python3 -I t64_piloto_margen.py <flowsim> <SDNapps_proac> <carpeta TOTEM> <carpeta on_a_s0>

Margen δ (lista fijada antes de mirar): 0; 0,001; 0,003; 0,01; 0,03; 0,1. La DQN elige su mejor candidato solo si su Q
supera a la del candidato de la voraz en línea en más de δ; si no, elige el de la voraz. Todo con lo medido.
"""
import csv
import glob
import os
import statistics as st
import sys
from collections import defaultdict

import numpy as np

FS, SDN, TOT, RUN = sys.argv[1:5]
sys.path.insert(0, FS)
from flowsim.net import Network  # noqa: E402
from flowsim.online import NumpyScorer, OnlineAssignEnv, policy_greedy_hop, run_pair, totem_times  # noqa: E402
from flowsim.online_eval import VAL_SEED, build_sets  # noqa: E402
from flowsim.traffic import load_totem_xml  # noqa: E402

LAM = 0.01
DELTAS = [0.0, 0.001, 0.003, 0.01, 0.03, 0.1]
SCALES = [1.0, 2.0, 2.5, 3.0]
net = Network(SDN)
times = totem_times(sorted(glob.glob(os.path.join(TOT, "**", "IntraTM-*.xml"), recursive=True)))
val = build_sets(times, lambda t: load_totem_xml(times[t]), "2005-01-09", VAL_SEED, 2)
ns = NumpyScorer(os.path.join(RUN, "model_best.npz"))
greedy = policy_greedy_hop(LAM)
stats = defaultdict(lambda: [0, 0])   # (δ, tipo, escala) -> [decisiones distintas de la voraz, decisiones]


def margin_policy(delta, key):
    def pol(obs):
        q = ns.q(obs)
        ag, ad = greedy(obs), int(np.argmax(q))
        a = ad if q[ad] - q[ag] > delta else ag
        s = stats[key]
        s[0] += int(a != ag)
        s[1] += 1
        return a
    return pol


res = {}   # (pol, tipo, escala, id) -> resumen
for sc in SCALES:
    env = OnlineAssignEnv(net, scale=sc, hop_penalty=LAM)
    for typ, items in val.items():
        for iid, m, t in items:
            res[("greedy", typ, sc, iid)] = run_pair(env, greedy, m, t)
            for d in DELTAS:
                res[(d, typ, sc, iid)] = run_pair(env, margin_policy(d, (d, typ, sc)), m, t)

# 1. reproduce lo registrado en el equipo de Manuel (episodio 750, sin margen)
rows = list(csv.DictReader(open(os.path.join(RUN, "eval_log.csv"))))
logged = {(r["type"], float(r["scale"]), r["item"]): float(r["cost"]) for r in rows if r["policy"] == "dqn" and r["episode"] == "750"}
dev = max(abs(res[(0.0, k[0], k[1], k[2])]["cost"] - v) / v for k, v in logged.items())
print("1. NumpyScorer aquí frente a lo registrado con PyTorch (episodio 750, %d intervalos): diferencia relativa máxima "
      "de costo %.1e %s\n" % (len(logged), dev, "OK" if dev < 1e-4 else "-> NO REPRODUCE"))


def summary(pol, typ, sc):
    ks = [k[3] for k in res if k[0] == "greedy" and k[1] == typ and k[2] == sc]
    a = [res[(pol, typ, sc, i)] for i in ks]
    g = [res[("greedy", typ, sc, i)] for i in ks]
    med = st.median(x["cost"] / y["cost"] for x, y in zip(a, g))
    worst = max(x["cost"] / y["cost"] for x, y in zip(a, g))
    jsum = sum(x["J"] for x in a) / sum(y["J"] for y in g)
    over = sum(1 for x, y in zip(a, g) if x["links_over_1"] > 0 and y["links_over_1"] == 0)
    better = sum(1 for x, y in zip(a, g) if x["cost"] < 0.99 * y["cost"])
    return med, worst, jsum, over, better, len(ks)


print("2. Por tipo y carga: costo DQN/voraz en línea, mediana (peor); ΣJ/ΣJ voraz; intervalos con enlace sobre 1 que la voraz")
print("   no tiene; intervalos en que la DQN gana más de 1 %; fracción de decisiones distintas de la voraz.\n")
for d in DELTAS:
    print("δ = %g" % d)
    for typ in ("misma", "15min", "A"):
        parts = []
        for sc in SCALES:
            med, worst, jsum, over, better, n = summary(d, typ, sc)
            s = stats[(d, typ, sc)]
            parts.append("%gx %.4f (%.3f) J %.4f, +cong %d, gana %d/%d, dist %.1f %%" % (
                sc, med, worst, jsum, over, better, n, 100.0 * s[0] / max(1, s[1])))
        print("  %-6s %s" % (typ, " | ".join(parts)))
    score = st.mean(summary(d, typ, sc)[2] for typ in ("misma", "15min", "A") for sc in (1.0, 2.0))
    print("  puntaje nuevo (1× y 2×): %.4f\n" % score)

# 3. la curva del piloto con el puntaje nuevo, desde eval_log.csv
ref = {(r["type"], r["scale"], r["item"]): float(r["J"]) for r in rows if r["episode"] == "0" and r["policy"] == "greedy_online"}
by = defaultdict(lambda: defaultdict(lambda: [0.0, 0.0]))
for r in rows:
    if r["policy"] == "dqn":
        k = (r["type"], r["scale"], r["item"])
        acc = by[int(r["episode"])][(r["type"], r["scale"])]
        acc[0] += float(r["J"])
        acc[1] += ref[k]
print("3. Curva del piloto con el puntaje nuevo (media por tipo y escala de ΣJ DQN / ΣJ voraz en línea):")
print("   " + "; ".join("ep. %d %.4f" % (ep, st.mean(a / b for a, b in g.values())) for ep, g in sorted(by.items())))
