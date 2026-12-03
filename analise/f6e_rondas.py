"""Diagnóstico de la 6e: ronda por ronda, el uso máximo con cada enrutamiento, la convención y el ponderado.
Uso: python3 -I f6e_rondas.py <SDNapps_proac de DRSIR> <carpeta con las corridas de la 6e>"""
import glob, json, os, sys
_AQUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(_AQUI, "..", "ferramentas")); sys.path.insert(1, os.path.join(_AQUI, "..", "simulador"))
import night_compare as nc
from flowsim.net import Network
net = Network(sys.argv[1])
E = sys.argv[2]
W = (20.0, 135.0)

def umax(routing, rates):
    load = {}
    for k, bps in rates.items():
        p = routing.get(tuple(map(int, k.split("-"))))
        if p is None or bps <= 0:
            continue
        for l in nc.path_links(p):
            load[l] = load.get(l, 0.0) + bps
    return max(x / net.cap[tuple(sorted(l))] for l, x in load.items()) if load else None

def show(pattern):
    run = glob.glob(os.path.join(E, "2026-*_" + pattern))[0]
    tc = nc.t_clients(run); tl = nc.timeline(run, net)
    rounds = [json.loads(x) for x in open(os.path.join(run, "measure/rounds.jsonl"))]
    # cuántos enrutamientos distintos y cuántos cambios en la ventana
    keyed = [(t - tc, json.dumps(sorted((str(k), v) for k, v in r.items()))) for t, r in tl]
    ids, seq = {}, []
    for t, k in keyed:
        ids.setdefault(k, len(ids)); seq.append((round(t, 1), ids[k]))
    print("\n###", os.path.basename(run), "- entradas del timeline:", len(tl), "- enrutamientos distintos:", len(ids))
    print("   timeline (s desde clientes, id):", " ".join("%s:%d" % x for x in seq if -5 <= x[0] <= 145))
    for prev, r in zip(rounds, rounds[1:]):
        a, b = prev["t_pedido"], r["t_pedido"]
        if not (W[0] <= b - tc <= W[1]):
            continue
        start = None
        for t0, routing in tl:
            if t0 <= a:
                start = routing
        segs = [(a, start)] + [(t0, routing) for t0, routing in tl if a < t0 < b]
        parts = []
        for i, (t0, routing) in enumerate(segs):
            t1 = segs[i + 1][0] if i + 1 < len(segs) else b
            k = json.dumps(sorted((str(x), y) for x, y in routing.items()))
            parts.append("id%d %.1fs u=%.3f" % (ids[k], t1 - t0, umax(routing, r["tasas_bps"])))
        print("   ronda %5.1f-%5.1f: %s" % (a - tc, b - tc, " | ".join(parts)))
    a_rows = {x["run"]: x for x in __import__("csv").DictReader(open(os.path.join(E, "f6e_analisis/A/noche_por_corrida.csv")))}
    x = a_rows.get(os.path.basename(run))
    if x:
        print("   a_compare: ponderado %s (máx %s, >1 %s de %s); convención %s" % (x["u_med"], x["u_max"], x["rounds_over"], x["rounds"], x["u_med_conv"]))

for p in sys.argv[1:]:
    show(p)
