#!/usr/bin/env python3
"""Análisis de una corrida de DRSIR en el entorno propio (niveles 1 y 2, acciones por ciclo).

Uso (en el equipo de Manuel, con el Python del entorno drsir-agent, que trae numpy):
  ~/miniforge3/envs/drsir-agent/bin/python -I ~/masters/drsir/tools/analyze_run.py \\
      ~/masters/drsir/experiments/<corrida> ~/masters/drsir/repo/SDNapps_proac \\
      ~/masters/drsir/data/geant23_tm/geant23_tm_from_iperf3.csv

Lee solo archivos de la corrida, del repositorio (bw_r.txt, k_paths.json) y de la tabla de matrices;
no escribe nada. Imprime: nivel 1 (errores, switches, iperf3), CPU por periodo (vmstat), time_DRL por
ciclo, métricas del controlador por foto frente a la carga esperada a partir de iperf3, las acciones por ciclo y cuántas
decisiones del agente no se aplican al instalar los caminos.

La carga esperada usa el camino que de verdad instala el controlador (ver effective_path), no el que
dice drl_paths.json para cada par: con el camino de drl_paths.json, las primeras fotos con tráfico
parecían medir de menos (v1 de este script, 19 nov.).

Unidades: en Metrics/*.csv, used_bw está en bit/s y free_bw en kbit/s (simple_monitor.py).
"""
import csv
import datetime as dt
import glob
import json
import math
import os
import re
import statistics as st
import sys

import numpy as np

RUN, SDN, TMCSV = sys.argv[1], sys.argv[2], sys.argv[3]
TZ = dt.timezone(dt.timedelta(hours=-3))


def P(*a):
    print(*a)


def pct(x, q):
    return float(np.percentile(np.array(x, dtype=float), q))


# ---------------------------------------------------------------- eventos
events = []
with open(os.path.join(RUN, "logs/events.tsv")) as f:
    for line in f:
        t, src, msg = line.rstrip("\n").split("\t", 2)
        events.append((float(t), src, msg))


def ev(pattern):
    for t, s, m in events:
        if re.search(pattern, m):
            return t
    return None


t_first_client = ev(r"client_01 launched")
t_traffic_end = ev(r"ended in:")
t_agent = ev(r"arranca el agente")
t_agent_end = ev(r"termina el agente")
info = open(os.path.join(RUN, "run_info.txt")).read()
matrix = re.search(r"matriz:\s+(\S+)", info).group(1)
# Versión 2 (19 nov, noche): configuración de la corrida. Las corridas anteriores no tienen estas líneas
# y quedan con los valores por defecto (DRSIR original, escenario A, escala 1, instalación original).
_cfg = lambda pat, dflt: (re.search(pat, info).group(1) if re.search(pat, info) else dflt)
POLICY = _cfg(r"política:\s+(\S+)", "drsir")
SCENARIO = _cfg(r"escenario:\s+(\S+)", "A")
SCALE = float(_cfg(r"escala:\s+(\S+)", "1"))
INSTALL = _cfg(r"ajustes:.*INSTALL=(\S+)", "orig")
# Para la prueba S2: ANALYZE_INSTALL=orig|dir fuerza la semántica de instalación del análisis
# (comparar las dos dice cuál cuadra con lo que midió Ryu).
if os.environ.get("ANALYZE_INSTALL") in ("orig", "dir"):
    INSTALL = os.environ["ANALYZE_INSTALL"]
AJUSTES = _cfg(r"ajustes:\s+(.*)", "A1=0 A2=0 INSTALL=orig")
P("== corrida", os.path.basename(RUN.rstrip("/")))
P("iperf3:", re.search(r"iperf3:\s+(.*)", info).group(1))
P("configuración: política %s; escenario %s; escala %g; ajustes %s; instalación supuesta en el análisis: %s" % (POLICY, SCENARIO, SCALE, AJUSTES, INSTALL))
# v2.6 (V65): en B, la ventana de análisis es fija (B_DURATION + 15 s desde el primer cliente, cortada 2 s antes
# del cierre de la red), la misma regla de common.traffic_window y de c2_analysis.py. En A no cambia.
if SCENARIO == "B" and t_first_client is not None:
    _bdur = re.search(r"escenario:\s+B \(flujos de (\d+) s\)", info)
    _bdur = float(_bdur.group(1)) if _bdur else 280.0
    _stop = ev(r"Stopping Mininet")
    _stop = _stop if _stop is not None else t_traffic_end
    _fixed = t_first_client + _bdur + 15
    _end = min(_fixed, (_stop if _stop is not None else _fixed) - 2)
    P("ventana de B (v2.6): %.1f s desde el primer cliente (fin del tráfico según la red: %s)" % (
        _end - t_first_client, "%.1f s" % (t_traffic_end - t_first_client) if t_traffic_end is not None else "?"))
    t_traffic_end = _end
P("tráfico: %.1f s (de clientes a fin)" % (t_traffic_end - t_first_client))
for t, s, m in events:
    if "switches distintos" in m or "Time ping" in m:
        P("evento:", m)

# ---------------------------------------------------------------- nivel 1: errores
for name in ("ryu.log", "agent.log", "mininet.log"):
    txt = open(os.path.join(RUN, "logs", name), errors="replace").read()
    P("%s: Traceback=%d D4=%d" % (name, txt.count("Traceback"), txt.count("[D4]")))
ryu = open(os.path.join(RUN, "logs/ryu.log"), errors="replace").read()
kp = [float(x) for x in re.findall(r"metrics k_paths ([0-9.]+)", ryu)]
if not kp:   # v2.9: antes era un StatisticsError sin explicación (corridas f3b del 25 nov, INSTALL_NOW sin la espera)
    P("manager metrics k_paths: n=0")
    sys.exit("analyze_run: el controlador no calculó las métricas de enlaces (ninguna línea 'metrics k_paths' en "
             "ryu.log): sin ellas no hay Metrics/ ni paths_metrics.json nuevos. ¿INSTALL_NOW=1 sin la espera de "
             "estadísticas de puertos de own_install.py?")
P("manager metrics k_paths: n=%d mediana=%.3f max=%.3f" % (len(kp), st.median(kp), max(kp)))
regs = re.findall(r"Datapath registered: (\d+)", ryu)
unregs = re.findall(r"Datapath unregistered: (\d+)", ryu)
P("registros: %d (distintos %d); desregistros con id: %d" % (len(regs), len(set(regs)), len(unregs)))

# ---------------------------------------------------------------- CPU (vmstat)
rows = []
with open(os.path.join(RUN, "logs/vmstat.log")) as f:
    for line in f:
        p = line.split()
        if not p or not p[0].isdigit():
            continue
        t = dt.datetime.strptime(p[-2] + " " + p[-1], "%Y-%m-%d %H:%M:%S").replace(tzinfo=TZ).timestamp()
        rows.append((t, int(p[0]), int(p[12]) + int(p[13])))
rows = np.array(rows)


def win(a, b):
    m = (rows[:, 0] >= a) & (rows[:, 0] < b)
    return rows[m]


P("\n== CPU (us+sy) y procesos en cola r")
for lab, a, b in (("antes", rows[0, 0], t_first_client),
                  ("durante", t_first_client, t_traffic_end),
                  ("después", t_traffic_end, rows[-1, 0] + 1)):
    w = win(a, b)
    P("%-8s n=%3d  CPU media %.1f %% (máx %d)  r media %.1f máx %d" % (lab, len(w), w[:, 2].mean(), w[:, 2].max(), w[:, 1].mean(), w[:, 1].max()))
w20 = []
t = t_first_client
while t < t_traffic_end:
    w = win(t, min(t + 20, t_traffic_end))
    if len(w):
        w20.append((t - t_first_client, w[:, 2].mean(), w[:, 1].mean()))
    t += 20
P("ventanas de 20 s durante el tráfico (s desde clientes, CPU media, r media):")
P("  " + "; ".join("%d: %.1f %%, r %.1f" % x for x in w20))

# ---------------------------------------------------------------- agente: time_DRL y ciclos
ep = open(os.path.join(RUN, "episode_info.txt")).read()
tdrl = json.loads(re.search(r"Time iteration: (\[.*?\])", ep).group(1))
drl_files = sorted(glob.glob(os.path.join(RUN, "history/drl_paths/*.json")))
drl_ts = [float(re.search(r"_(\d+\.\d+)\.json$", f).group(1)) for f in drl_files]
# la versión 001 es la copia inicial del lanzador; las siguientes son los ciclos
cyc_end = drl_ts[1:]
P("\n== agente: %d ciclos, %d versiones de drl_paths (incl. inicial)" % (len(tdrl), len(drl_files)))
traffic_cycles, quiet_cycles = [], []
for i, (td, te) in enumerate(zip(tdrl, cyc_end), start=1):
    ts = te - td
    overl = (te >= t_first_client) and (ts <= t_traffic_end)
    (traffic_cycles if overl else quiet_cycles).append((i, td))
for lab, c in (("con tráfico", traffic_cycles), ("sin tráfico", quiet_cycles)):
    if c:
        v = [x[1] for x in c]
        P("%s: ciclos %d-%d (n=%d) time_DRL mediana %.2f s, máx %.2f s" % (lab, c[0][0], c[-1][0], len(c), st.median(v), max(v)))
gaps = np.diff(cyc_end)
if len(gaps):
    P("separación entre versiones de drl_paths: mediana %.2f s, mín %.2f, máx %.2f" % (np.median(gaps), gaps.min(), gaps.max()))
else:  # v2.12: el sistema propio puede cambiar una sola vez en toda la corrida (fase 6, a las 17 y 21)
    P("separación entre versiones de drl_paths: — (%d versión después de la inicial)" % len(cyc_end))
rem = [float(x) for x in re.findall(r"time remaining drl and stretch ([-0-9.]+)", open(os.path.join(RUN, "logs/agent.log")).read())]
if rem:
    P("tiempo restante del ciclo (agent.log): mín %.2f s, mediana %.2f s" % (min(rem), st.median(rem)))

# ---------------------------------------------------------------- capacidades y caminos
cap = {}
with open(os.path.join(SDN, "bw_r.txt")) as f:
    for line in f:
        p = line.strip().split(",")
        if len(p) >= 4:
            cap[tuple(sorted((int(p[0]), int(p[1]))))] = float(p[3]) * 1e6  # bit/s
kpaths = json.load(open(os.path.join(SDN, "RoutingGeant/DRL/dRSIR/23nodos/k_paths.json")))
drl_versions = [json.load(open(f)) for f in drl_files]


# Camino que de verdad usa el tráfico s->d [Código, simple_monitor.py:129-169, 200-278, commit 27a5118]:
# - en cada vuelta del monitor (justo antes de escribir Metrics/) el controlador instala los 506 pares,
#   recorriendo los switches en el orden en que se registraron;
# - cada par (a, b) instala a->b por drl_paths[a][b] y TAMBIÉN b->a por el inverso de ese camino,
#   con la misma coincidencia (ipv4_src, ipv4_dst) y prioridad, así que gana la última instalación;
# - resultado: s->d usa drl_paths[s][d] si s se procesa después que d, y si no, el inverso de drl_paths[d][s].
reg_order = []
for x in regs:
    if int(x) not in reg_order:
        reg_order.append(int(x))
pos = {n: i for i, n in enumerate(reg_order)}
P("orden de registro de switches:", "ascendente" if reg_order == sorted(reg_order) else reg_order)
inst_times = sorted(os.path.getmtime(f) for f in glob.glob(os.path.join(RUN, "Metrics/*_net_metrics.csv")))


def version_at(t):
    prev = [x for x in inst_times if x <= t]
    ti = prev[-1] if prev else -1.0  # última instalación antes de t
    k = 0
    for i, ts in enumerate(drl_ts):
        if ts <= ti:
            k = i
    return k


def effective_path(dp, s, d):
    if INSTALL == "dir":  # versión con ajustes (AJUSTE_INSTALL=dir): cada sentido con su propia decisión
        return dp[str(s)][str(d)][0]
    if pos.get(s, 0) > pos.get(d, 0):
        return dp[str(s)][str(d)][0]
    return list(reversed(dp[str(d)][str(s)][0]))


def path_at(t, s, d):
    return effective_path(drl_versions[version_at(t)], s, d)


# ---------------------------------------------------------------- iperf3
cl = sorted(glob.glob(os.path.join(RUN, "mininet/clientOutputs", matrix, "*", "*.json")))
sv = sorted(glob.glob(os.path.join(RUN, "mininet/serverOutputs", matrix, "*", "*.json")))
req = {}
with open(TMCSV) as f:
    for r in csv.DictReader(f):
        if r["matrix"] == matrix:
            req[(int(r["src"]), int(r["dst"]))] = float(r["iperf_rate_kbps"]) * 1e3 * SCALE
ok, versions, sent, reqs, ratios, cpus = 0, set(), 0.0, 0.0, [], []
flows = []  # (src, dst, t0, [(start, end, bps)])
for fn in cl:
    s, d = map(int, re.search(r"clientOutput_(\d+)_to_(\d+)\.json", fn).group(1, 2))
    try:
        j = json.load(open(fn))
    except ValueError:
        continue
    if "error" in j or "end" not in j or "sum" not in j["end"]:
        continue
    ok += 1
    versions.add(j["start"].get("version"))
    b = j["end"]["sum"]["bits_per_second"]
    sent += b
    reqs += req.get((s, d), float("nan"))
    if (s, d) in req and req[(s, d)] >= 100e3:
        ratios.append(b / req[(s, d)])
    cpus.append(j["end"]["cpu_utilization_percent"]["host_total"])
    t0 = j["start"]["timestamp"]["timesecs"]
    flows.append((s, d, t0, [(iv["sum"]["start"], iv["sum"]["end"], iv["sum"]["bits_per_second"]) for iv in j["intervals"]]))
lost = pk = 0
sv_ok = 0
for fn in sv:
    try:
        j = json.load(open(fn))
        lost += j["end"]["sum"]["lost_packets"]
        pk += j["end"]["sum"]["packets"]
        versions.add("srv " + j["start"].get("version", "?"))
        sv_ok += 1
    except (ValueError, KeyError):
        pass
P("\n== iperf3: clientes %d de %d completos (pedidos en la matriz: %d); servidores legibles %d" % (ok, len(cl), len(req), sv_ok))
P("versiones:", sorted(versions))
P("enviado %.2f Mbit/s, pedido %.2f Mbit/s, razón %.3f; mediana razón (>=100 kbit/s) %.3f" % (sent / 1e6, reqs / 1e6, sent / reqs, st.median(ratios)))
P("CPU por cliente (host_total): mediana %.1f %%, p90 %.1f %%, máx %.1f %%" % (st.median(cpus), pct(cpus, 90), max(cpus)))
P("servidores: %d perdidos de %d paquetes" % (lost, pk))
# v2.3 (DD52): pérdida real de extremo a extremo, medida por iperf3 en los servidores
P("pérdida iperf3 (servidores): %.5f %%" % (100.0 * lost / pk if pk else float("nan")))

# carga esperada por enlace y por segundo (bit/s, suma de ambos sentidos)
t_lo = int(min(f[2] for f in flows)) - 1
t_hi = int(max(f[2] + 32 for f in flows)) + 1
load = {}  # segundo -> {link: bps}
offered = {}
# v2.2: pasos de 0,1 s (antes, 1 s): con políticas que cambian caminos en cada ciclo (argmin), el segundo
# entero partía mal las ventanas de las fotos y la instalación. Las claves de load son décimas de segundo.
SUB = 10
for s, d, t0, ivs in flows:
    for a, b, bps in ivs:
        for j in range(SUB):
            tt = t0 + a + (j + 0.5) * (b - a) / SUB
            key = int(math.floor(tt * SUB))
            path = path_at(tt, s, d)
            sec = int(tt)
            offered[sec] = offered.get(sec, 0.0) + bps / SUB
            for u, v in zip(path[:-1], path[1:]):
                lk = tuple(sorted((u, v)))
                load.setdefault(key, {})
                load[key][lk] = load[key].get(lk, 0.0) + bps

# ---------------------------------------------------------------- métricas del controlador
P("\n== métricas del controlador (Metrics/*.csv): por foto")
P("foto  t(s desde clientes)  tráfico?  máx used/cap (enlace)  enlaces>cap  med used(kbit/s)  sum med/esp  med retardo  retardo=0  máx retardo  enlaces con pérdida")
snap = []
for fn in glob.glob(os.path.join(RUN, "Metrics/*_net_metrics.csv")):
    n = int(os.path.basename(fn).split("_")[0])
    snap.append((os.path.getmtime(fn), n, fn))
snap.sort()
prev_t = None
summary = []
for t, n, fn in snap:
    rs = list(csv.DictReader(open(fn)))
    used = {tuple(sorted((int(r["node1"]), int(r["node2"])))): float(r["used_bw"]) for r in rs}
    delay = [float(r["delay"]) for r in rs]
    loss = [float(r["pkloss"]) for r in rs]
    rat = {k: used[k] / cap[k] for k in used if k in cap}
    kmax = max(rat, key=rat.get)
    # carga esperada media en la ventana de medida previa (~ periodo de monitor)
    a = int(math.floor((prev_t if prev_t else t - 11) * SUB))
    b = int(math.floor(t * SUB))
    exp = {}
    secs = [x for x in range(a, b)]
    for sec in secs:
        for lk, v in load.get(sec, {}).items():
            exp[lk] = exp.get(lk, 0.0) + v / max(len(secs), 1)
    se = sum(exp.values())
    sm = sum(used.values())
    traf = (t > t_first_client) and (t - 11 < t_traffic_end + 2)
    summary.append(dict(n=n, t=t, traf=traf, maxrat=rat[kmax], kmax=kmax, over=sum(1 for v in rat.values() if v > 1),
                        med_used=st.median(used.values()) / 1e3, smse=(sm / se if se > 0 else float("nan")),
                        med_delay=st.median(delay), zeros=sum(1 for x in delay if x == 0), max_delay=max(delay),
                        nloss=sum(1 for x in loss if x > 0), used=used, exp=exp))
    P("%4d  %7.1f  %-3s  %8.3f %-8s  %3d  %9.1f  %6.2f  %6.2f  %3d  %7.2f  %3d" % (
        n, t - t_first_client, "sí" if traf else "no", rat[kmax], kmax, summary[-1]["over"], summary[-1]["med_used"],
        summary[-1]["smse"], summary[-1]["med_delay"], summary[-1]["zeros"], summary[-1]["max_delay"], summary[-1]["nloss"]))
    prev_t = t

tr = [x for x in summary if x["traf"]]
qu = [x for x in summary if not x["traf"]]
P("\nresumen fotos con tráfico (n=%d): máx used/cap %.3f; fotos con algún enlace > cap: %d; med retardo en [%.2f, %.2f]; fotos con pérdida: %d; máx retardo %.2f" % (
    len(tr), max(x["maxrat"] for x in tr), sum(1 for x in tr if x["over"]), min(x["med_delay"] for x in tr),
    max(x["med_delay"] for x in tr), sum(1 for x in tr if x["nloss"]), max(x["max_delay"] for x in tr)))
P("suma medida/esperada en fotos con tráfico: mediana %.2f, rango [%.2f, %.2f]" % (
    st.median([x["smse"] for x in tr]), min(x["smse"] for x in tr), max(x["smse"] for x in tr)))
# enlace a enlace: razón medida/esperada para enlaces con carga esperada >= 200 kbit/s
lr = []
for x in tr:
    for lk, e in x["exp"].items():
        if e >= 200e3 and lk in x["used"]:
            lr.append(x["used"][lk] / e)
if lr:
    P("enlace a enlace (esperado >= 200 kbit/s, n=%d): razón medida/esperada mediana %.2f, p10 %.2f, p90 %.2f" % (
        len(lr), st.median(lr), pct(lr, 10), pct(lr, 90)))
for lo, hi, lab in ((0, 3, "4 primeras fotos con tráfico"), (4, 99, "resto")):
    sub = tr[lo:hi + 1]
    rr = [x["used"][lk] / e for x in sub for lk, e in x["exp"].items() if e >= 200e3 and lk in x["used"]]
    if rr:
        P("  %s: n=%d mediana %.2f p10 %.2f p90 %.2f; suma med/esp %s" % (lab, len(rr), st.median(rr), pct(rr, 10), pct(rr, 90),
          ["%.2f" % x["smse"] for x in sub if x["smse"] == x["smse"]]))
# carga máxima esperada frente a capacidad
mx = max(((v / cap[lk], lk, sec) for sec, d in load.items() for lk, v in d.items()), default=None)
if mx:
    P("máxima carga esperada (por segundo) / capacidad: %.3f en %s" % (mx[0], mx[1]))
P("fotos sin tráfico (n=%d): med retardo en [%.2f, %.2f]; máx used %.1f kbit/s" % (
    len(qu), min(x["med_delay"] for x in qu), max(x["med_delay"] for x in qu), max(max(x["used"].values()) for x in qu) / 1e3))

# ---------------------------------------------------------------- acciones
P("\n== Acciones por ciclo y comparación con argmin")
pm_files = sorted(glob.glob(os.path.join(RUN, "history/paths_metrics/*.json")))
pm_ts = [float(re.search(r"_(\d+\.\d+)\.json$", f).group(1)) for f in pm_files]


def norm(v, lo, hi):
    return [50.0 if hi == lo else 100.0 * (x - lo) / (hi - lo) for x in v]


def costs(pm, s, d):
    m = pm[str(s)][str(d)]
    bw = [1 / x if x > 0.001 else 1 / 0.001 for x in m["bwd_paths"][0]]
    dl = m["delay_paths"][0]
    ls = m["loss_paths"][0]
    out = [1.0] * 20
    for v in (bw, dl, ls):
        nv = norm(v, min(v), max(v))
        out = [a + b for a, b in zip(out, nv)]
    return out


res = []
overs = []
for i, (td, te) in enumerate(zip(tdrl, cyc_end), start=1):
    dp = drl_versions[i]  # versión i (0 es la inicial)
    t_read = te - td
    k = max([j for j, ts in enumerate(pm_ts) if ts <= t_read], default=0)
    pm = json.load(open(pm_files[k]))
    acts, agree, ch_sum, mn_sum = [], 0, 0.0, 0.0
    for s in range(1, 24):
        for d in range(1, 24):
            if s == d:
                continue
            p = dp[str(s)][str(d)][0]
            a = kpaths[str(s)][str(d)].index(p)
            acts.append(a)
            c = costs(pm, s, d)
            if c[a] <= min(c) + 1e-9:
                agree += 1
            ch_sum += c[a]
            mn_sum += min(c)
    over = sum(1 for s in range(1, 24) for d in range(1, 24) if s != d and effective_path(dp, s, d) != dp[str(s)][str(d)][0])
    overs.append(over)
    cnt = {a: acts.count(a) for a in set(acts)}
    top = max(cnt, key=cnt.get)
    res.append((i, len(cnt), top, cnt[top] / len(acts), cnt.get(0, 0) / len(acts), agree / len(acts), ch_sum / mn_sum))
for r in res:
    P("ciclo %2d: %d acciones distintas, dominante %d (%.0f %%), acción 0 %.0f %%, coincide con argmin %.0f %%, costo elegido/mínimo %.2f" % (
        r[0], r[1], r[2], 100 * r[3], 100 * r[4], 100 * r[5], r[6]))
P("resumen: acciones distintas %d-%d; acción 0 en %.0f-%.0f %%; coincidencia %.0f-%.0f %%; costo/mínimo %.2f-%.2f" % (
    min(r[1] for r in res), max(r[1] for r in res), 100 * min(r[4] for r in res), 100 * max(r[4] for r in res),
    100 * min(r[5] for r in res), 100 * max(r[5] for r in res), min(r[6] for r in res), max(r[6] for r in res)))
P("ciclos donde domina otra acción que la 0:", [(r[0], r[2]) for r in res if r[2] != 0])
P("pares (de 506) cuya decisión del agente no se aplica al instalar: mín %d, mediana %d, máx %d" % (min(overs), st.median(overs), max(overs)))
P("  por ciclo:", overs)

# ---------------------------------------------------------------- pérdida: firma y efecto en el costo
P("\n== pérdida reportada por el controlador")
import math
vals = []
for _, _, fn in snap:
    for r in csv.DictReader(open(fn)):
        v = float(r["pkloss"])
        if v:
            vals.append(v)
inf = 0
ks = []
for v in vals:
    # pkloss = 100 * k / N (k paquetes de diferencia sobre N acumulados), redondeado a 6 decimales
    for k in (1, 2, 3, 4, 5):
        lo, hi = 100 * k / (v + 5e-7), 100 * k / (v - 5e-7)
        if hi - lo >= 0.5:
            break  # valor demasiado pequeño: la prueba no distingue
        if math.ceil(lo) <= hi:
            ks.append(k)
            break
    if 100 / (v - 5e-7) - 100 / (v + 5e-7) < 0.5:  # con k = 1 el intervalo de N es estrecho
        inf += 1
P("valores > 0: %d (%.4f a %.4f %%); con prueba informativa: %d; iguales a k/N con k <= 5 paquetes: %d (k = %s)" % (
    len(vals), min(vals) if vals else 0, max(vals) if vals else 0, inf, len(ks), sorted(set(ks))))
spreads, changes = [], []
for f in pm_files:
    pm = json.load(open(f))
    spread = changed = 0
    for s in pm:
        for d in pm[s]:
            m = pm[s][d]
            ls = m["loss_paths"][0]
            if max(ls) > min(ls):
                spread += 1
            bw = [1 / x if x > 0.001 else 1 / 0.001 for x in m["bwd_paths"][0]]
            base = [1 + a + b for a, b in zip(norm(bw, min(bw), max(bw)), norm(m["delay_paths"][0], min(m["delay_paths"][0]), max(m["delay_paths"][0])))]
            full = [a + c for a, c in zip(base, norm(ls, min(ls), max(ls)))]
            if full.index(min(full)) != base.index(min(base)):
                changed += 1
    if spread:
        spreads.append(spread)
        changes.append(changed)
if spreads:
    P("fotos de paths_metrics con pérdida distinta entre caminos: %d; pares afectados por foto %d a %d; pares cuyo argmin cambia por la pérdida: %d a %d" % (
        len(spreads), min(spreads), max(spreads), min(changes), max(changes)))
