"""T58 (fase 5): la hora de prueba más cargada para el camino más corto a 2x en B, y lo esperado por sistema.

B = todos los flujos a la vez, con tráfico constante. Las 16 horas de prueba son las de la tabla de Daniela.
Por hora y escala:
- camino más corto (k_paths[0]): por sentido ("dir", como en DD84) y con la instalación de DRSIR original
  ("orig": cada par instala también el sentido contrario por el mismo camino y gana la última instalación,
  switches registrados en orden ascendente), que es como corre la referencia en own-env-py3;
- camino por capacidad (DD88), por sentido;
- la regla base (voraz en línea) y la IPA en línea, con flowsim.controller, el mismo código del lazo.

En el lazo, lo medido es la tasa de la matriz por 1502/1460, porque el switch cuenta la trama. La regla se aplica
sin ese factor, en el simulador, como DD84 y DD78; lo esperado en emulación se calcula con él.

Uso: python3 -I t58_hora.py <flowsim> <SDNapps_proac> <tabla.csv> <modelo IPA .npz>
"""
import statistics as st
import sys

FLOWSIM, SDN, TM, MODEL = sys.argv[1:5]
sys.path.insert(0, FLOWSIM)
from flowsim import controller as K  # noqa: E402
from flowsim import cost as C  # noqa: E402
from flowsim.net import Network  # noqa: E402
from flowsim.traffic import load_demands  # noqa: E402

HOURS16 = ["00", "01", "03", "05", "07", "08", "09", "10", "11", "12", "13", "15", "17", "19", "21", "23"]
FRAME = 1502.0 / 1460.0
net = Network(SDN)
shortest = {sd: list(net.kpaths[sd][0]) for sd in net.pairs}
capacity = K.capacity_routing(net)


def evaluate(routing, dem, install="dir"):
    eff = net.effective_paths(routing, install=install) if install == "orig" else routing
    load = net.link_load(dem, eff)
    util = net.utilization(load)
    over = sorted(((u, v), x) for (u, v), x in util.items() if x > 1.0)
    return {"u": max(util.values()), "over": over, "J": C.network_cost(load, net.cap),
            "u155": max([x for (u, v), x in util.items() if net.cap[tuple(sorted((u, v)))] < 2e6] or [0.0])}


def base_and_ipa(dem_measured):
    r_base, _ = K.Controller(net, K.BASE).decide(dem_measured)
    r_ipa, info = K.Controller(net, K.ADV, model=MODEL).decide(dem_measured)
    return r_base, r_ipa, info


def caps_of(over):
    return ", ".join("%d-%d (%.2f Mbit/s, u %.3f)" % (u, v, net.cap[tuple(sorted((u, v)))] / 1e6, x) for (u, v), x in over)


print("Capacidades: %s" % sorted(set(c / 1e6 for c in net.cap.values())))
for scale in (2.0, 1.0):
    print("\n== Escala %gx, B (todos los flujos a la vez); utilización máxima por sentido, en el simulador (sin 1502/1460)" % scale)
    print("hora  demanda(Mbit/s)  corto(dir)  corto(orig)  capacidad  base   IPA   desvíos IPA  | corto: enlaces sobre 1")
    rows = []
    for h in HOURS16:
        dem = load_demands(TM, "IntraTM-2005-01-02-%s-00" % h, scale)
        r_base, r_ipa, info = base_and_ipa({sd: v for sd, v in dem.items() if v > 0})
        e = {"sp": evaluate(shortest, dem), "spo": evaluate(shortest, dem, "orig"), "cap": evaluate(capacity, dem),
             "base": evaluate(r_base, dem), "ipa": evaluate(r_ipa, dem)}
        rows.append((h, sum(dem.values()) / 1e6, e, info))
        print("%s    %7.2f         %6.3f      %6.3f      %6.3f   %6.3f %6.3f   %d           | %s" % (
            h, sum(dem.values()) / 1e6, e["sp"]["u"], e["spo"]["u"], e["cap"]["u"], e["base"]["u"], e["ipa"]["u"],
            info["n_desvios"], caps_of(e["sp"]["over"]) or "-"))
    n_sp = sum(1 for _, _, e, _ in rows if e["sp"]["over"])
    n_or = sum(1 for _, _, e, _ in rows if e["base"]["over"])
    print("horas con algún enlace sobre 1: camino más corto %d de 16; regla base %d de 16" % (n_sp, n_or))
    top = sorted(rows, key=lambda r: -r[2]["sp"]["u"])
    print("horas por utilización máxima del camino más corto: %s" % ", ".join("%s (%.3f)" % (r[0], r[2]["sp"]["u"]) for r in top))
    print("demanda total por hora, de mayor a menor: %s" % ", ".join("%s (%.1f)" % (r[0], r[1]) for r in sorted(rows, key=lambda r: -r[1])))

# lo esperado en emulación para la hora elegida (a 2x, con 1502/1460 en la medición y en la carga)
h = sorted(HOURS16, key=lambda x: -evaluate(shortest, load_demands(TM, "IntraTM-2005-01-02-%s-00" % x, 2.0))["u"])[0]
dem = {sd: v * FRAME for sd, v in load_demands(TM, "IntraTM-2005-01-02-%s-00" % h, 2.0).items()}
r_base, r_ipa, info = base_and_ipa({sd: v for sd, v in dem.items() if v > 0})
print("\n== La hora elegida: %s, a 2x en B, con la trama (1502/1460) en lo medido y en la carga" % h)
for name, r, inst in (("camino más corto, instalación de DRSIR original (own-env-py3)", shortest, "orig"),
                      ("camino más corto, por sentido", shortest, "dir"),
                      ("camino por capacidad", capacity, "dir"),
                      ("regla base (voraz en línea)", r_base, "dir"),
                      ("IPA en línea", r_ipa, "dir")):
    e = evaluate(r, dem, inst)
    print("%-62s u máx %.3f; u máx en enlaces de 1,55 Mbit/s %.3f; J %.1f; sobre 1: %s" % (
        name, e["u"], e["u155"], e["J"], caps_of(e["over"]) or "ninguno"))
print("IPA: desvíos de la regla base %d en %d decisiones de pares" % (info["n_desvios"], info["n_agente"]))
same = sum(1 for sd in r_base if r_base[sd] == r_ipa[sd])
print("IPA igual a la regla base en %d de %d pares" % (same, len(r_base)))
