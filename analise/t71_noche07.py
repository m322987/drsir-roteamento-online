"""T71: análisis de la noche de flowsim 0.7.1 a partir de los eval_log.csv (validación, 2005-01-09)."""
import csv
import collections
import sys

ROOT = sys.argv[1]
TYPES = ("misma", "15min", "A", "pico")
SCALES = ("1.0", "2.0", "2.5", "3.0")


def load(run, ep):
    """Filas de referencia (episodio 0) y de la DQN en el episodio ep, por (tipo, escala, ítem)."""
    out = collections.defaultdict(dict)
    for r in csv.DictReader(open("%s/%s/eval_log.csv" % (ROOT, run))):
        e = int(r["episode"])
        pol = r["policy"]
        if pol == "dqn" and e != ep:
            continue
        if pol != "dqn" and e != 0:
            continue
        out[pol][(r["type"], r["scale"], r["item"])] = r
    return out


def table(run, ep, label):
    d = load(run, ep)
    base = d["greedy_online"]
    print("\n%s (%s, punto %d)" % (label, run, ep))
    print("%-6s %-4s %8s %8s %8s | %22s | %18s | %s" % (
        "tipo", "esc", "DQN", "oráculo", "c.corto", "intervalos con enlace>1",
        "peor intervalo DQN", "saltos extra DQN/base"))
    tot = collections.Counter()
    for t in TYPES:
        for s in SCALES:
            keys = sorted(k for k in base if k[0] == t and k[1] == s)
            if not keys:
                continue
            J = {p: sum(float(d[p][k]["J"]) for k in keys) for p in ("dqn", "greedy_online", "greedy_oracle", "shortest")}
            over = {p: sum(int(d[p][k]["links_over_1"]) > 0 for k in keys) for p in ("dqn", "greedy_online", "shortest")}
            worst = max(float(d["dqn"][k]["J"]) / max(float(base[k]["J"]), 1e-12) for k in keys)
            eh = (sum(int(d["dqn"][k]["extra_hops"]) for k in keys), sum(int(base[k]["extra_hops"]) for k in keys))
            for p in J:
                tot[p] += J[p]
            print("%-6s %-4s %8.4f %8.4f %8.3f | base %2d  DQN %2d  c.c. %2d | %18.4f | %d/%d" % (
                t, s, J["dqn"] / J["greedy_online"], J["greedy_oracle"] / J["greedy_online"],
                J["shortest"] / J["greedy_online"], over["greedy_online"], over["dqn"], over["shortest"],
                worst, eh[0], eh[1]))
    return d


if __name__ == "__main__":
    table("adv_r1_s1", 2, "(d) ronda 1, elegida")
    table("adv_r1_s0", 6, "(d) ronda 1, semilla 0")
    table("dqn_b_s0", 2625, "(b) Q directa, la mejor de (a)/(b)/(c)")
