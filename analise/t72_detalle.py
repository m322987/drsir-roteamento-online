"""T72, detalle: intervalos que mueven las sumas (misma y 15min a 2.5x, A a 3x) y el intervalo A 01.0 donde (d) se aparta."""
import csv
import collections
import sys

d = collections.defaultdict(dict)
for r in csv.DictReader(open(sys.argv[1])):
    d[r["policy"]][(r["type"], r["scale"], r["item"])] = r
P = ("greedy_online", "greedy_oracle", "capacity", "dqn_s1")


def show(t, s, items=None, top=4):
    ks = sorted(k for k in d["greedy_online"] if k[:2] == (t, s))
    if items is None:   # los intervalos con mayor J de la base
        ks = sorted(ks, key=lambda k: -float(d["greedy_online"][k]["J"]))[:top]
    else:
        ks = [k for k in ks if k[2] in items]
    tot = {p: sum(float(d[p][k]["J"]) for k in d["greedy_online"] if k[:2] == (t, s)) for p in P}
    print("%s %sx (ΣJ: %s)" % (t, s, ", ".join("%s %.1f" % (p, v) for p, v in tot.items())))
    for k in ks:
        print("   %-5s " % k[2] + " | ".join("%s J %8.1f u %5.3f%s" % (p.split("_")[-1][:6], float(d[p][k]["J"]), float(d[p][k]["max_util"]),
                                                     "*" if int(d[p][k]["links_over_1"]) else " ") for p in P))


show("misma", "2.5")
show("15min", "2.5")
show("A", "3.0")
for s in ("1.0", "2.0", "2.5", "3.0"):
    k = ("A", s, "01.0")
    print("A %sx 01.0: " % s + "; ".join("%s J %.2f (saltos extra %s)" % (p, float(d[p][k]["J"]), d[p][k]["extra_hops"])
                                     for p in ("greedy_online", "greedy_oracle", "dqn_s0", "dqn_s1", "dqn_s2")))
# peso de los intervalos donde (d) semilla 1 se aparta más
b = d["greedy_online"]
rat = sorted(((float(d["dqn_s1"][k]["J"]) / float(b[k]["J"]), k) for k in b), reverse=True)[:5]
print("los 5 peores intervalos de dqn_s1:", "; ".join("%s %.3f (J base %.2f, ΣJ base del grupo %.1f)" % (
    "/".join(k), r, float(b[k]["J"]), sum(float(b[x]["J"]) for x in b if x[:2] == k[:2])) for r, k in rat))
