"""Fase 3, compuerta B: ¿desaparecen las reglas de entrada de los sentidos sin tráfico al final de la corrida?
Lee measure/counters.csv (una fila por regla y ronda) y logs/events.tsv de una corrida, y la matriz.
Para cada par ordenado: la última ronda en la que el switch de entrada informó su regla, en segundos desde el
lanzamiento de los clientes, y si su regla dejó de aparecer antes de la última ronda de la corrida."""
import csv
import sys

run, tm = sys.argv[1], sys.argv[2]
MATRIX = "IntraTM-2005-01-02-09-00"
rate = {}
for r in csv.DictReader(open(tm)):
    if r["matrix"] == MATRIX:
        rate[(int(r["src"]), int(r["dst"]))] = float(r["iperf_rate_kbps"])
t_cli = next(float(l.split("\t")[0]) for l in open(run + "/logs/events.tsv") if "client_01 launched" in l)
last = {}
last_round_t = 0.0
pkts = {}
for r in csv.DictReader(open(run + "/measure/counters.csv")):
    t = float(r["t_llegada"]) - t_cli
    p = (int(r["src"]), int(r["dst"]))
    last[p] = max(last.get(p, -1e9), t)
    last_round_t = max(last_round_t, t)
    pkts.setdefault(p, []).append((t, int(r["paquetes"])))
print("%s: última ronda a t = %.1f s desde el lanzamiento de los clientes" % (run.rstrip("/").split("/")[-1], last_round_t))
silent = set()
for (s, d), v in rate.items():
    pass
pairs = [(s, d) for s in range(1, 24) for d in range(1, 24) if s != d]
gap = lambda kbps: 1460 * 8 / (kbps * 1000.0)
def quiet(p):
    v = rate.get(p, 0)
    return v == 0 or gap(v) > 270
quiet_back = [p for p in pairs if rate.get(p, 0) > 0 and quiet((p[1], p[0]))]   # flujos con vuelta silenciosa
gone = sorted(p for p in pairs if last.get(p, -1e9) < last_round_t - 5)
print("reglas de entrada que dejan de aparecer antes del final: %d" % len(gone))
for p in gone[:60]:
    # último aumento de paquetes de esa regla
    seq = sorted(pkts.get(p, []))
    t_up = None
    for (t0, n0), (t1, n1) in zip(seq, seq[1:]):
        if n1 > n0:
            t_up = t1
    print("  %2d-%-2d última vez a t = %6.1f s; tasa de la matriz %8.3f kbit/s; último paquete nuevo visto a t = %s"
          % (p[0], p[1], last[p], rate.get(p, 0.0), "%.1f s" % t_up if t_up is not None else "nunca"))
back = sorted((d, s) for s, d in quiet_back)
print("sentidos de vuelta silenciosos de los %d flujos: %d; de ellos, desaparecen antes del final: %d"
      % (len(quiet_back), len(back), len([p for p in back if p in gone])))
