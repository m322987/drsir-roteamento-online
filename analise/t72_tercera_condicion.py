"""Compuerta C, tercera condición (P6): por tipo, intervalos en que el camino más corto pasa de 1, y en cuántos de
esos (d) y la regla base también. Validación (decide, 9 de enero a 2×, modelo del controlador) y prueba (informa)."""
import csv
import sys

def rows(path, ep=None):
    out = {}
    for r in csv.DictReader(open(path)):
        pol = r["policy"]
        if ep is not None:
            if (pol == "dqn" and int(r["episode"]) != ep) or (pol != "dqn" and int(r["episode"]) != 0):
                continue
        out[(pol, r["type"], r["scale"], r["item"])] = int(r["links_over_1"]) > 0
    return out

val = rows(sys.argv[1] + "/adv_r1_s1/eval_log.csv", ep=2)
tst = rows(sys.argv[2])
for name, d, pol_d, pol_b in (("validación (decide)", val, "dqn", "greedy_online"), ("prueba (informa)", tst, "dqn_s1", "greedy_online")):
    print(name)
    for sc in ("2.0", "2.5", "3.0"):
        parts = []
        for t in ("misma", "15min", "A"):
            sp = [k[3] for k, v in d.items() if k[0] == "shortest" and k[1] == t and k[2] == sc and v]
            dd = sum(1 for i in sp if d[(pol_d, t, sc, i)])
            bb = sum(1 for i in sp if d[(pol_b, t, sc, i)])
            parts.append("%s: camino más corto %d; ahí (d) %d y la regla base %d" % (t, len(sp), dd, bb))
        print("  %sx  %s" % (sc, " | ".join(parts)))
