"""T82: las pruebas de signo de la 6b recalculadas desde noche_por_corrida.csv, con la regla de DD100 (la hora de una
corrida que no cuenta es empate) y contando todas las corridas (sensibilidad). También el pico (máximo de las rondas),
que no estaba fijado antes. Uso: t82_signos.py <B/noche_por_corrida.csv> <A/noche_por_corrida.csv>"""
import csv, sys
from math import comb
TOL = {"u_med": 0.005, "u_max": 0.005, "delay": 0.05, "loss": 0.001}
p_sign = lambda k, n: sum(comb(n, i) for i in range(k, n + 1)) / 2.0 ** n
for sc, fn in zip(("B", "A"), sys.argv[1:3]):
    by = {}
    for r in csv.DictReader(open(fn)):
        by.setdefault(r["hour"], {})[r["system"]] = r
    for mode in ("regla", "todas"):
        print("== %s, %s" % (sc, "con la regla de DD100" if mode == "regla" else "contando todas las corridas (sensibilidad)"))
        for k in ("u_med", "congested", "loss", "delay", "u_max"):
            cnt, det = [0, 0, 0], []
            for h in sorted(by):
                i, d = by[h]["ipa"], by[h]["dr"]
                if mode == "regla" and not (i["valid"] == "True" and d["valid"] == "True"):
                    s = 0
                elif k == "congested":
                    a, b = i[k] == "True", d[k] == "True"
                    s = 0 if a == b else (1 if b else -1)
                else:
                    x, y = float(i[k]), float(d[k])
                    s = 1 if x < y - TOL[k] else (-1 if x > y + TOL[k] else 0)
                cnt[{1: 0, 0: 1, -1: 2}[s]] += 1
                det.append(h + {1: "+", 0: "=", -1: "-"}[s])
            print("   %-9s %2d-%2d-%2d  P = %.3f  %s" % (k, cnt[0], cnt[1], cnt[2], p_sign(cnt[0], 16), " ".join(det)))
