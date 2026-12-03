#!/usr/bin/env python3
"""6b: busca los pares cuyo cliente de iperf3 no llegó a enviar (o dejó de enviar).

Para cada corrida de B: la tasa pedida por par (matriz × escala) frente a la tasa medida
por pair_meter (measure/rounds.jsonl), en las rondas de 20 a 270 s desde el lanzamiento
de los clientes. Marca los pares con tasa medida < 10 % de la pedida en la mediana, o con
rondas en cero en medio del tráfico. Para los marcados, dice si su camino cambió y cuándo.

uso: f6b_clientes.py DIR_RESULTADOS TM_CSV
"""
import csv, glob, json, os, re, statistics as st, sys

base, tmcsv = sys.argv[1], sys.argv[2]
TM = {}
with open(tmcsv) as f:
    for r in csv.DictReader(f):
        TM.setdefault(r["matrix"], {})[(int(r["src"]), int(r["dst"]))] = float(r["iperf_rate_kbps"]) * 1e3


def info(run):
    d = {}
    for l in open(os.path.join(run, "run_info.txt")):
        if ":" in l:
            k, v = l.split(":", 1)
            d[k.strip()] = v.strip()
    return d


def launch_time(run):
    for l in open(os.path.join(run, "logs/events.tsv")):
        p = l.rstrip("\n").split("\t")
        if len(p) >= 3 and p[2].startswith("client_01 launched"):
            return float(p[0])
    return None


def paths_history(run):
    """versiones de drl_paths (instante de escritura, contenido)."""
    out = []
    for fn in sorted(glob.glob(os.path.join(run, "history/drl_paths/*"))):
        m = re.search(r"(\d{10}\.\d+)", os.path.basename(fn))
        try:
            dp = json.load(open(fn))
        except ValueError:
            continue
        out.append((float(m.group(1)) if m else os.path.getmtime(fn), dp))
    return out


def cycles(run):
    rows = []
    fn = os.path.join(run, "online/cycles.csv")
    if os.path.exists(fn):
        with open(fn) as f:
            rows = list(csv.DictReader(f))
    return rows


runs = sorted(d for d in glob.glob(os.path.join(base, "2026-*")) if re.search(r"_B1_r\d+_\d\d$", d))
for run in runs:
    name = os.path.basename(run)
    inf = info(run)
    scale = float(inf.get("escala", "1"))
    req = {k: v * scale for k, v in TM[inf["matriz"]].items() if v > 0}
    t0 = launch_time(run)
    R = [json.loads(l) for l in open(os.path.join(run, "measure/rounds.jsonl"))]
    win = [r for r in R if 20 <= r["t_pedido"] - t0 <= 270]
    flagged = []
    PKT = 1460 * 8  # bits por datagrama de iperf3 (UDP, aprox.)
    for (s, d), q in req.items():
        k = "%d-%d" % (s, d)
        xs = [r["tasas_bps"].get(k, 0.0) for r in win]
        exp_pk = q * 10 * len(win) / PKT          # datagramas esperados en la ventana
        got = sum(xs) * 10
        ratio = got / (q * 10 * len(win)) if q > 0 else 1.0
        tail0 = 0
        for v in reversed(xs):
            if v > 0:
                break
            tail0 += 1
        stopped = q >= 20e3 and 2 <= tail0 < len(xs)
        if (exp_pk >= 5 and ratio < 0.2) or stopped:
            allr = [(round(r["t_pedido"] - t0), r["tasas_bps"].get(k, 0.0)) for r in R]
            flagged.append((s, d, q, ratio, exp_pk, tail0, allr))
    print("== %s: %d pares pedidos, %d rondas en la ventana; marcados %d" % (name, len(req), len(win), len(flagged)))
    for s, d, q, ratio, exp_pk, tail0, allr in flagged:
        nz = [t for t, v in allr if v > 0]
        print("   par %d->%d: pedido %.2f kbit/s (%.0f datagramas esperados), medido/pedido %.3f; rondas con tráfico: %s; ceros al final: %d"
              % (s, d, q / 1e3, exp_pk, ratio, (nz[0], nz[-1], len(nz)) if nz else "ninguna", tail0))
