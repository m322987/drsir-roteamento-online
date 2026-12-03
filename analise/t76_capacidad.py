"""T76 (DD78): ¿entra el camino por capacidad a la noche de carga alta?

La regla, fijada antes: con el 9 de enero (validación) a la escala de carga alta (2x), el camino más corto por
capacidad entra si (1) no congestiona en ningún intervalo en que la voraz-oráculo no congestiona, y (2) su costo queda
dentro del 5 % del de ella en la mediana. Los conjuntos y la evaluación son los de compare_online.py y
train_online.py (build_sets con la semilla de validación, eval_set con oracle=True para las dos, que son rutas con
información perfecta), con la configuración de la noche n07 (config.json del modelo elegido).

La regla se aplica sobre los tipos de la compuerta C (misma, 15min y A); "pico" se reporta. Se muestra también por tipo.
Además: las 12 horas de prueba en que el camino más corto queda más cargado en el simulador a 2x (la única regla de
subconjunto, DD78), por si entra.

Uso: python3 -I t76_capacidad.py <flowsim> <SDNapps_proac> <carpeta TOTEM> <config.json> <tabla de Daniela>
"""
import glob
import json
import os
import statistics as st
import sys

FLOWSIM, SDN, TOTEM, CFG, TM = sys.argv[1:6]
sys.path.insert(0, FLOWSIM)
from flowsim.env import AssignEnv, policy_shortest, run_episode  # noqa: E402
from flowsim.net import Network  # noqa: E402
from flowsim.online import INSTALL_DELAY, policy_capacity, policy_greedy_hop, totem_times  # noqa: E402
from flowsim.online_eval import HOURS16, VAL_SEED, build_sets, eval_set, GATE_TYPES  # noqa: E402
from flowsim.traffic import load_demands, load_totem_xml  # noqa: E402

c0 = json.load(open(CFG))
HIGH = float(c0.get("high", 2.0))
lam = c0["hop_penalty"]
net = Network(SDN)
files = sorted(glob.glob(os.path.join(TOTEM, "**", "IntraTM-*.xml"), recursive=True))
times = totem_times(files)
cache = {}


def load(t):
    if t not in cache:
        cache[t] = load_totem_xml(times[t])
    return cache[t]


val = build_sets(times, load, c0["val_day"], VAL_SEED, c0["a_per_matrix"], smoke=c0.get("smoke", False),
                 a_delay=c0.get("a_delay", INSTALL_DELAY), with_hist=True)
print("validación %s, escala %gx; intervalos por tipo: %s" % (c0["val_day"], HIGH, {k: len(v) for k, v in val.items()}))
orc = eval_set(net, val, [HIGH], policy_greedy_hop(lam), lam, oracle=True)
cap = eval_set(net, val, [HIGH], policy_capacity(net), lam, oracle=True)
assert set(orc) == set(cap)

verdict = {}
for scope, types in (("tipos de la compuerta C (misma, 15min, A)", GATE_TYPES), ("misma", ("misma",)),
                     ("15min", ("15min",)), ("A", ("A",)), ("pico (se reporta)", ("pico",))):
    keys = sorted(k for k in orc if k[0] in types)
    new_cong = [k for k in keys if cap[k]["links_over_1"] > 0 and orc[k]["links_over_1"] == 0]
    cong_c = sum(1 for k in keys if cap[k]["links_over_1"] > 0)
    cong_o = sum(1 for k in keys if orc[k]["links_over_1"] > 0)
    r_cost = st.median(cap[k]["cost"] / orc[k]["cost"] for k in keys)
    r_J = st.median(cap[k]["J"] / orc[k]["J"] for k in keys)
    ok = not new_cong and r_cost <= 1.05
    verdict[scope] = ok
    print("%-44s n %3d | congestiona: capacidad %d, oráculo %d; capacidad sí y oráculo no: %d %s | "
          "mediana costo cap/oráculo %.4f (J %.4f) | %s" % (
              scope, len(keys), cong_c, cong_o, len(new_cong),
              ("(" + ", ".join("%s %s" % (k[0], k[1]) for k in new_cong[:6]) + (" ..." if len(new_cong) > 6 else "") + ")") if new_cong else "",
              r_cost, r_J, "cumple" if ok else "no cumple"))
print("\nREGLA DE DD78 (sobre los tipos de la compuerta C): el camino por capacidad %s a la noche"
      % ("ENTRA" if verdict["tipos de la compuerta C (misma, 15min, A)"] else "NO ENTRA"))

# las 12 horas de prueba más cargadas para el camino más corto a 2x (tabla de Daniela, B: toda la matriz a la vez)
rows = []
for h in HOURS16:
    env = AssignEnv(net, {h: load_demands(TM, "IntraTM-2005-01-02-%s-00" % h)}, scale=HIGH)
    r = run_episode(env, policy_shortest, h)
    rows.append((h, r["max_util"]))
rows.sort(key=lambda x: -x[1])
print("\nHoras de prueba por utilización máxima del camino más corto a %gx (simulador): %s" % (
    HIGH, ", ".join("%s (%.3f)" % x for x in rows)))
print("Las 12 más cargadas (solo si el camino por capacidad entra): %s" % ", ".join(sorted(h for h, _ in rows[:12])))
