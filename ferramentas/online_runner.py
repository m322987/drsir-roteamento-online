"""El sistema propio en el lazo (fase 3; T56 y T74): reemplaza al agente de DRSIR con POLICY=online o ipa.

Uso (lo arranca run_drsir.sh desde SDNapps_proac, con DRSIR_RUN_DIR fijado, en el entorno drsir-rl):
  python -I -u online_runner.py --initial            escribe el camino por capacidad en drl_paths.json (DD88)
  python -I -u online_runner.py online               la voraz en línea (la regla base)
  python -I -u online_runner.py ipa --model <modelo.npz>    la IPA en línea: la red Q de ventaja sobre la regla
                                                     base, entrenada por iteración de políticas aproximada (DD94, D12)
Variables: FLOWSIM_DIR (~/masters/drsir/flowsim), STABILITY (0.01, DD80), HOP_PENALTY (0.01, DD57), ONLINE_CYCLES
(28), ONLINE_WAIT (15 s: lo más que espera una ronda nueva de medición), MONITOR_PERIOD (10 s, solo para el registro),
SKIP_FIRST (0; con 1, T81: no decide con la primera ventana con tráfico).

Cada ciclo empieza cuando pair_meter.py escribe una ronda nueva en measure/demand.json (DD77). Con esa demanda,
flowsim.controller decide (el mismo código de la evaluación del simulador), aplica el umbral de estabilidad y, si el
enrutamiento cambia, reemplaza drl_paths.json con un intercambio atómico. Con INSTALL_NOW=1 (rama drsir-ajustes) el
controlador lo instala apenas cambia (DD91); si no, en su vuelta. Imita además lo que deja el agente de DRSIR, para
que el análisis sea el mismo: 28 ciclos, stretch/<ciclo>_stretch.csv, las líneas "**<ciclo>**time remaining" y
episode_info.txt. Deja en online/: cycles.csv (una fila por ciclo) y decisions/<ciclo>.json (la demanda medida, las J
y el enrutamiento vigente), que usa loop_check.py para la compuerta B.
Tres ciclos seguidos sin ronda nueva de medición terminan la corrida con error: sin medición no hay sistema propio.
v2.13 (T81, V91): con SKIP_FIRST=1, la primera ventana con tráfico no se usa para decidir. Esa ventana está incompleta,
porque los clientes arrancan dentro de ella (en la noche de carga alta, ~40 % de la demanda), y con el umbral de
estabilidad la decisión que se toma con ella puede quedar fija. Se mantiene el enrutamiento vigente (al empezar, el
camino por capacidad) y la ventana entra en la historia, como en Controller.cycle. Después de una ventana sin tráfico,
la siguiente con tráfico vuelve a ser la primera. loop_check.py replica la misma regla.
"""
import argparse
import csv
import json
import os
import subprocess
import sys
import time

PERIOD = float(os.environ.get("MONITOR_PERIOD", "10"))
CYCLES = int(os.environ.get("ONLINE_CYCLES", "28"))
WAIT = float(os.environ.get("ONLINE_WAIT", "15"))
STABILITY = float(os.environ.get("STABILITY", "0.01"))
HOP = float(os.environ.get("HOP_PENALTY", "0.01"))
SKIP_FIRST = os.environ.get("SKIP_FIRST", "0") == "1"
FLOWSIM = os.path.expanduser(os.environ.get("FLOWSIM_DIR", "~/masters/drsir/flowsim"))
RUN_DIR = os.environ.get("DRSIR_RUN_DIR")
APP = os.getcwd()
MAX_MISSED = 3

sys.path.insert(0, FLOWSIM)
from flowsim import controller as K  # noqa: E402
from flowsim.net import Network  # noqa: E402


def hold_cycle(ctl, measured, hop):
    """T81: un ciclo sin decidir. Se mantiene lo instalado y la ventana medida entra en la historia (lo mismo que hace
    Controller.cycle al final), con la información de la ronda en el mismo formato."""
    j = K.routing_J(ctl.net, ctl.installed, measured, hop)
    ctl.hist = ([{sd: v for sd, v in measured.items() if v > 0}] + ctl.hist)[:K.HIST_N]
    return ctl.installed, {"J_instalado": j, "J_nuevo": j, "mejora": 0.0, "cambia": False, "pares_distintos": 0,
                           "n_medidos": sum(1 for v in measured.values() if v > 0), "n_agente": 0, "n_desvios": 0}


def atomic_json(path, obj, indent=None):
    tmp = path + ".tmp"
    with open(tmp, "w") as fh:
        json.dump(obj, fh, indent=indent, sort_keys=indent is None)
    os.replace(tmp, path)


def read_round(path):
    try:
        with open(path) as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return None


def wait_round(path, last, timeout, poll=0.05):
    """La primera ronda con número mayor que last, o None si no llega en timeout segundos."""
    t_end = time.time() + timeout
    while time.time() < t_end:
        p = read_round(path)
        if p is not None and p.get("ronda", 0) > last:
            return p
        time.sleep(poll)
    return None


def write_stretch(net, routing, cont):
    """El mismo cálculo que calc_all_stretch() de DRL_paths_threading.py (y que policy_runner.py), contra
    paths_weight.json."""
    base = json.load(open(os.path.join(APP, "RoutingGeant/DRL/dRSIR/23nodos/paths_weight.json")))
    with open(os.path.join(RUN_DIR, "stretch", "%d_stretch.csv" % cont), "w") as fh:
        w = csv.writer(fh, delimiter=",", quotechar="|", quoting=csv.QUOTE_MINIMAL)
        w.writerow(["src", "dst", "add_st", "mul_st"])
        for (s, d), p in sorted(routing.items()):
            b = base[str(s)][str(d)]
            w.writerow([s, d, float(len(p)) - float(len(b)), float(len(p)) / float(len(b))])


def flowsim_commit():
    try:
        return subprocess.run(["git", "-C", FLOWSIM, "rev-parse", "--short", "HEAD"], stdout=subprocess.PIPE,
                              stderr=subprocess.DEVNULL, universal_newlines=True, timeout=5).stdout.strip() or "?"
    except Exception:
        return "?"


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("policy", nargs="?", choices=("online", "ipa"))
    ap.add_argument("--initial", action="store_true")
    ap.add_argument("--model")
    a = ap.parse_args()
    if not RUN_DIR:
        sys.exit("falta DRSIR_RUN_DIR")
    net = Network(APP)
    drl = os.path.join(RUN_DIR, "drl_paths.json")
    if a.initial:
        atomic_json(drl, K.to_drl_paths(K.capacity_routing(net)), indent=2)
        print("[ONLINE] estado inicial: el camino por capacidad para los 506 pares (DD88)")
        return
    if a.policy is None:
        sys.exit("falta la política: online o ipa")
    pol = K.ADV if a.policy == "ipa" else K.BASE
    if pol == K.ADV and not a.model:
        sys.exit("ipa necesita --model")
    ctl = K.Controller(net, pol, model=a.model, hop_penalty=HOP, stability=STABILITY)
    out = os.path.join(RUN_DIR, "online")
    os.makedirs(os.path.join(out, "decisions"), exist_ok=True)
    print("Enter thread")
    print("[POLICY] %s" % a.policy)
    print("[ONLINE] política %s%s; umbral de estabilidad %g; castigo por saltos %g; flowsim %s (%s); %d ciclos; espera "
          "máxima por ronda %g s; primera ventana con tráfico: %s" % (
              "voraz en línea (regla base)" if pol == K.BASE else "IPA en línea", " (%s)" % a.model if a.model else "",
              STABILITY, HOP, FLOWSIM, flowsim_commit(), CYCLES, WAIT,
              "no se decide (SKIP_FIRST=1, T81)" if SKIP_FIRST else "se decide"), flush=True)
    fields = ["ciclo", "ronda", "t_ronda", "t_fin", "ms_desde_ronda", "ms_decision", "medidos", "agente", "desvios",
              "J_instalado", "J_nuevo", "mejora", "cambia", "pares_distintos"]
    fcsv = open(os.path.join(out, "cycles.csv"), "w", newline="")
    wcsv = csv.writer(fcsv)
    wcsv.writerow(fields)
    demand = os.path.join(RUN_DIR, "measure", "demand.json")
    cur = read_round(demand)
    last = cur["ronda"] if cur else 0      # el ciclo 1 usa la primera ronda que llegue después de arrancar
    times, missed = [], 0
    prev_traffic = False                   # T81: si la ventana anterior tuvo tráfico
    for cont in range(1, CYCLES + 1):
        p = wait_round(demand, last, WAIT)
        t0 = time.time()
        if p is None:
            missed += 1
            print("[ONLINE] %d: sin ronda nueva de medición en %g s; se mantiene el enrutamiento (%d seguidas)"
                  % (cont, WAIT, missed), flush=True)
            if missed >= MAX_MISSED:
                fcsv.close()
                sys.exit("[ONLINE] ERROR: %d ciclos seguidos sin medición (¿MEASURE=1? ¿pair_meter.py en ryu.log?)" % missed)
            write_stretch(net, ctl.installed, cont)
            times.append(0.0)
            wcsv.writerow([cont, last, "", "%.6f" % t0, "", 0, "", "", "", "", "", "", "sin_ronda", ""])
            continue
        missed = 0
        last = p["ronda"]
        measured = K.from_rates(p)
        skip = SKIP_FIRST and bool(measured) and not prev_traffic
        prev_traffic = bool(measured)
        routing, info = hold_cycle(ctl, measured, HOP) if skip else ctl.cycle(measured)
        if info["cambia"]:
            atomic_json(drl, K.to_drl_paths(routing), indent=2)
        t1 = time.time()
        write_stretch(net, routing, cont)
        t_st = time.time() - t1
        t_pol = t1 - t0
        times.append(t_pol)
        since = 1e3 * (t1 - p["t_escrito"])
        rec = {"ciclo": cont, "ronda": last, "t_ronda": p["t_escrito"], "t_fin": t1,
               "medidos": {"%d-%d" % sd: v for sd, v in sorted(measured.items())},
               "enrutamiento": {"%d-%d" % sd: q for sd, q in sorted(routing.items())}}
        rec.update({k: info[k] for k in ("J_instalado", "J_nuevo", "mejora", "cambia", "pares_distintos", "n_medidos",
                                         "n_agente", "n_desvios")})
        if skip:
            rec["ventana"] = "incompleta: no se decide (T81)"
        atomic_json(os.path.join(out, "decisions", "%03d.json" % cont), rec)
        wcsv.writerow([cont, last, "%.6f" % p["t_escrito"], "%.6f" % t1, "%.1f" % since, "%.1f" % (1e3 * t_pol),
                       info["n_medidos"], info["n_agente"], info["n_desvios"], "%.6f" % info["J_instalado"],
                       "%.6f" % info["J_nuevo"], "%.6f" % info["mejora"], int(info["cambia"]), info["pares_distintos"]])
        fcsv.flush()
        print("**" + str(cont) + "**time remaining drl and stretch", PERIOD - t_pol - t_st, flush=True)
        print("[ONLINE] %d: ronda %d; %d pares medidos (%d los decide la política, %d desvíos de la base); J instalada "
              "%.4f, nueva %.4f, mejora %.2f %%: %s (%d pares distintos); decidido en %.0f ms, %.0f ms desde la ronda"
              % (cont, last, info["n_medidos"], info["n_agente"], info["n_desvios"], info["J_instalado"],
                 info["J_nuevo"], 100 * info["mejora"], "CAMBIA" if info["cambia"] else
                 ("no se decide: primera ventana con tráfico, incompleta (T81)" if skip else "se mantiene"),
                 info["pares_distintos"], 1e3 * t_pol, since), flush=True)
    fcsv.close()
    with open(os.path.join(RUN_DIR, "episode_info.txt"), "a+") as fh:
        fh.write("Episodes: 0\nIterations: %d\nTime iteration: %s\n" % (CYCLES, json.dumps(times)))
    print("DRL-paths-thread ended", flush=True)


if __name__ == "__main__":
    main()
