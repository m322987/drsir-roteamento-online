"""T58: los enlaces de 1,55 Mbit/s en la hora 13 a 2x en B, por sistema, y su piso: la demanda de los pares cuyos
20 caminos candidatos cruzan todos ese enlace dirigido (ningún enrutamiento la puede sacar de ahí). Con 1502/1460."""
import sys
FLOWSIM, SDN, TM, MODEL, H = sys.argv[1:6]
sys.path.insert(0, FLOWSIM)
from flowsim import controller as K  # noqa: E402
from flowsim.net import Network  # noqa: E402
from flowsim.traffic import load_demands  # noqa: E402
FRAME = 1502.0 / 1460.0
net = Network(SDN)
dem = {sd: v * FRAME for sd, v in load_demands(TM, "IntraTM-2005-01-02-%s-00" % H, 2.0).items()}
meas = {sd: v for sd, v in dem.items() if v > 0}
routes = {"corto (orig)": net.effective_paths({sd: list(net.kpaths[sd][0]) for sd in net.pairs}, install="orig"),
          "capacidad": K.capacity_routing(net), "base": K.Controller(net, K.BASE).decide(meas)[0]}
slow = [l for l in net.dlinks if net.cap[tuple(sorted(l))] < 2e6]
def uses(p, l):
    return any((a, b) == l for a, b in zip(p[:-1], p[1:]))
print("hora %s a 2x, B; utilización por sentido de los enlaces de 1,55 Mbit/s (con la trama)" % H)
print("enlace   piso    " + "  ".join("%-12s" % k for k in routes))
for l in sorted(slow):
    cap = net.cap[tuple(sorted(l))]
    floor = sum(v for sd, v in dem.items() if v > 0 and all(uses(p, l) for p in net.kpaths[sd])) / cap
    us = []
    for k, r in routes.items():
        load = net.link_load(dem, r)
        us.append(load.get(l, 0.0) / cap)
    print("%2d->%-2d  %5.3f   " % (l[0], l[1], floor) + "  ".join("%-12.3f" % u for u in us))
