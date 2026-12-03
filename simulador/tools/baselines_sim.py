"""Referencias que no aprenden en el entorno de asignación del simulador, a varias escalas.
Sirve para saber cuánto margen de mejora hay sobre el camino más corto (escenario de estrés, T24) y
como punto de comparación de la DQN.

Uso: python3 -I baselines_sim.py <SDNapps_proac> <tabla.csv> [escala ...]
"""
import os
import statistics as st
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from flowsim.env import AssignEnv, make_policy_random, policy_greedy, policy_shortest, run_episode  # noqa: E402
from flowsim.net import Network  # noqa: E402
from flowsim.traffic import load_demands  # noqa: E402

HOURS16 = ["00", "01", "03", "05", "07", "08", "09", "10", "11", "12", "13", "15", "17", "19", "21", "23"]


def main():
    sdn, tm = sys.argv[1], sys.argv[2]
    scales = [float(x) for x in sys.argv[3:]] or [1.0, 1.7, 2.5]
    net = Network(sdn)
    mats = {h: load_demands(tm, "IntraTM-2005-01-02-%s-00" % h) for h in HOURS16}
    pols = [("camino más corto", policy_shortest), ("voraz (menor aumento de costo)", policy_greedy),
            ("al azar", make_policy_random(1))]
    for sc in scales:
        env = AssignEnv(net, mats, scale=sc)
        print("\n== Escala %.2fx (16 matrices, todas las demandas a la vez)" % sc)
        print("política                         costo medio   util. máx (mediana / peor)  enlaces >0,8  >1  pérdida fluido %  stretch")
        res = {}
        for name, pol in pols:
            rr = [run_episode(env, pol, h) for h in HOURS16]
            res[name] = rr
            print("%-32s %10.1f   %5.2f / %5.2f               %5.1f   %4.1f   %7.3f       %5.3f" % (
                name, st.mean(r["cost"] for r in rr), st.median(r["max_util"] for r in rr), max(r["max_util"] for r in rr),
                st.mean(r["links_over_0.8"] for r in rr), st.mean(r["links_over_1"] for r in rr),
                st.mean(r["loss_fluid_pct"] for r in rr), st.mean(r["stretch_hops"] for r in rr)))
        sp, gr = res["camino más corto"], res["voraz (menor aumento de costo)"]
        imp = [100 * (1 - g["cost"] / s["cost"]) for s, g in zip(sp, gr)]
        print("voraz frente a camino más corto: costo %.1f %% menor (mediana; de %.1f a %.1f %%)" % (st.median(imp), min(imp), max(imp)))


if __name__ == "__main__":
    main()
