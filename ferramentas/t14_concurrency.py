"""T14: qué fracción de la matriz está activa a la vez en el escenario A (lanzador de Daniela).
Uso: python3 -I t14_concurrency.py <corrida> <geant23_tm_from_iperf3.csv>
Lee solo los JSON de clientes de iperf3 y la tabla de matrices."""
import os
import statistics as st
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common as C  # noqa: E402

run, tmcsv = sys.argv[1], sys.argv[2]
m = C.matrix_of(run)
req = C.tm_rates(tmcsv, m)
total = sum(req.values())
flows = C.client_flows(run)
t_on, t_end = C.traffic_window(run)
act_f, act_h, act_b = {}, {}, {}
for s, d, t0, ivs in flows:
    for a, b, bps in ivs:
        sec = int(t0 + a)
        act_f[sec] = act_f.get(sec, 0) + 1
        act_h.setdefault(sec, set()).add(s)
        act_b[sec] = act_b.get(sec, 0.0) + bps
secs = [x for x in sorted(act_f) if t_on <= x <= t_end]
ff = [act_f[x] / len(req) for x in secs]
fb = [act_b[x] / total for x in secs]
hh = [len(act_h[x]) for x in secs]
# "régimen": los segundos en que ya arrancaron 5 hosts y aún no terminó el último
mid = [x for x in secs if t_on + 30 <= x <= t_end - 30]
fbm = [act_b[x] / total for x in mid]
print("%s  flujos %d  tráfico total pedido %.2f Mbit/s  ventana %d s" % (m, len(flows), total / 1e6, len(secs)))
print("  hosts origen activos: mediana %d, máx %d" % (st.median(hh), max(hh)))
print("  fracción de flujos activos: mediana %.2f, máx %.2f" % (st.median(ff), max(ff)))
print("  fracción del tráfico activo: mediana %.2f, máx %.2f; en régimen (n=%d) mediana %.2f" % (
    st.median(fb), max(fb), len(mid), st.median(fbm) if fbm else float("nan")))
