"""6e: la IPA y la voraz con la misma demanda medida. Para cada hora y cada corrida (la de la IPA, la de la voraz y la de
DRSIR), se reproduce ronda por ronda su demanda medida (escala 1: ya viene a 3,5×) con el camino más corto, la voraz en
línea y la IPA en línea, con la medida ponderada (10 % de la ronda con lo anterior y 90 % con lo nuevo) en la ventana de
20 a 135 s. Separa el efecto de la política del de la demanda: con la misma demanda, ¿deciden distinto?
Uso: f6e_replay.py FLOWSIM SDN BASE_DIR MODEL A_CSV OUT"""
import csv, glob, json, os, statistics as st, sys
FLOWSIM, SDN, BASE_DIR, MODEL, A_CSV, OUT = sys.argv[1:7]
sys.path.insert(0, FLOWSIM)
from flowsim.net import Network  # noqa: E402
from flowsim.controller import Controller  # noqa: E402
WIN = (20.0, 135.0)
HOURS = ["05", "07", "08", "09", "10", "11", "12", "13", "15", "17", "19", "21"]
net = Network(SDN)

def t_clients(run):
    for l in open(os.path.join(run, "logs/events.tsv")):
        if "client_01 launched" in l:
            return float(l.split("\t")[0])
    raise ValueError(run)

def rounds_of(run):
    tc = t_clients(run)
    out = []
    for x in open(os.path.join(run, "measure/rounds.jsonl")):
        r = json.loads(x)
        rates = {tuple(map(int, k.split("-"))): float(v) for k, v in r["tasas_bps"].items() if v > 0}
        out.append((r["t_pedido"] - tc, rates))
    return out

def util(rates, mix):
    load = {}
    for sd, v in rates.items():
        for w, rt in mix:
            p = rt[sd]
            for a, b in zip(p[:-1], p[1:]):
                load[(a, b)] = load.get((a, b), 0.0) + w * v
    return max(x / net.cap[tuple(sorted(l))] for l, x in load.items()) if load else 0.0

def med(series):
    return st.median([u for t, u in series if WIN[0] <= t <= WIN[1]])

def fixed(rounds, rt):
    return med([(t, util(r, [(1.0, rt)])) for t, r in rounds])

def online(rounds, pol):
    ctrl = Controller(net, policy=pol, model=MODEL if pol == "d" else None)
    series, first_seen = [], False
    for i, (t, rates) in enumerate(rounds):
        if i > 0:
            series.append((t, util(rates, [(0.1, before), (0.9, after)])))
        before = dict(ctrl.installed)
        if rates and not first_seen:
            first_seen = True
            ctrl.hist = ([dict(rates)] + ctrl.hist)[:2]
            after = before
        elif rates:
            after, _ = ctrl.cycle(rates)
            after = dict(after)
        else:
            after = before
    return med(series)

emu = {(r["system"], r["hour"]): r for r in csv.DictReader(open(A_CSV))}
sp_rt = {sd: list(net.kpaths[sd][0]) for sd in net.pairs}
rows = []
for h in HOURS:
    for src in ("ipa", "on", "dr"):
        run = glob.glob(os.path.join(BASE_DIR, "2026-*_f6e_%s_A35_r1_%s" % (src, h)))[0]
        rd = rounds_of(run)
        row = {"hora": h, "demanda_de": src, "sp": fixed(rd, sp_rt), "on": online(rd, "base"), "ipa": online(rd, "d"),
               "emulado": float(emu[(src, h)]["u_med"])}
        rows.append(row)
        print("%s demanda de %-3s  sp %.3f  voraz %.3f  IPA %.3f  | emulado (%s) %.3f" % (h, src, row["sp"], row["on"], row["ipa"], src, row["emulado"]), flush=True)
with open(OUT, "w", newline="") as fh:
    w = csv.DictWriter(fh, fieldnames=list(rows[0])); w.writeheader(); w.writerows(rows)
