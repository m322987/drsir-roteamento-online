"""Carga del escenario B: la matriz completa a la vez, a la escala de Daniela (tasa de iperf3),
por el camino más corto de k_paths.json (acción 0). Estimación de flujos, sin pérdidas ni colas.
Uso: python3 -I b_load.py <SDNapps_proac> <geant23_tm_from_iperf3.csv>"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common as C  # noqa: E402

sdn, tmcsv = sys.argv[1], sys.argv[2]
cap = C.caps(sdn)
kp = C.kpaths(sdn)


def load(req, rule):
    """Carga por sentido (u, v) y por enlace con tx+rx (como mide Ryu)."""
    dirl = {}
    for (s, d), bps in req.items():
        if rule == "sentido":
            path = kp[str(s)][str(d)][0]
        else:  # instalación de DRSIR: s<d usa el inverso del camino de d->s
            path = kp[str(s)][str(d)][0] if s > d else list(reversed(kp[str(d)][str(s)][0]))
        for u, v in zip(path[:-1], path[1:]):
            dirl[(u, v)] = dirl.get((u, v), 0.0) + bps
    return dirl


print("matriz  pedido(Mbit/s)  regla      máx util. por sentido (enlace, cap)   sentidos>1  >0.8  máx tx+rx/cap (Ryu)")
for h in C.HOURS16:
    m = "IntraTM-2005-01-02-%s-00" % h
    req = C.tm_rates(tmcsv, m)
    for rule in ("sentido", "drsir"):
        dl = load(req, rule)
        util = {k: v / cap[tuple(sorted(k))] for k, v in dl.items()}
        kmax = max(util, key=util.get)
        both = {}
        for (u, v), x in dl.items():
            lk = tuple(sorted((u, v)))
            both[lk] = both.get(lk, 0.0) + x
        ryu = max(x / cap[lk] for lk, x in both.items())
        print("%s   %6.1f   %-8s   %5.2f  %-9s %5.2f Mbit/s   %3d   %3d   %5.2f" % (
            h, sum(req.values()) / 1e6, rule, util[kmax], "%d-%d" % kmax, cap[tuple(sorted(kmax))] / 1e6,
            sum(1 for x in util.values() if x > 1), sum(1 for x in util.values() if x > 0.8), ryu))
