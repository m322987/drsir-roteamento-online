"""T51 (observaciones al hito 04, §3.2): el stretch de la noche 1 contado en nodos (como el código de DRSIR) y
en saltos.

Uso: python3 -I t51_stretch_saltos.py <tools del frente> <SDNapps_proac> <corrida> [<corrida> ...]

- El código de DRSIR escribe por ciclo stretch/<ciclo>_stretch.csv con add_st = len(elegido) − len(base) y
  mul_st = len(elegido) / len(base), donde los caminos son listas de nodos y la base es paths_weight.json.
  Es decir, mul_st = (h + 1) / (h0 + 1), con h saltos.
- Aquí: h0 = len(base) − 1, h = h0 + add_st, y el stretch en saltos es h / h0. Se comprueba antes que
  (h0 + 1 + add_st) / (h0 + 1) reproduce mul_st en cada fila.
- Mismos ciclos que paper_metrics.py (fotos dentro de la ventana de tráfico) y la misma media sin peso por demanda.

Lo esperado, escrito antes de correr (24 nov, 00:25) [Inf, observaciones §3.2]: la versión en saltos sube
nuestro DRSIR de ~1,05 a ~1,07–1,10 y acerca la razón frente al artículo (hoy 0,90), sin cerrarla.
"""
import csv
import glob
import json
import os
import statistics as st
import sys

TOOLS, SDN = sys.argv[1], sys.argv[2]
RUNS = sys.argv[3:]
sys.path.insert(0, TOOLS)
import common as C  # noqa: E402
import paper_metrics as PM  # noqa: E402

base = json.load(open(os.path.join(SDN, "RoutingGeant/DRL/dRSIR/23nodos/paths_weight.json")))
by_hour = {}
bad = rows = 0
for run in RUNS:
    t_on, t_end = C.traffic_window(run)
    inwin = lambda t: (t > t_on) and (t - 11 < t_end + 2)  # noqa: E731  (igual que paper_metrics.py)
    hour = os.path.basename(run)[-2:]
    nod, hop = [], []
    for fn in glob.glob(os.path.join(run, "stretch/*_stretch.csv")):
        if not inwin(os.path.getmtime(fn)):
            continue
        for r in csv.DictReader(open(fn)):
            s, d = r["src"], r["dst"]
            h0 = len(base[s][d]) - 1
            add, mul = float(r["add_st"]), float(r["mul_st"])
            rows += 1
            if abs((h0 + 1 + add) / (h0 + 1) - mul) > 1e-9:
                bad += 1
            nod.append(mul)
            hop.append((h0 + add) / h0)
    official = PM.one(run)[1]["tráfico"][0]
    by_hour.setdefault(hour, []).append((st.mean(nod), st.mean(hop), official))

print("comprobación: %d filas; mul_st reproducido desde paths_weight.json en todas salvo %d" % (rows, bad))
print("hora  corridas | stretch en nodos (paper_metrics) | en saltos | artículo (a ojo) | razón nodos | razón saltos")
rn, rh = [], []
for h in sorted(by_hour):
    v = by_hour[h]
    n = st.mean(x[0] for x in v)
    hp = st.mean(x[1] for x in v)
    off = st.mean(x[2] for x in v)
    assert abs(n - off) < 1e-9, (h, n, off)
    a = PM.ART[h][0]
    rn.append(n / a)
    rh.append(hp / a)
    print("  %s     %d     |        %.3f                     |   %.3f   |      %.3f       |    %.3f    |    %.3f" % (
        h, len(v), n, hp, a, n / a, hp / a))
print("mediana de la razón nosotros/artículo: en nodos %.3f [%.3f; %.3f]; en saltos %.3f [%.3f; %.3f]" % (
    st.median(rn), min(rn), max(rn), st.median(rh), min(rh), max(rh)))
print("horas por debajo del artículo: en nodos %d de %d; en saltos %d de %d" % (
    sum(1 for x in rn if x < 1), len(rn), sum(1 for x in rh if x < 1), len(rh)))
