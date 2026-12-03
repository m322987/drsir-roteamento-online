"""T71: puntaje DD90 y medianas por intervalo de las referencias en la validación (para escribir lo esperado de la prueba)."""
import csv
import statistics as st
import sys

rs = list(csv.DictReader(open(sys.argv[1] + "/adv_r1_s1/eval_log.csv")))
pick = lambda pol, ep: {(r["type"], r["scale"], r["item"]): r for r in rs if r["policy"] == pol and int(r["episode"]) == ep}
base = pick("greedy_online", 0)
pols = {"oráculo": pick("greedy_oracle", 0), "camino más corto": pick("shortest", 0), "(d) elegida": pick("dqn", 2)}
groups = sorted({k[:2] for k in base}, key=lambda g: (("misma", "15min", "A", "pico").index(g[0]), float(g[1])))
for name, d in pols.items():
    sc = st.mean(sum(float(d[k]["J"]) for k in base if k[:2] == g) / sum(float(base[k]["J"]) for k in base if k[:2] == g)
                 for g in groups)
    meds = ["%s x%s %.3f" % (g[0], g[1].rstrip("0").rstrip("."), st.median(
        float(d[k]["J"]) / float(base[k]["J"]) for k in base if k[:2] == g)) for g in groups]
    print("%s: puntaje DD90 %.4f\n   medianas: %s" % (name, sc, "; ".join(meds)))
