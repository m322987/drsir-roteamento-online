"""Lectura común de corridas de DRSIR (solo lectura). Frente DRSIR, 19 nov 2026."""
import csv
import glob
import json
import os
import re

HOURS16 = ["00", "01", "03", "05", "07", "08", "09", "10", "11", "12", "13", "15", "17", "19", "21", "23"]


def caps(sdn):
    """Capacidad por enlace (bit/s), columna 4 de bw_r.txt en Mbit/s."""
    c = {}
    for line in open(os.path.join(sdn, "bw_r.txt")):
        p = line.strip().split(",")
        if len(p) >= 4:
            c[tuple(sorted((int(p[0]), int(p[1]))))] = float(p[3]) * 1e6
    return c


def kpaths(sdn):
    return json.load(open(os.path.join(sdn, "RoutingGeant/DRL/dRSIR/23nodos/k_paths.json")))


def tm_rates(tmcsv, matrix):
    """Tasa de iperf3 pedida por par (bit/s)."""
    r = {}
    for row in csv.DictReader(open(tmcsv)):
        if row["matrix"] == matrix:
            r[(int(row["src"]), int(row["dst"]))] = float(row["iperf_rate_kbps"]) * 1e3
    return r


def events(run):
    ev = []
    for line in open(os.path.join(run, "logs/events.tsv")):
        t, s, m = line.rstrip("\n").split("\t", 2)
        ev.append((float(t), s, m))
    return ev


def ev_time(ev, pattern):
    for t, _, m in ev:
        if re.search(pattern, m):
            return t
    return None


def matrix_of(run):
    return re.search(r"matriz:\s+(\S+)", open(os.path.join(run, "run_info.txt")).read()).group(1)


def b_window_end(t_on, t_ended, t_stop, b_duration):
    """v2.6 (V65): fin de la ventana de análisis en el escenario B. Ventana fija de B_DURATION + 15 s desde el
    primer cliente; si la red se cerró antes, se corta 2 s antes del cierre. Es la regla con la que se
    analizaron c1 y c2 (c2_analysis.py): con clientes de iperf3 colgados (V69), "ended in" llegaba hasta
    ~80 s después del tráfico y la ventana metía fotos sin tráfico."""
    fixed = t_on + b_duration + 15
    stop = t_stop if t_stop is not None else t_ended
    return min(fixed, (stop if stop is not None else fixed) - 2)


def b_duration_of(info_txt):
    """B_DURATION de run_info.txt ("escenario:    B (flujos de 280 s)"); 280 si no está."""
    m = re.search(r"escenario:\s+B \(flujos de (\d+) s\)", info_txt)
    return float(m.group(1)) if m else 280.0


def traffic_window(run):
    """(primer cliente, fin del tráfico). En A, como siempre: hasta "ended in". En B, la ventana fija (v2.6)."""
    ev = events(run)
    t_on, t_ended = ev_time(ev, r"client_01 launched"), ev_time(ev, r"ended in:")
    info = open(os.path.join(run, "run_info.txt")).read()
    if re.search(r"escenario:\s+B", info) and t_on is not None:
        return t_on, b_window_end(t_on, t_ended, ev_time(ev, r"Stopping Mininet"), b_duration_of(info))
    return t_on, t_ended


def client_flows(run):
    """[(src, dst, t0, [(a, b, bps), ...])] de los JSON de clientes de iperf3."""
    m = matrix_of(run)
    out = []
    for fn in sorted(glob.glob(os.path.join(run, "mininet/clientOutputs", m, "*", "*.json"))):
        s, d = map(int, re.search(r"clientOutput_(\d+)_to_(\d+)\.json", fn).group(1, 2))
        try:
            j = json.load(open(fn))
        except ValueError:
            continue
        if "intervals" not in j or "start" not in j:
            continue
        t0 = j["start"]["timestamp"]["timesecs"]
        out.append((s, d, t0, [(iv["sum"]["start"], iv["sum"]["end"], iv["sum"]["bits_per_second"]) for iv in j["intervals"]]))
    return out
