"""T81: réplica del lazo en línea con lo medido en la noche, para ver el efecto del arranque.

En el ciclo 1 la ventana de medición cubre solo los primeros ~7 s de tráfico (los clientes están arrancando): el
sistema decide con ~40 % de la demanda. Después, el umbral de estabilidad (1 % del costo J, DD80) frena las
correcciones menores que eso. Esta réplica usa la demanda medida que el sistema registró en cada ciclo
(online/decisions/NNN.json) y la misma clase Controller de flowsim, con tres variantes:
  A  como en la noche: umbral 0,01 desde el ciclo 1;
  B  arranque sin umbral: los ciclos 1 a 3 cambian sin umbral, después 0,01;
  C  sin decidir en el ciclo 1 (ventana incompleta): el ciclo 1 mantiene el camino por capacidad, después 0,01.
Para cada una: los ciclos en que cambia, el peor número de pares cambiados desde el ciclo 3 (estabilidad de DD84)
y el uso máximo por sentido en régimen (mediana de los ciclos 3 a 28, con la demanda medida de cada ciclo y el
enrutamiento en vigor durante su ventana).

Ojo: el Python del chat suma con compensación (V89); la réplica de A puede diferir de la noche en algún empate.

Uso: python3 -I t81_arranque.py <flowsim> <SDNapps_proac> <corrida> [<corrida> ...]
"""
import glob
import json
import os
import statistics as st
import sys

FLOWSIM, SDN = sys.argv[1:3]
sys.path.insert(0, FLOWSIM)
from flowsim import controller as K  # noqa: E402
from flowsim.net import Network  # noqa: E402

net = Network(SDN)


def max_util(routing, measured):
    load = {}
    for sd, bps in measured.items():
        p = routing[sd]
        for l in zip(p[:-1], p[1:]):
            load[l] = load.get(l, 0.0) + bps
    return max(x / net.cap[tuple(sorted(l))] for l, x in load.items())


def replay(cycles, variant, policy, model):
    ctl = K.Controller(net, policy, model=model, hop_penalty=0.01, stability=0.01)
    changes, worst_late, utils = [], 0, []
    for c, meas in cycles:
        in_force = dict(ctl.installed)
        if c >= 3:
            utils.append(max_util(in_force, meas))
        if variant == "C" and c == 1:
            ctl.hist = ([{sd: v for sd, v in meas.items() if v > 0}] + ctl.hist)[:K.HIST_N] if hasattr(K, "HIST_N") else ctl.hist
            continue
        ctl.stability = 0.0 if (variant == "B" and c <= 3) else 0.01
        before = dict(ctl.installed)
        ctl.cycle(meas)
        n = sum(1 for sd in before if before[sd] != ctl.installed[sd])
        if n:
            changes.append("c%d(%dp)" % (c, n))
            if c >= 3:
                worst_late = max(worst_late, n)
    return changes, worst_late, st.median(utils)


for run in sys.argv[3:]:
    files = sorted(glob.glob(os.path.join(run, "online/decisions/*.json")))
    cycles = []
    for f in files:
        rec = json.load(open(f))
        meas = {tuple(map(int, k.split("-"))): float(v) for k, v in rec["medidos"].items() if float(v) > 0}
        cycles.append((rec["ciclo"], meas))
    info = open(os.path.join(run, "run_info.txt")).read()
    policy = K.ADV if "POLICY=ipa" in info or "_ipa_" in os.path.basename(run) else K.BASE
    model = None
    if policy == K.ADV:
        model = os.path.join(FLOWSIM, "runs/n07/adv_r1_s1/model_ep2.npz")
    name = os.path.basename(run)[16:]
    for v in ("A", "B", "C"):
        ch, wl, u = replay(cycles, v, policy, model)
        print("%-16s %s  cambios: %-28s peor desde el ciclo 3: %3d pares  uso máx. en régimen: %.3f" % (name, v, " ".join(ch), wl, u))
