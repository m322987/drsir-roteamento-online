"""Fase 2, paso 2 (DD78, DD79, DD84, DD86), en el simulador: (a) costo de decidir una vez cada 15 minutos;
(b) camino más corto por capacidad; (c) modelo del lanzador de A y prueba de las tres ventanas.

Uso: python3 -I fase2_paso2.py <flowsim> <SDNapps_proac> <geant23_tm_from_iperf3.csv> <carpeta TOTEM> <pares_15min.csv>

Lo esperado, escrito antes de correr (mensaje a Manuel del 23 nov, 23:55):
(a) [Inf] Poco a 1× (menos de 1 % de costo); más a 2×; puede haber horas en que la voraz-MA pase de 1 donde la
    voraz-oráculo no.
(b) [Inf] Casi seguro evita los enlaces de 1,55 Mbit/s; no se sabe si su costo queda dentro del 5 % del de la
    voraz-oráculo. Decide la regla.
(c) [Inf] En B, las tres ventanas empatan dentro del 1 %, salvo los primeros ciclos. En A, el último ciclo le
    gana a desde el inicio.

Reglas y definiciones, fijadas antes de mirar:
- Todas las voraces usan el objetivo del sistema: aumento de costo + 0,01 por salto de más (DD57), en orden de
  mayor a menor volumen, empate al menor índice. Pares sin demanda decidida: camino más corto (DD81, DD85).
  Instalación por sentido. Escenario B en el simulador = todas las demandas a la vez.
- (a) Pares de prueba de 15 minutos (T53): anterior del conjunto público, objetivo de la tabla de Daniela.
  Voraz-MA = la voraz con la anterior, evaluada con la verdadera. Es un dato (no decide nada).
- (b) DD78: pesos 1/capacidad, el candidato de menor suma entre los 20 de DRSIR. Con las 96 matrices del 9 de
  enero a 2× (la carga alta, V81): entra a la noche si (1) en ningún intervalo tiene un enlace sobre 1 donde la
  voraz-oráculo no lo tiene, y (2) la mediana de costo(por capacidad)/costo(voraz-oráculo) es ≤ 1,05.
- (c) DD79. Lanzador de A: el host h arranca a 6·(h−1) s, sus flujos a 0,03 + 0,402·k s después y duran 30 s
  (V42; events.tsv de la quinta). B: todos arrancan a 0 (más el escalonado de cada host) y duran 280 s.
  Decisiones en t_k = 10·k s, k = 1..28; cada decisión usa la demanda media medida en su ventana:
  último ciclo [t−10, t], ~60 s [t−60, t] o desde el inicio [0, t]. Se evalúa con el tráfico que circula
  mientras esos caminos están instalados, [t+11, t+21] (C5); los ciclos sin tráfico en ese tramo no cuentan.
  Sin umbral de estabilidad, para comparar solo la ventana. Referencia por ciclo: la voraz con el tráfico de ese
  tramo. Matrices: las 24 en punto del 9 de enero, a 2× (y 1× como dato).
  Medida: M(ventana) = mediana, sobre las 24 matrices, de suma de costos / suma de costos de la referencia.
  Gana la de menor M en A; si las tres quedan dentro del 1 % de la mejor, gana la más larga. B se reporta.
"""
import csv
import glob
import os
import statistics as st
import sys

FLOWSIM, SDN, TM, TOTEM, PAIRS = sys.argv[1:6]
sys.path.insert(0, FLOWSIM)
import numpy as np  # noqa: E402
import flowsim.cost as C  # noqa: E402
from flowsim.env import AssignEnv, run_episode  # noqa: E402
from flowsim.net import Network  # noqa: E402
from flowsim.traffic import Schedule, load_demands, load_totem_xml, public_name  # noqa: E402

HOURS = ["00", "01", "03", "05", "07", "08", "09", "10", "11", "12", "13", "15", "17", "19", "21", "23"]
SCALES = [1.0, 1.7, 2.0, 2.5]
HIGH = 2.0
HOP = 0.01
net = Network(SDN)
L = list(net.dlinks)
IDX = {l: i for i, l in enumerate(L)}
CAP = np.array([net.cap[(u, v) if u < v else (v, u)] for (u, v) in L])
TPK = C.PKT_BITS / CAP
PATHS = {sd: [np.array([IDX[(a, b)] for a, b in zip(p[:-1], p[1:])]) for p in net.kpaths[sd]] for sd in net.pairs}
CAT = {sd: np.concatenate(PATHS[sd]) for sd in net.pairs}
START = {sd: np.cumsum([0] + [len(p) for p in PATHS[sd][:-1]]) for sd in net.pairs}
HOPS = {sd: np.array([len(p) for p in PATHS[sd]], dtype=float) for sd in net.pairs}
XML = {os.path.basename(f)[:-4]: f for f in glob.glob(os.path.join(TOTEM, "**", "IntraTM-*.xml"), recursive=True)}


def lc(x, li):
    """Costo de cost.py para los enlaces li con carga x (vectorizado, mismo cálculo que link_cost)."""
    u = x / CAP[li]
    uu = np.minimum(u, C.U_MAX)
    d = C.D_BASE + TPK[li] * uu / (1 - uu)
    loss = np.where(u > 1, 1 - 1 / np.maximum(u, 1e-12), 0.0)
    return C.W_BW * u + C.W_DELAY * (d / C.D_BASE - 1) + C.W_LOSS * loss / C.P_REF


def greedy(dem, hop=HOP):
    """La voraz rápida: {sd: índice de camino}. dem en bit/s, ya escalada."""
    x = np.zeros(len(L))
    choice = {}
    for sd, v in sorted(((k, w) for k, w in dem.items() if w > 0), key=lambda kv: (-kv[1], kv[0])):
        li = CAT[sd]
        xl = x[li]
        dl = np.add.reduceat(lc(xl + v, li) - lc(xl, li), START[sd]) + hop * (HOPS[sd] - HOPS[sd][0])
        a = int(np.argmin(dl))
        choice[sd] = a
        x[PATHS[sd][a]] += v
    return choice


def evaluate(choice, dem):
    """Costo, uso máximo por sentido y enlaces sobre 1 de unos caminos frente a una demanda (bit/s, escalada)."""
    x = np.zeros(len(L))
    for sd, v in dem.items():
        if v > 0:
            x[PATHS[sd][choice.get(sd, 0)]] += v
    u = x / CAP
    return float(lc(x, np.arange(len(L))).sum()), float(u.max()), int((u > 1.0).sum()), x


def scaled(dem, s):
    return {k: v * s for k, v in dem.items()}


# ------------------------------------------------------------------ S4: la voraz rápida frente al entorno
def policy_env_hop(obs):
    hops = obs["cand"][:, 0] * 10.0
    return int(np.argmin(obs["cand"][:, 5] + HOP * (hops - hops[0])))


true = {h: load_demands(TM, "IntraTM-2005-01-02-%s-00" % h) for h in HOURS}
worst = 0.0
for h in HOURS:
    env = AssignEnv(net, {"m": true[h]}, scale=HIGH)
    o = run_episode(env, policy_env_hop, "m")
    c = evaluate(greedy(scaled(true[h], HIGH)), scaled(true[h], HIGH))[0]
    worst = max(worst, abs(c / o["cost"] - 1))
print("S4  voraz rápida frente a la del entorno, 16 horas a 2×: diferencia relativa máxima de costo %.2e -> %s" % (
    worst, "OK" if worst < 1e-4 else "DIFERENTE"))

# ------------------------------------------------------------------ (a) decidir una vez cada 15 minutos
pairs = [r for r in csv.DictReader(open(PAIRS)) if r["set"] == "test"]
prev = {}
for r in pairs:
    hh = r["nota"].split(";")[0].split()[1]
    assert public_name("IntraTM-2005-01-02-%s-00" % hh) == r["objetivo"], (hh, r["objetivo"])
    prev[hh] = load_totem_xml(XML[r["anterior"]])
print("\n(a) Decidir una vez cada 15 minutos: voraz-MA (con la matriz de 15 min antes) frente a la voraz-oráculo")
for s in SCALES:
    rat, extra, rows = [], [], []
    for h in HOURS:
        T = scaled(true[h], s)
        co, uo, no, _ = evaluate(greedy(T), T)
        cm, um, nm, _ = evaluate(greedy(scaled(prev[h], s)), T)
        cs, us, ns, _ = evaluate({}, T)
        rat.append(cm / co - 1)
        if nm > 0 and no == 0:
            extra.append(h)
        rows.append((h, 100 * (cm / co - 1), uo, um, no, nm, us))
    print("  %.1f×: costo voraz-MA sobre la oráculo: mediana %+.2f %%, máximo %+.2f %% (hora %s); horas con enlace sobre 1 "
          "en la voraz-MA y no en la oráculo: %d %s" % (s, 100 * st.median(rat), 100 * max(rat), rows[int(np.argmax(rat))][0],
                                                       len(extra), extra))
    if s == HIGH:
        print("      hora | MA sobre oráculo | uso máx oráculo / MA | >1 oráculo / MA | uso máx camino más corto")
        for r in rows:
            print("       %s  |     %+6.2f %%     |     %.2f / %.2f     |     %d / %d       |   %.2f" % r)

# ------------------------------------------------------------------ (b) camino más corto por capacidad
W = 1.0 / CAP
capc = {}
glob_hits = 0
for sd in net.pairs:
    w = [float(W[p].sum()) for p in PATHS[sd]]
    capc[sd] = int(np.argmin(w))
print("\n(b) Camino más corto por capacidad (pesos 1/capacidad, entre los 20 candidatos)")
n155 = [i for i, l in enumerate(L) if CAP[i] < 2e6]
jan9 = sorted(k for k in XML if k.startswith("IntraTM-2005-01-09-"))
bad, ratios, used155 = [], [], []
for name in jan9:
    T = scaled(load_totem_xml(XML[name]), HIGH)
    co, uo, no, xo = evaluate(greedy(T), T)
    cc, uc, nc, xc = evaluate(capc, T)
    ratios.append(cc / co)
    used155.append(float(xc[n155].sum()))
    if nc > 0 and no == 0:
        bad.append(name[-5:])
med = st.median(ratios)
print("  9 de enero, %d intervalos, a %.1f×: costo por capacidad / voraz-oráculo: mediana %.3f (mín %.3f, máx %.3f)" % (
    len(jan9), HIGH, med, min(ratios), max(ratios)))
print("  intervalos con un enlace sobre 1 en el camino por capacidad y no en la oráculo: %d %s" % (len(bad), bad[:10]))
print("  carga total en los enlaces de 1,55 Mbit/s con el camino por capacidad (mediana): %.0f bit/s" % st.median(used155))
enter = (not bad) and med <= 1.05
print("  REGLA DD78: el camino por capacidad %s a la noche" % ("ENTRA" if enter else "NO ENTRA"))

# ------------------------------------------------------------------ (c) lanzador de A y ventanas
print("\n(c) Modelo del lanzador y prueba de las ventanas")
dem09 = true["09"]
sA = Schedule(dem09, "A")
starts = sorted({sA.launch[h] for h in range(1, 24)})
gaps = sorted({round(b - a, 3) for a, b in zip(starts[:-1], starts[1:])})
w = [sA.window(sd) for sd in dem09]
conc = []
for t in np.arange(0, sA.end(), 1.0):
    conc.append(len({sd[0] for sd in dem09 if sA.window(sd)[0] <= t < sA.window(sd)[1]}))
print("  A, modelo de flowsim: separación entre hosts %s s; duración de cada flujo %.1f s; entre flujos de un host %.3f s;"
      " hosts activos a la vez (mediana en régimen) %d, máx %d; tráfico hasta %.0f s" % (
          gaps, w[0][1] - w[0][0], sA.intra_gap, int(st.median([c for c in conc if c > 0][10:-10])), max(conc), sA.end()))

WINDOWS = [("último ciclo", 10.0), ("~60 s", 60.0), ("desde el inicio", None)]
jan9h = ["IntraTM-2005-01-09-%02d-00" % h for h in range(24)]


def run_windows(scenario, s):
    M = {w[0]: [] for w in WINDOWS}
    over = {w[0]: 0 for w in WINDOWS}
    over_ref = 0
    ncyc = 0
    for name in jan9h:
        T = scaled(load_totem_xml(XML[name]), s)
        sch = Schedule(T, scenario, b_duration=280.0)
        tot = {w[0]: 0.0 for w in WINDOWS}
        ref = 0.0
        for k in range(1, 29):
            t = 10.0 * k
            ev = sch.active_mean(t + 11, t + 21)
            if not ev:
                continue
            ncyc += 1
            cr, _, nr, _ = evaluate(greedy(ev), ev)
            ref += cr
            over_ref += nr > 0
            for wn, span in WINDOWS:
                a = 0.0 if span is None else max(0.0, t - span)
                meas = sch.active_mean(a, t)
                c, _, n, _ = evaluate(greedy(meas), ev)
                tot[wn] += c
                over[wn] += n > 0
        for wn in tot:
            M[wn].append(tot[wn] / ref)
    return {wn: st.median(v) for wn, v in M.items()}, over, over_ref, ncyc


for s in (HIGH, 1.0):
    for scen in ("A", "B"):
        M, over, over_ref, ncyc = run_windows(scen, s)
        best = min(M.values())
        print("  %s a %.1f× (%d ciclos con tráfico en 24 matrices): M = %s; ciclos con un enlace sobre 1: %s (referencia %d)" % (
            scen, s, ncyc, ", ".join("%s %.4f" % (k, v) for k, v in M.items()),
            ", ".join("%s %d" % (k, v) for k, v in over.items()), over_ref))
        if scen == "A" and s == HIGH:
            near = [wn for wn, _ in WINDOWS if M[wn] <= best * 1.01]
            winner = near[-1] if len(near) > 1 else min(M, key=M.get)
            print("  REGLA DD79 (A a %.1f×): gana '%s' (dentro del 1 %% de la mejor: %s)" % (s, winner, near))
