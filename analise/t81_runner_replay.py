"""T81: el online_runner.py de verdad (v2.13, SKIP_FIRST=1) con las ventanas que midió la noche.

Para cada corrida de la noche: arranca online_runner.py en una carpeta temporal y le escribe, ronda por ronda, la
demanda que el sistema registró en cada ciclo (online/decisions/NNN.json). Después lee lo que decidió (cycles.csv y
decisions/) y da los ciclos en que cambió, el peor número de pares cambiados desde el ciclo 3 y el uso máximo por
sentido en régimen (ciclos 3 a 28), para compararlos con la variante C de t81_arranque.py.

Uso: python3 -I t81_runner_replay.py <tools> <flowsim> <SDNapps_proac> <modelo.npz> <corrida> [<corrida> ...]
"""
import csv
import glob
import json
import os
import shutil
import statistics as st
import subprocess
import sys
import tempfile
import time

TOOLS, FLOWSIM, SDN, MODEL = sys.argv[1:5]
sys.path.insert(0, FLOWSIM)
from flowsim.net import Network  # noqa: E402

net = Network(SDN)


def max_util(routing, measured):
    load = {}
    for sd, bps in measured.items():
        p = routing[sd]
        for l in zip(p[:-1], p[1:]):
            load[l] = load.get(l, 0.0) + bps
    return max(x / net.cap[tuple(sorted(l))] for l, x in load.items())


def write_round(run, n, rates):
    t = time.time()
    p = {"ronda": n, "t_pedido": t - 0.03, "t_escrito": t, "llegadas": {}, "switches_pedidos": 23,
         "switches_respondieron": 23, "tasas_bps": rates, "sin_tasa": [], "notas": {"ok": len(rates)}}
    tmp = os.path.join(run, "measure", "demand.json.tmp")
    json.dump(p, open(tmp, "w"))
    os.replace(tmp, os.path.join(run, "measure", "demand.json"))


for night in sys.argv[5:]:
    name = os.path.basename(night.rstrip("/"))
    pol = "ipa" if "_ipa_" in name else "online"
    recs = [json.load(open(f)) for f in sorted(glob.glob(os.path.join(night, "online/decisions/*.json")))]
    tmp = tempfile.mkdtemp(prefix="t81_")
    run = os.path.join(tmp, name)
    for d in ("stretch", "measure", "logs"):
        os.makedirs(os.path.join(run, d))
    env = dict(os.environ, DRSIR_RUN_DIR=run, FLOWSIM_DIR=FLOWSIM, PYTHONDONTWRITEBYTECODE="1", STABILITY="0.01",
               HOP_PENALTY="0.01", SKIP_FIRST="1", ONLINE_CYCLES=str(len(recs)), ONLINE_WAIT="5")
    subprocess.run([sys.executable, "-I", os.path.join(TOOLS, "online_runner.py"), "--initial"], cwd=SDN, env=env,
                   check=True, stdout=subprocess.DEVNULL)
    args = [sys.executable, "-I", "-u", os.path.join(TOOLS, "online_runner.py"), pol] + (["--model", MODEL] if pol == "ipa" else [])
    proc = subprocess.Popen(args, cwd=SDN, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, universal_newlines=True)
    time.sleep(1.5)
    done = 0
    for n, r in enumerate(recs, 1):
        write_round(run, n, r["medidos"])
        t_end = time.time() + 5
        while time.time() < t_end:                     # espera a que el ciclo n termine antes de la ronda siguiente
            if len(glob.glob(os.path.join(run, "online/decisions/*.json"))) >= n:
                break
            time.sleep(0.02)
    log = proc.communicate(timeout=120)[0]
    rows = list(csv.DictReader(open(os.path.join(run, "online", "cycles.csv"))))
    dec = [json.load(open(f)) for f in sorted(glob.glob(os.path.join(run, "online/decisions/*.json")))]
    changes = ["c%s(%sp)" % (r["ciclo"], r["pares_distintos"]) for r in rows if r["cambia"] == "1"]
    late = max([int(r["pares_distintos"]) for r in rows if r["cambia"] == "1" and int(r["ciclo"]) >= 3] or [0])
    utils = []
    for k in range(2, len(dec)):                       # ciclos 3 a 28: la ventana k con lo vigente desde el ciclo k-1
        rt = {tuple(map(int, s.split("-"))): v for s, v in dec[k - 1]["enrutamiento"].items()}
        meas = {tuple(map(int, s.split("-"))): float(v) for s, v in recs[k]["medidos"].items() if float(v) > 0}
        utils.append(max_util(rt, meas))
    skipped = [d["ciclo"] for d in dec if "ventana" in d]
    print("%-16s código %d; ciclos %d; sin decidir: %s; cambios: %-12s peor desde el ciclo 3: %d pares; uso máx. en régimen %.3f"
          % (name[16:], proc.returncode, len(rows), skipped, " ".join(changes), late, st.median(utils)))
    shutil.rmtree(tmp)
