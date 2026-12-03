"""T68b (25 nov): la regla para la noche 6b. En A a 1×, ¿cuánto
le cuesta a la regla base instalar a los 11 s (la vuelta de DRSIR, V13) frente a instalar de inmediato (2 s, DD91)?
Si es más de 1 %, el DRSIR con ajustes entra a la 6b en A. B a 1× (lo medido es lo que llega) no depende de la demora.
Uso: python3 -I t68b_demora_1x.py <flowsim> <SDNapps_proac> <carpeta TOTEM>"""
import glob
import os
import sys

FS, SDN, TOT = sys.argv[1:4]
sys.path.insert(0, FS)
from flowsim.net import Network  # noqa: E402
from flowsim.online import policy_greedy_hop, totem_times  # noqa: E402
from flowsim.online_eval import VAL_SEED, build_sets, eval_set  # noqa: E402
from flowsim.traffic import load_totem_xml  # noqa: E402

LAM = 0.01
net = Network(SDN)
files = sorted(glob.glob(os.path.join(TOT, "**", "IntraTM-*.xml"), recursive=True))
times = totem_times(files)
cache = {}


def load(t):
    if t not in cache:
        cache[t] = load_totem_xml(times[t])
    return cache[t]


print("T68b: la regla base en A, 9 de enero, 4 muestras por hora (96), lo mismo al azar para cada demora")
for scale in (1.0, 2.0):
    res = {}
    for delay in (1.0, 2.0, 11.0):
        sets = build_sets(times, load, "2005-01-09", VAL_SEED, 4, a_delay=delay)
        ev = eval_set(net, {"A": sets["A"]}, [scale], policy_greedy_hop(LAM), LAM, background="capacity")
        orc = eval_set(net, {"A": sets["A"]}, [scale], policy_greedy_hop(LAM), LAM, oracle=True)
        res[delay] = (sum(x["J"] for x in ev.values()), sum(x["J"] for x in orc.values()), len(ev),
                      sum(1 for x in ev.values() if x["links_over_1"] > 0))
    j2 = res[2.0][0]
    print("  %gx: " % scale + "; ".join("demora %g s: ΣJ %.2f (%d muestras, %d con enlace sobre 1), %+.2f %% frente a 2 s, "
                                       "%+.2f %% sobre la oráculo" % (d, r[0], r[2], r[3], 100 * (r[0] / j2 - 1),
                                                                      100 * (r[0] / r[1] - 1)) for d, r in res.items()))
    if scale == 1.0:
        c = 100 * (res[11.0][0] / j2 - 1)
        print("  REGLA (A a 1×): instalar a los 11 s cuesta %+.2f %% frente a 2 s -> %s" % (
            c, "la versión con ajustes ENTRA a la 6b en A (más de 1 %)" if c > 1.0 else "se declara (1 % o menos); la 6b queda en 64 corridas"))
