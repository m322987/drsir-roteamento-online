"""T71: resumen por corrida (validación) y holgura del oráculo; solo lee eval_log.csv y best.json."""
import csv
import collections
import json
import sys

ROOT = sys.argv[1]
RUNS = ["adv_r1_s0", "adv_r1_s1", "adv_r1_s2", "adv_r2_s0", "adv_r2_s1", "adv_r2_s2",
        "dqn_a_s0", "dqn_a_s1", "dqn_a_s2", "dqn_b_s0", "dqn_b_s1", "dqn_b_s2", "dqn_c_s0", "dqn_c_s1", "dqn_c_s2"]


def rows(run):
    return list(csv.DictReader(open("%s/%s/eval_log.csv" % (ROOT, run))))


def by(rs, pol, ep=None):
    return {(r["type"], r["scale"], r["item"]): r for r in rs
            if r["policy"] == pol and (ep is None or int(r["episode"]) == ep)}


print("%-10s %5s %7s %7s %9s %9s %11s" % ("corrida", "punto", "puntaje", "peor gr.", "peor int.", "+congest.", "saltos x"))
for run in RUNS:
    b = json.load(open("%s/%s/best.json" % (ROOT, run)))
    ep = b.get("best_episode", b.get("episode"))
    rs = rows(run)
    base = by(rs, "greedy_online", 0)
    dq = by(rs, "dqn", ep)
    grp = collections.defaultdict(lambda: [0.0, 0.0])
    for k in base:
        grp[k[:2]][0] += float(dq[k]["J"])
        grp[k[:2]][1] += float(base[k]["J"])
    ratios = {g: v[0] / v[1] for g, v in grp.items()}
    worst_int = max(float(dq[k]["J"]) / max(float(base[k]["J"]), 1e-12) for k in base)
    new_cong = sum(int(dq[k]["links_over_1"]) > 0 and int(base[k]["links_over_1"]) == 0 for k in base)
    hops = sum(int(dq[k]["extra_hops"]) for k in base) / sum(int(base[k]["extra_hops"]) for k in base)
    print("%-10s %5d %7.4f %7.4f %9.3f %9d %11.2f" % (run, ep, sum(ratios.values()) / len(ratios), max(ratios.values()),
                                                      worst_int, new_cong, hops))

rs = rows("adv_r1_s1")
base, orc, sp = by(rs, "greedy_online", 0), by(rs, "greedy_oracle", 0), by(rs, "shortest", 0)
print("\nIntervalos con algún enlace sobre 1 (de cuántos), por tipo y escala: base / oráculo / camino más corto")
for t in ("misma", "15min", "A", "pico"):
    parts = []
    for s in ("1.0", "2.0", "2.5", "3.0"):
        ks = [k for k in base if k[0] == t and k[1] == s]
        c = [sum(int(d[k]["links_over_1"]) > 0 for k in ks) for d in (base, orc, sp)]
        parts.append("%sx %d/%d/%d" % (s, *c))
    print("  %-6s (%d por escala)  %s" % (t, len(ks), "  ".join(parts)))
# ¿dónde se concentra la holgura del oráculo? 15min a 2.5x
ks = sorted((k for k in base if k[0] == "15min" and k[1] == "2.5"), key=lambda k: -(float(base[k]["J"]) - float(orc[k]["J"])))
tot = sum(float(base[k]["J"]) - float(orc[k]["J"]) for k in ks)
print("\n15min a 2.5x: ΣJ base %.1f, ΣJ oráculo %.1f; los 2 intervalos con más diferencia explican %.0f %% de ella" % (
    sum(float(base[k]["J"]) for k in ks), sum(float(orc[k]["J"]) for k in ks),
    100 * sum(float(base[k]["J"]) - float(orc[k]["J"]) for k in ks[:2]) / tot))
med = sorted(float(orc[k]["J"]) / float(base[k]["J"]) for k in ks)
print("  mediana por intervalo oráculo/base: %.4f" % med[len(med) // 2])
