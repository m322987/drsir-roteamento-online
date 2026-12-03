"""T72: la prueba de la 0.7.1 (2005-01-02, tabla de Daniela), desde test_log.csv de compare_online.py --test.
Todas las filas: sumas por grupo (DD90), intervalos con enlace sobre 1 (cuáles), peor intervalo y saltos de (d)."""
import csv
import collections
import statistics as st
import sys

TYPES = ("misma", "15min", "A", "pico")
SCALES = ("1.0", "2.0", "2.5", "3.0")
POLS = ("greedy_online", "greedy_oracle", "capacity", "shortest", "dqn_s0", "dqn_s1", "dqn_s2")

d = collections.defaultdict(dict)
for r in csv.DictReader(open(sys.argv[1])):
    d[r["policy"]][(r["type"], r["scale"], r["item"])] = r
base = d["greedy_online"]
assert all(set(d[p]) == set(base) for p in POLS), "las políticas no tienen los mismos intervalos"
groups = [(t, s) for t in TYPES for s in SCALES]
keys = {g: sorted(k for k in base if k[:2] == g) for g in groups}
J = lambda p, k: float(d[p][k]["J"])

print("1) ΣJ(política)/ΣJ(regla base) por grupo; al final, el puntaje DD90 (media de los 16 grupos)")
for half in (groups[:8], groups[8:]):
    print("%-14s" % "" + "".join("%11s" % ("%s %sx" % (t, s.rstrip("0").rstrip("."))) for t, s in half))
    for p in POLS:
        print("%-14s" % p + "".join("%11.4f" % (sum(J(p, k) for k in keys[g]) / sum(J("greedy_online", k) for k in keys[g])) for g in half))
print()
for p in POLS:
    sc = st.mean(sum(J(p, k) for k in keys[g]) / sum(J("greedy_online", k) for k in keys[g]) for g in groups)
    print("   puntaje DD90 %-14s %.4f" % (p, sc))

print("\n2) (d), las tres semillas: peor intervalo, intervalos distintos de la base, saltos extra, utilización máxima")
for p in ("dqn_s0", "dqn_s1", "dqn_s2"):
    rat = {k: J(p, k) / J("greedy_online", k) for k in base}
    worst = max(rat, key=rat.get)
    best = min(rat, key=rat.get)
    diff = [k for k in base if abs(rat[k] - 1) > 1e-9]
    cong_new = [k for k in base if int(d[p][k]["links_over_1"]) > 0 and int(base[k]["links_over_1"]) == 0]
    cong_gone = [k for k in base if int(d[p][k]["links_over_1"]) == 0 and int(base[k]["links_over_1"]) > 0]
    hp = sum(int(d[p][k]["extra_hops"]) for k in base), sum(int(base[k]["extra_hops"]) for k in base)
    mu = max(float(d[p][k]["max_util"]) - float(base[k]["max_util"]) for k in base)
    print("   %s: peor %.4f en %s; mejor %.4f en %s; %d de %d intervalos con J distinto; congestión nueva %d, "
          "evitada %d; saltos extra %d (base %d); máx. aumento de la utilización máxima %+.4f" % (
              p, rat[worst], "/".join(worst), rat[best], "/".join(best), len(diff), len(base), len(cong_new),
              len(cong_gone), hp[0], hp[1], mu))

print("\n3) Intervalos con algún enlace sobre 1: base / oráculo / capacidad / camino más corto (de cuántos)")
for g in groups:
    c = [sum(int(d[p][k]["links_over_1"]) > 0 for k in keys[g]) for p in ("greedy_online", "greedy_oracle", "capacity", "shortest")]
    print("   %-6s %sx  %2d / %2d / %2d / %2d  (de %d)" % (g[0], g[1], *c, len(keys[g])))

print("\n4) 15min a 3x, intervalo por intervalo: J y utilización máxima (base | oráculo | capacidad); * = algún enlace sobre 1")
for k in keys[("15min", "3.0")]:
    cells = []
    for p in ("greedy_online", "greedy_oracle", "capacity"):
        x = d[p][k]
        cells.append("%9.1f %5.3f%s" % (float(x["J"]), float(x["max_util"]), "*" if int(x["links_over_1"]) > 0 else " "))
    print("   %s  %s" % (k[2], " | ".join(cells)))

print("\n5) misma y 15min a 3x: ¿la base satura los mismos intervalos que el oráculo?")
for t in ("misma", "15min", "A", "pico"):
    for s in ("2.5", "3.0"):
        ks = keys[(t, s)]
        sb = {k[2] for k in ks if int(base[k]["links_over_1"]) > 0}
        so = {k[2] for k in ks if int(d["greedy_oracle"][k]["links_over_1"]) > 0}
        sc_ = {k[2] for k in ks if int(d["capacity"][k]["links_over_1"]) > 0}
        print("   %-6s %sx  solo base %s | solo oráculo %s | capacidad y no base %s | base y no capacidad %s" % (
            t, s, sorted(sb - so), sorted(so - sb), sorted(sc_ - sb), sorted(sb - sc_)))

print("\n6) Dónde se concentra la holgura del oráculo (los 2 intervalos con más diferencia de J, por tipo a 2.5x y 3x)")
for t in TYPES:
    for s in ("2.5", "3.0"):
        ks = sorted(keys[(t, s)], key=lambda k: -(J("greedy_online", k) - J("greedy_oracle", k)))
        tot = sum(J("greedy_online", k) - J("greedy_oracle", k) for k in ks)
        if tot <= 0:
            print("   %-6s %sx  sin holgura" % (t, s))
            continue
        top = sum(J("greedy_online", k) - J("greedy_oracle", k) for k in ks[:2])
        print("   %-6s %sx  holgura %.1f de ΣJ base %.1f (%.1f %%); los 2 mayores intervalos: %.0f %% de ella" % (
            t, s, tot, sum(J("greedy_online", k) for k in ks), 100 * tot / sum(J("greedy_online", k) for k in ks), 100 * top / tot))
