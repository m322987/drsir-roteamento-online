"""Lo esperado para A a 2× (y 3×), [simulador]: se reproduce el tráfico medido de A a 1× (la 6b) multiplicado por la
escala, ronda por ronda, con el mismo código de decisión que corre en el controlador (flowsim.controller.Controller).

- El tráfico: las rondas de medición (measure/rounds.jsonl) de la corrida de DRSIR de A a 1× de cada hora (las de la
  IPA tienen el mismo lanzador y el mismo orden; las tasas se repiten). Las tasas de cada ventana, por la escala.
- Los sistemas:
  sp   el camino más corto (camino 0 de k_paths), fijo: la referencia de DRSIR original en el simulador;
  cap  el camino por capacidad, fijo;
  on   la voraz en línea (Controller, regla base), con el umbral de 1 % y SKIP_FIRST (la primera ventana con tráfico no
       decide);
  ipa  la IPA en línea (Controller, método (d), model_ep2.npz), igual.
  En on e ipa, la decisión tomada al cerrar la ventana i se instala ~1 s después: la ventana i+1 se evalúa con 10 % del
  enrutamiento anterior y 90 % del nuevo (ponderado por tiempo, como la regla de A propuesta). También se da la cuenta
  con el enrutamiento vigente al empezar la ventana (la convención de DD100).
- Las medidas, en la ventana de A (rondas pedidas de 20 a 135 s desde el lanzamiento de los clientes):
  u_med (mediana del uso máximo por sentido), u_media, u_pico, rondas > 1; y en los enlaces de 1,55 Mbit/s,
  la mediana de su uso máximo por ronda y las rondas sobre 1.
Uso: python3 -I sim_A_replay.py <flowsim> <SDNapps_proac> <carpeta de la 6b> <modelo .npz> <salida.csv> [escalas]
"""
import csv
import glob
import json
import os
import statistics as st
import sys

FLOWSIM, SDN, BASE_DIR, MODEL, OUT = sys.argv[1:6]
SCALES = [float(x) for x in (sys.argv[6].split(",") if len(sys.argv) > 6 else ["2", "3"])]
sys.path.insert(0, FLOWSIM)
from flowsim.net import Network  # noqa: E402
from flowsim.controller import Controller, capacity_routing  # noqa: E402

WIN = (20.0, 135.0)
HOURS = ["00", "01", "03", "05", "07", "08", "09", "10", "11", "12", "13", "15", "17", "19", "21", "23"]
net = Network(SDN)
SLOW = {l for l in net.cap if net.cap[l] < 2e6}


def t_clients(run):
    for l in open(os.path.join(run, "logs/events.tsv")):
        if "client_01 launched" in l:
            return float(l.split("\t")[0])
    raise ValueError(run)


def rounds_of(run, scale):
    tc = t_clients(run)
    out = []
    for x in open(os.path.join(run, "measure/rounds.jsonl")):
        r = json.loads(x)
        rates = {}
        for k, v in r["tasas_bps"].items():
            if v > 0:
                s, d = map(int, k.split("-"))
                rates[(s, d)] = float(v) * scale
        out.append((r["t_pedido"] - tc, rates))
    return out


def util(rates, mix):
    """Uso máximo por sentido (todos los enlaces y los de 1,55) con una mezcla [(peso, enrutamiento)]."""
    load = {}
    for sd, v in rates.items():
        for w, rt in mix:
            p = rt[sd]
            for a, b in zip(p[:-1], p[1:]):
                load[(a, b)] = load.get((a, b), 0.0) + w * v
    if not load:
        return 0.0, 0.0
    us = {l: x / net.cap[tuple(sorted(l))] for l, x in load.items()}
    return max(us.values()), max([u for l, u in us.items() if tuple(sorted(l)) in SLOW] or [0.0])


def summarize(series):
    w = [(u, s) for t, u, s in series if WIN[0] <= t <= WIN[1]]
    us = [u for u, _ in w]
    ss = [s for _, s in w]
    return {"u_med": st.median(us), "u_media": st.mean(us), "u_pico": max(us), "rondas_sobre_1": sum(u > 1 for u in us),
            "lento_med": st.median(ss), "lento_rondas_sobre_1": sum(s > 1 for s in ss), "rondas": len(us)}


def run_fixed(rounds, routing):
    return [(t, *util(r, [(1.0, routing)])) for t, r in rounds]


def run_online(rounds, ctrl, delay_frac=0.1):
    weighted, conv = [], []
    first_seen = False
    prev_rates = None
    for i, (t, rates) in enumerate(rounds):
        if i > 0:
            # la ventana i se evalúa con lo decidido al cerrar la i-1 (mezcla por tiempo) y con la convención
            weighted.append((t, *util(rates, [(delay_frac, before), (1 - delay_frac, after)])))
            conv.append((t, *util(rates, [(1.0, before)])))
        before = dict(ctrl.installed)
        if rates and not first_seen:
            first_seen = True          # SKIP_FIRST=1: la primera ventana con tráfico no decide
            ctrl.hist = ([dict(rates)] + ctrl.hist)[:2]
            after = before
        elif rates:
            after, _ = ctrl.cycle(rates)
            after = dict(after)
        else:
            after = before
        prev_rates = rates
    return weighted, conv


rows = []
sp_rt = {sd: list(net.kpaths[sd][0]) for sd in net.pairs}
cap_rt = capacity_routing(net)
for h in HOURS:
    src = sorted(glob.glob(os.path.join(BASE_DIR, "2026-*_f6b_dr_A1_r1_%s" % h)))
    if not src:
        print("sin corrida de A a las", h)
        continue
    for sc in SCALES:
        rounds = rounds_of(src[-1], sc)
        res = {"sp": summarize(run_fixed(rounds, sp_rt)), "cap": summarize(run_fixed(rounds, cap_rt))}
        for name, pol in (("on", "base"), ("ipa", "d")):
            ctrl = Controller(net, policy=pol, model=MODEL if pol == "d" else None)
            w, cv = run_online(rounds, ctrl)
            res[name] = summarize(w)
            res[name + "_conv"] = summarize(cv)
        for name, m in res.items():
            rows.append(dict(hora=h, escala=sc, sistema=name, **{k: round(v, 4) if isinstance(v, float) else v for k, v in m.items()}))
        print("%s %g×: " % (h, sc) + "  ".join("%s %.3f/%.3f/%d" % (n, res[n]["u_med"], res[n]["lento_med"], res[n]["lento_rondas_sobre_1"])
                                            for n in ("sp", "cap", "on", "ipa")), flush=True)
with open(OUT, "w", newline="") as fh:
    w = csv.DictWriter(fh, fieldnames=list(rows[0]))
    w.writeheader()
    w.writerows(rows)
print("escrito", OUT)
