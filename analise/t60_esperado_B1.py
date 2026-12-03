"""T59 (fase 6): lo esperado, hora por hora, para la 6b en B a 1x (las 16 horas), en el simulador.

Por hora y sistema: utilización máxima por sentido con la trama (1502/1460), el enlace, si pasa de 1, y la cota de
corte del nodo 14 (sus dos enlaces de 1,55 Mbit/s). Camino más corto con la instalación de DRSIR original ("orig"),
como corre en own-env-py3; camino por capacidad, regla base (voraz en línea) e IPA en línea, por sentido.
También el stretch en saltos de cada uno (ponderado por la demanda), que pesa en el retardo cuando nada congestiona.

Uso: python3 -I t59_esperado.py <flowsim> <SDNapps_proac> <tabla de Daniela> <modelo IPA .npz>
"""
import sys

FLOWSIM, SDN, TM, MODEL = sys.argv[1:5]
sys.path.insert(0, FLOWSIM)
from flowsim import controller as K  # noqa: E402
from flowsim.net import Network  # noqa: E402
from flowsim.traffic import load_demands  # noqa: E402

HOURS12 = ["00", "01", "03", "05", "07", "08", "09", "10", "11", "12", "13", "15", "17", "19", "21", "23"]
FRAME = 1502.0 / 1460.0
net = Network(SDN)
shortest = {sd: list(net.kpaths[sd][0]) for sd in net.pairs}
capacity = K.capacity_routing(net)
hops0 = {sd: len(net.kpaths[sd][0]) - 1 for sd in net.pairs}


def ev(routing, dem, install="dir"):
    eff = net.effective_paths(routing, install="orig") if install == "orig" else routing
    util = net.utilization(net.link_load(dem, eff))
    (l, u) = max(util.items(), key=lambda kv: kv[1])
    tot = sum(dem.values())
    stretch = sum(v * (len(eff[sd]) - 1) / hops0[sd] for sd, v in dem.items() if v > 0) / tot
    return u, l, stretch


print("hora | camino más corto (orig)     | camino por capacidad        | regla base (voraz en línea) | IPA en línea (desvíos) | cota del nodo 14")
for h in HOURS12:
    dem = {sd: v * FRAME for sd, v in load_demands(TM, "IntraTM-2005-01-02-%s-00" % h, 1.0).items()}
    meas = {sd: v for sd, v in dem.items() if v > 0}
    r_base, _ = K.Controller(net, K.BASE).decide(meas)
    r_ipa, info = K.Controller(net, K.ADV, model=MODEL).decide(meas)
    into14 = sum(v for (s, d), v in dem.items() if d == 14)
    cells = []
    for r, inst in ((shortest, "orig"), (capacity, "dir"), (r_base, "dir"), (r_ipa, "dir")):
        u, l, s = ev(r, dem, inst)
        cells.append("%.3f %s%d→%d st %.3f" % (u, "*" if u > 1 else " ", l[0], l[1], s))
    print("%s   | %-27s | %-27s | %-27s | %-22s | %.3f" % (h, cells[0], cells[1], cells[2], cells[3] + " (%d)" % info["n_desvios"],
                                                         into14 / 3.1e6))
print("* = pasa de 1 (por sentido). st = stretch en saltos frente al camino más corto, ponderado por la demanda.")
