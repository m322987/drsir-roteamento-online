"""Fase 2, paso 1 (DD84, DD86): pruebas de sanidad y elección de la carga alta, en el simulador.

Uso: python3 -I fase2_paso1.py <flowsim> <SDNapps_proac> <geant23_tm_from_iperf3.csv>

Lo esperado, escrito antes de correr (23 nov, 23:25; mensaje a Manuel de las 23:20):
- S1: la voraz-oráculo (env.policy_greedy, sin castigo) a las 09:00 de Daniela, a 1×, cuesta 11,03 (V61, V62).
- S2: la voraz-MA con la "anterior" igual a la verdadera da exactamente el costo de la voraz-oráculo, en las
  16 horas y las 4 escalas.
- S3: el evaluador de caminos (carga por sentido, pares sin decisión por el camino más corto) da el mismo costo
  que el entorno para la misma asignación.
- Carga alta [Inf]: a 1,7× solo la peor hora pasa de 1 con el camino más corto (V67), así que no llega a 4 de
  16. Lo más probable es 2×, si ahí la voraz-oráculo queda bajo 1 en las 16 horas; si no, 2,5× o el desempate.

Regla (DD84, fijada antes): en la grilla 1×, 1,7×, 2×, 2,5×, la escala más baja en que el camino más corto
tiene un enlace sobre 1 (por sentido) en al menos 4 de las 16 horas de prueba y la voraz-oráculo queda bajo 1
en las 16. Si ninguna cumple: la más alta en que la voraz-oráculo queda bajo 1 en las 16, declarando en
cuántas horas el camino más corto pasa de 1.
Declarado antes: la voraz-oráculo de la regla es la voraz con castigo de 0,01 por salto de más (el objetivo
del sistema, DD57); la voraz sin castigo se reporta al lado, para la continuidad con V61.
Escenario B en el simulador: todas las demandas a la vez. Instalación por sentido (DD30).
"""
import os
import sys

FLOWSIM, SDN, TM = sys.argv[1], sys.argv[2], sys.argv[3]
sys.path.insert(0, FLOWSIM)
import numpy as np  # noqa: E402
import flowsim.cost as C  # noqa: E402
from flowsim.env import AssignEnv, policy_greedy, run_episode  # noqa: E402
from flowsim.net import Network  # noqa: E402
from flowsim.traffic import load_demands  # noqa: E402

HOURS = ["00", "01", "03", "05", "07", "08", "09", "10", "11", "12", "13", "15", "17", "19", "21", "23"]
SCALES = [1.0, 1.7, 2.0, 2.5]
HOP = 0.01
net = Network(SDN)
true = {h: load_demands(TM, "IntraTM-2005-01-02-%s-00" % h) for h in HOURS}


def policy_greedy_hop(obs):
    """La voraz con el castigo del sistema: aumento de costo + 0,01 por salto de más (empate: menor índice)."""
    hops = obs["cand"][:, 0] * 10.0
    return int(np.argmin(obs["cand"][:, 5] + HOP * (hops - hops[0])))


def assign(dem, scale, policy):
    env = AssignEnv(net, {"m": dem}, scale=scale)
    out = run_episode(env, policy, "m")
    return dict(env.routing), out


def evaluate(routing, dem, scale):
    """Costo y uso por sentido de unos caminos frente a una demanda. Pares sin decisión: camino más corto."""
    load = {}
    for sd, v in dem.items():
        if v > 0:
            Network.add_path_load(load, routing.get(sd, net.kpaths[sd][0]), v * scale)
    util = [load.get(k, 0.0) / net.cap[k if k[0] < k[1] else (k[1], k[0])] for k in net.dlinks]
    return C.network_cost(load, net.cap), max(util), sum(1 for u in util if u > 1.0)


shortest = {sd: net.kpaths[sd][0] for sd in net.pairs}

# ---------------------------------------------------------------- sanidad
r09, o09 = assign(true["09"], 1.0, policy_greedy)
print("S1  voraz-oráculo sin castigo, 09:00, 1x: costo %.2f (esperado 11,03) -> %s" % (
    o09["cost"], "OK" if abs(o09["cost"] - 11.03) < 0.006 else "DIFERENTE"))
c_eval = evaluate(r09, true["09"], 1.0)[0]
print("S3  evaluador frente al entorno, misma asignación: %.6f frente a %.6f -> %s" % (
    c_eval, o09["cost"], "OK" if abs(c_eval - o09["cost"]) < 1e-6 * max(1, o09["cost"]) else "DIFERENTE"))
s2_bad = 0
for sc in SCALES:
    for h in HOURS:
        rt, o = assign(true[h], sc, policy_greedy_hop)       # oráculo
        rm, _ = assign(dict(true[h]), sc, policy_greedy_hop)  # "MA" con la anterior = la verdadera
        cm = evaluate(rm, true[h], sc)[0]
        if abs(cm - o["cost"]) > 1e-9 * max(1.0, o["cost"]):
            s2_bad += 1
print("S2  voraz-MA con anterior = verdadera frente a la oráculo: %d de %d casos distintos -> %s" % (
    s2_bad, len(SCALES) * len(HOURS), "OK" if s2_bad == 0 else "DIFERENTE"))

# ---------------------------------------------------------------- carga alta
print()
print("Carga alta (B en el simulador; uso máximo por sentido; '>1' = enlaces dirigidos sobre 1)")
res = {}
for sc in SCALES:
    print("\n== %.1fx" % sc)
    print("hora | camino más corto: uso máx  >1  costo | voraz-oráculo con castigo: uso máx  >1  costo | sin castigo: uso máx")
    rows = []
    for h in HOURS:
        cs, us, ns = evaluate(shortest, true[h], sc)
        _, og = assign(true[h], sc, policy_greedy_hop)
        _, op = assign(true[h], sc, policy_greedy)
        rows.append((h, us, ns, cs, og["max_util"], og["links_over_1"], og["cost"], op["max_util"]))
        print("  %s |   %.2f  %2d  %8.1f |   %.2f  %2d  %8.1f |   %.2f" % rows[-1])
    sp_hours = sum(1 for r in rows if r[1] > 1.0)
    or_ok = sum(1 for r in rows if r[4] < 1.0)
    res[sc] = (sp_hours, or_ok)
    print("  -> camino más corto sobre 1 en %d de 16 horas; voraz-oráculo bajo 1 en %d de 16" % (sp_hours, or_ok))

print()
ok = [sc for sc in SCALES if res[sc][0] >= 4 and res[sc][1] == 16]
if ok:
    print("REGLA DD84: carga alta = %.1fx (la más baja que cumple las dos condiciones)" % ok[0])
else:
    fit = [sc for sc in SCALES if res[sc][1] == 16]
    if fit:
        print("REGLA DD84 (desempate): ninguna escala cumple; carga alta = %.1fx, con el camino más corto sobre 1 en %d de 16 horas" % (
            fit[-1], res[fit[-1]][0]))
    else:
        print("REGLA DD84: ninguna escala deja a la voraz-oráculo bajo 1 en las 16 horas: decide Manuel")
