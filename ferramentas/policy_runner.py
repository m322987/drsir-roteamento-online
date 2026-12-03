"""Políticas de referencia que no aprenden, en lugar del agente de DRSIR (nivel 3, V30; DD37).

Uso (lo arranca run_drsir.sh con POLICY=shortest o POLICY=argmin, desde SDNapps_proac y con
DRSIR_RUN_DIR fijado, en el entorno drsir-agent):
  python -u policy_runner.py <shortest|argmin|file> <tools> [<archivo de caminos>]

Imita el ciclo de DRL_paths_threading.py para que todo lo demás sea igual (examen fijo):
- 28 ciclos; en cada uno escribe drl_paths.json (mismo formato: drl_paths[src][dst] = [camino]) y
  stretch/<ciclo>_stretch.csv (mismo cálculo, contra paths_weight.json), y duerme lo que falte de
  MONITOR_PERIOD; escribe en la salida "**<ciclo>**time remaining drl and stretch <s>" como el agente.
- Al final escribe episode_info.txt con "Time iteration: [...]" (tiempo de cálculo de cada ciclo).
Políticas:
- shortest: el camino 0 de k_paths.json para cada par (el más corto en saltos).
- file: los caminos de un archivo con el formato de drl_paths.json (por ejemplo, routing_<hora>_x<escala>.json
  de flowsim/tools/train_dqn.py: el sistema propio evaluado en emulación). Fijos durante toda la corrida.
- argmin: para cada par, el camino de menor costo según la foto vigente (paths_metrics.json), con el
  mismo costo que el entorno de DRSIR (environment_test_23nodes.Environment, la misma lectura con D4).
  En empates, el de menor índice, como np.argmin.
La instalación la hace el controlador como siempre (con su recorrido de pares, salvo AJUSTE_INSTALL=dir).
"""
import csv
import json
import os
import sys
import time

POLICY = sys.argv[1]
if POLICY not in ("shortest", "argmin", "file"):
    raise SystemExit("política desconocida: %s" % POLICY)
APP = os.getcwd()
sys.path.insert(0, APP)
sys.path.insert(0, os.path.join(APP, "RoutingGeant/DRL/dRSIR/23nodos"))
import setting  # noqa: E402

NUM_NODES = 23
CYCLES = 28
kdir = os.path.join(setting.BASE_DIR, "RoutingGeant/DRL/dRSIR/%dnodos" % NUM_NODES)
k_paths = json.load(open(os.path.join(kdir, "k_paths.json")))
paths_base = json.load(open(os.path.join(kdir, "paths_weight.json")))
if POLICY == "argmin":
    import environment_test_23nodes  # noqa: E402  (importa agent y TensorFlow, como el agente)
FIXED = None
if POLICY == "file":
    _f = json.load(open(sys.argv[3]))
    FIXED = {int(s): {int(d): [list(map(int, _f[s][d][0]))] for d in _f[s]} for s in _f}
    for s in range(1, NUM_NODES + 1):
        for d in range(1, NUM_NODES + 1):
            if s != d:
                p = FIXED[s][d][0]
                if p[0] != s or p[-1] != d:
                    raise SystemExit("archivo de caminos: el camino %d->%d no va de %d a %d" % (s, d, s, d))


def decide():
    if FIXED is not None:
        return FIXED
    drl = {}
    if POLICY == "argmin":
        env = environment_test_23nodes.Environment()
        rew = env.rewards_dic
    for s in range(1, NUM_NODES + 1):
        drl[s] = {}
        for d in range(1, NUM_NODES + 1):
            if s == d:
                continue
            if POLICY == "shortest":
                a = 0
            else:
                c = rew[str(s)][str(d)]
                a = min(range(len(c)), key=lambda i: (c[i], i))
            drl[s][d] = [k_paths[str(s)][str(d)][a]]
    return drl


def write_stretch(drl, cont):
    """Mismo cálculo que calc_all_stretch() de DRL_paths_threading.py."""
    with open(os.path.join(setting.RUN_DIR, "stretch", "%d_stretch.csv" % cont), "w") as fh:
        w = csv.writer(fh, delimiter=",", quotechar="|", quoting=csv.QUOTE_MINIMAL)
        w.writerow(["src", "dst", "add_st", "mul_st"])
        for s in range(1, NUM_NODES + 1):
            for d in range(1, NUM_NODES + 1):
                if s != d:
                    p, b = drl[s][d][0], paths_base[str(s)][str(d)]
                    w.writerow([s, d, float(len(p)) - float(len(b)), float(len(p)) / float(len(b))])


def main():
    print("Enter thread")
    print("[POLICY] %s" % POLICY)
    times = []
    for cont in range(1, CYCLES + 1):
        t = time.time()
        drl = decide()
        tmp = os.path.join(setting.RUN_DIR, "drl_paths.json.tmp")
        with open(tmp, "w") as fh:
            json.dump(drl, fh, indent=2)
        os.replace(tmp, os.path.join(setting.RUN_DIR, "drl_paths.json"))
        t_pol = time.time() - t
        t1 = time.time()
        write_stretch(drl, cont)
        t_st = time.time() - t1
        times.append(t_pol)
        sleep = setting.MONITOR_PERIOD - t_pol - t_st
        print("**" + str(cont) + "**time remaining drl and stretch", sleep, flush=True)
        time.sleep(sleep if sleep > 0 else 0.2)
    with open(os.path.join(setting.RUN_DIR, "episode_info.txt"), "a+") as fh:
        fh.write("Episodes: 0\nIterations: %d\nTime iteration: %s\n" % (CYCLES, json.dumps(times)))
    print("DRL-paths-thread ended")


main()
