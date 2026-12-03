"""Pruebas del entorno en línea (flowsim 0.6). Solo NumPy: corren en el chat y en el equipo de Manuel.

Uso: python3 -I tools/test_online.py <SDNapps_proac> <geant23_tm_from_iperf3.csv> <carpeta TOTEM>

Lo esperado (escrito antes de correrlas, 24 nov): todas dicen OK.
 1. Con lo medido = lo verdadero, OnlineAssignEnv da exactamente las mismas observaciones, recompensas y costo
    que AssignEnv (la versión 0.5), con la voraz y con una política al azar, a 1× y a 2×.
 2. Con un par de 15 minutos, el costo verdadero del entorno es el de un evaluador independiente (carga de
    los caminos decididos con la demanda verdadera, más la carga de fondo por el camino más corto), y el costo
    medido es el de los caminos con la demanda medida.
 3. Los pares con demanda verdadera y sin demanda medida son la carga de fondo, y van por el camino más corto.
 4. La recompensa total es -(costo verdadero - costo de fondo) - castigo × saltos de más.
 5. consecutive_pairs reproduce el índice de T53: 10 570 pares de entrenamiento y 95 de validación.
 6. NumpyScorer da lo mismo que un cálculo independiente de la red, con pesos al azar y con μ, σ de PopArt
    distintos de 0 y 1.
 7. Los pares de tipo A tienen tráfico medido y por llegar, con hosts que se apagan y se prenden.
 8. El camino más corto por capacidad, evaluado en el entorno, reproduce la fase 2 (fase2_paso2.py, con su propio
    evaluador): 96 intervalos del 9 de enero a 2×, costo por capacidad / voraz-oráculo con mediana 1,033, mínimo
    1,009 y máximo 1,234, y 0 intervalos con un enlace sobre 1 en el camino por capacidad y no en la oráculo.
 9. El .npz de la red en cero (el del agente de reemplazo) hace que NumpyScorer elija lo mismo que la voraz en
    línea en cada paso (las mismas acciones, sin excepción), en los tres tipos de pares y a 1× y 2×.
0.6.1 (lo esperado, escrito antes de correrlas):
10. Con lo no medido por capacidad (DD88), la carga de fondo va por el camino por capacidad: las cargas verdaderas
    coinciden enlace a enlace con un cálculo independiente, y la identidad de la recompensa total se mantiene.
11. Con control_frac = 0,9, la voraz como agente da exactamente lo mismo que la voraz decidiendo todo (mismo costo,
    mismas rutas) en "misma", "15min" y "A" a 2×; el agente decide la menor cantidad de demandas que cubre el 90 % del
    volumen medido, y la identidad de la recompensa total se mantiene.
12. Con reward_norm, el retorno × Z es el retorno sin normalizar (error relativo < 1e-9) y la voraz sobre la
    observación normalizada (castigo 0) elige lo mismo que la voraz normal, salvo empates numéricos (≤ 1 % de pasos).
13. Los pares "pico": lo medido es la matriz y lo que llega difiere solo en el 10 % de los pares, con factores entre
    2 y 4.
0.7 (lo esperado, escrito antes de correrlas):
14. La base rápida (_base_action_fast) elige exactamente lo mismo que policy_greedy_hop sobre la observación
    completa en cada paso (0 diferencias), en los cuatro tipos y a 1× y 3×.
15. Con la observación 2 y topk = 5, elegir siempre la fila 0 da exactamente la voraz en línea (mismas rutas y
    costo), con y sin control_frac; la fila 0 es en cada paso la elección de la voraz; las dimensiones son 9 y 10; los
    rasgos son finitos y la brecha al mejor es ≥ 0.
16. La edad de cada par medido coincide con la que da la hora de arranque de su flujo en el lanzador (1, 2 o 3
    ventanas) y la tendencia es 0 en los flujos activos en toda la ventana anterior y la actual.
17. clone(): avanzar la copia no cambia el original, y avanzar el original con las mismas acciones da el mismo
    resultado que la copia.
18. pair_A con historia da el mismo (medido, verdadero, t) que sin historia, con HIST_N ventanas; con demora de
    2 s lo que llega cambia respecto de 11 s.
19. La mirada hacia adelante (rasgos 8 y 9 de la observación 2) coincide con un cálculo independiente desde la
    cola en varios puntos del episodio (diferencia < 1e-5), también en una copia (clone) avanzada por su cuenta.
"""
import glob
import math
import os
import random
import statistics as st
import sys
import tempfile
import time

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import numpy as np  # noqa: E402
import flowsim.cost as C  # noqa: E402
from flowsim.env import AssignEnv, C_DIM, G_DIM, make_policy_random  # noqa: E402
from flowsim.net import Network  # noqa: E402
from flowsim.online import (C2_DIM, G2_DIM, HIST_N, STEP, WINDOW, NumpyScorer, OnlineAssignEnv,  # noqa: E402
                            capacity_index, consecutive_pairs, export_greedy_npz, pair_A, pair_pico, policy_capacity,
                            policy_greedy_hop, run_pair, totem_times)
from flowsim.traffic import CLIENT_GAP, Schedule  # noqa: E402
from flowsim.traffic import load_demands, load_totem_xml  # noqa: E402

SDN, TM, TOTEM = sys.argv[1:4]
net = Network(SDN)
HOP = 0.01
results = []


def check(name, ok, detail=""):
    results.append(ok)
    print("%-4s %s %s" % ("OK" if ok else "FALLA", name, detail), flush=True)


files = sorted(glob.glob(os.path.join(TOTEM, "**", "IntraTM-*.xml"), recursive=True))
times = totem_times(files)
M09 = load_demands(TM, "IntraTM-2005-01-02-09-00")
M13 = load_demands(TM, "IntraTM-2005-01-02-13-00")
J12 = load_totem_xml(times[[t for t in times if t.strftime("%m-%d %H:%M") == "01-09 12:00"][0]])

# 1. regresión frente a AssignEnv
worst_r, same_obs, n_steps = 0.0, True, 0
for dem in (M09, M13, J12):
    for sc in (1.0, 2.0):
        for mk in ("voraz", "azar"):
            pa = policy_greedy_hop(HOP) if mk == "voraz" else make_policy_random(7)
            pb = policy_greedy_hop(HOP) if mk == "voraz" else make_policy_random(7)
            ea = AssignEnv(net, {"m": dem}, scale=sc, hop_penalty=HOP)
            eb = OnlineAssignEnv(net, scale=sc, hop_penalty=HOP)
            oa, ob = ea.reset("m"), eb.reset_pair(dem, dem)
            while not ea.done():
                same_obs &= np.array_equal(oa["glob"], ob["glob"]) and np.array_equal(oa["cand"], ob["cand"])
                a, b = pa(oa), pb(ob)
                same_obs &= a == b
                oa, ra, _, _ = ea.step(a)
                ob, rb, _, _ = eb.step(b)
                worst_r = max(worst_r, abs(ra - rb))
                n_steps += 1
            same_obs &= eb.done() and abs(ea.summary()["cost"] - eb.summary()["cost"]) < 1e-9
check("1. lo medido = lo verdadero reproduce AssignEnv", same_obs and worst_r < 1e-12,
      "(%d pasos; diferencia máxima de recompensa %.1e)" % (n_steps, worst_r))

# 2-4. un par de 15 minutos a 2×
t_obj = [t for t in times if t.strftime("%m-%d %H:%M") == "01-09 13:00"][0]
prev = load_totem_xml(times[t_obj - STEP])
true = load_totem_xml(times[t_obj])
sc = 2.0
env = OnlineAssignEnv(net, scale=sc, hop_penalty=HOP, background="shortest")   # 2-4: la regla anterior, DD85
out = run_pair(env, policy_greedy_hop(HOP), prev, true)
CAPI = capacity_index(net)


def ind_cost(routing, dem, bg="shortest"):
    load = {}
    for sd, v in dem.items():
        if v > 0:
            dflt = net.kpaths[sd][CAPI[sd] if bg == "capacity" else 0]
            Network.add_path_load(load, routing.get(sd, dflt), v * sc)
    return C.network_cost(load, net.cap), load


c_true, load_true = ind_cost(env.routing, true)
c_meas, _ = ind_cost(env.routing, {sd: v for sd, v in prev.items() if sd in env.routing})
check("2. costo verdadero y medido frente a un evaluador independiente",
      abs(c_true - out["cost"]) < 1e-9 * max(1, c_true) and abs(c_meas - out["cost_measured"]) < 1e-9 * max(1, c_meas),
      "(verdadero %.4f / %.4f; medido %.4f / %.4f)" % (out["cost"], c_true, out["cost_measured"], c_meas))
bg = [sd for sd, v in true.items() if v > 0 and sd not in {k for k, w in prev.items() if w > 0}]
ok3 = out["n_background"] == len(bg) and len(bg) + out["n_decided"] >= len([v for v in true.values() if v > 0])
same_load = all(abs(env.load_true.get(k, 0.0) - load_true.get(k, 0.0)) < 1e-6 for k in net.dlinks)
check("3. carga de fondo: pares solo verdaderos, por el camino más corto", ok3 and same_load,
      "(%d pares de fondo; %d decididos; cargas verdaderas iguales enlace a enlace: %s)" % (
          out["n_background"], out["n_decided"], same_load))
bg_cost, _ = ind_cost({}, {sd: true[sd] for sd in bg})
expect = -(out["cost"] - bg_cost) - HOP * out["extra_hops"]
check("4. recompensa total = -(costo verdadero - costo de fondo) - castigo × saltos de más",
      abs(out["return"] - expect) < 1e-9 * max(1, abs(expect)), "(%.6f frente a %.6f)" % (out["return"], expect))

# 5. índice de pares
cp = consecutive_pairs(times)
check("5. consecutive_pairs reproduce T53", len(cp["train"]) == 10570 and len(cp["val"]) == 95,
      "(entrenamiento %d, validación %d)" % (len(cp["train"]), len(cp["val"])))

# 6. NumpyScorer frente a un cálculo independiente
rng = np.random.default_rng(0)
hid = 64
w = {"net_0_weight": rng.normal(size=(hid, G_DIM + C_DIM)).astype(np.float32), "net_0_bias": rng.normal(size=hid).astype(np.float32),
     "net_2_weight": rng.normal(size=(hid, hid)).astype(np.float32), "net_2_bias": rng.normal(size=hid).astype(np.float32),
     "net_4_weight": rng.normal(size=(1, hid)).astype(np.float32), "net_4_bias": rng.normal(size=1).astype(np.float32)}
with tempfile.TemporaryDirectory() as d:
    p = os.path.join(d, "w.npz")
    np.savez(p, q_form=np.array("afterstate"), gamma=np.array(0.99), hop_penalty=np.array(HOP),
             popart_mu=np.array(0.7), popart_sigma=np.array(3.2), **w)
    ns = NumpyScorer(p)
    obs = OnlineAssignEnv(net, scale=1.0, hop_penalty=HOP).reset_pair(M09, M09)
    q = ns.q(obs)
    ref = []
    for k in range(obs["cand"].shape[0]):
        x = np.concatenate([obs["glob"], obs["cand"][k]]).astype(np.float64)
        h1 = np.maximum(w["net_0_weight"].astype(np.float64) @ x + w["net_0_bias"], 0)
        h2 = np.maximum(w["net_2_weight"].astype(np.float64) @ h1 + w["net_2_bias"], 0)
        g = 3.2 * float((w["net_4_weight"].astype(np.float64) @ h2 + w["net_4_bias"])[0]) + 0.7
        c = obs["cand"]
        ref.append(-c[k, 5] - HOP * (c[k, 0] - c[0, 0]) * 10.0 + 0.99 * g)
    err = float(np.max(np.abs(q - np.array(ref)) / np.maximum(1.0, np.abs(ref))))
check("6. NumpyScorer frente a un cálculo independiente", err < 1e-4, "(error relativo máximo %.1e)" % err)

# 7. pares de tipo A
r = random.Random(1)
nm, nt, off, on = [], [], [], []
for _ in range(60):
    m, t, _ = pair_A(M09, r)
    hm, ht = {sd[0] for sd in m}, {sd[0] for sd in t}
    nm.append(len(hm)); nt.append(len(ht)); off.append(len(hm - ht)); on.append(len(ht - hm))
check("7. pares de tipo A", min(nm) > 0 and min(nt) > 0 and st.median(off) > 0 and st.median(on) > 0,
      "(hosts medidos %d, que llegan %d, se apagan %d, se prenden %d; medianas de 60 pares)" % (
          st.median(nm), st.median(nt), st.median(off), st.median(on)))

# 8. camino más corto por capacidad frente a la fase 2
jan9 = sorted(t for t in times if t.strftime("%m-%d") == "01-09")
e = OnlineAssignEnv(net, scale=2.0, hop_penalty=HOP)
ratios, bad = [], 0
for t in jan9:
    T = load_totem_xml(times[t])
    oc = run_pair(e, policy_capacity(net), T, T)
    oo = run_pair(e, policy_greedy_hop(HOP), T, T)
    ratios.append(oc["cost"] / oo["cost"])
    bad += int(oc["links_over_1"] > 0 and oo["links_over_1"] == 0)
med = st.median(ratios)
check("8. camino por capacidad = fase 2", len(jan9) == 96 and abs(med - 1.033) < 5e-4 and abs(min(ratios) - 1.009) < 5e-4
      and abs(max(ratios) - 1.234) < 5e-4 and bad == 0,
      "(%d intervalos; mediana %.4f, mín %.4f, máx %.4f; con enlace sobre 1 solo en el de capacidad: %d)" % (
          len(jan9), med, min(ratios), max(ratios), bad))

# 9. la red en cero = la voraz en línea
with tempfile.TemporaryDirectory() as d:
    p = os.path.join(d, "g.npz")
    export_greedy_npz(p, 0.99, HOP)
    ns = NumpyScorer(p)
    gp = policy_greedy_hop(HOP)
    n9, diff9 = 0, 0
    for m, t in ((M09, M09), (prev, true), pair_A(M13, random.Random(3))[:2]):
        for sc in (1.0, 2.0):
            e = OnlineAssignEnv(net, scale=sc, hop_penalty=HOP)
            o = e.reset_pair(m, t)
            while o is not None:
                a_n, a_g = ns.act(o), gp(o)
                diff9 += int(a_n != a_g)
                n9 += 1
                o, _, _, _ = e.step(a_g)
check("9. red en cero = voraz en línea", n9 > 0 and diff9 == 0, "(%d pasos, %d acciones distintas)" % (n9, diff9))

# 10. lo no medido por capacidad (DD88)
env = OnlineAssignEnv(net, scale=sc, hop_penalty=HOP)   # por omisión: background="capacity"
out = run_pair(env, policy_greedy_hop(HOP), prev, true)
c_true, load_true = ind_cost(env.routing, true, "capacity")
same_load = all(abs(env.load_true.get(k, 0.0) - load_true.get(k, 0.0)) < 1e-6 for k in net.dlinks)
bg_cost, _ = ind_cost({}, {sd: true[sd] for sd in bg}, "capacity")
expect = -(out["cost"] - bg_cost) - HOP * out["extra_hops"]
check("10. lo no medido por el camino por capacidad", env.background == "capacity" and same_load
      and abs(c_true - out["cost"]) < 1e-9 * max(1, c_true) and abs(out["return"] - expect) < 1e-9 * max(1, abs(expect)),
      "(%d pares de fondo; cargas iguales: %s; costo %.4f / %.4f; retorno %.6f / %.6f)" % (
          out["n_background"], same_load, out["cost"], c_true, out["return"], expect))

# 11. el agente decide solo las demandas grandes
ok11, det11 = True, []
for lab, (m, t) in (("misma", (M09, M09)), ("15min", (prev, true)), ("A", pair_A(M13, random.Random(5))[:2])):
    ea = OnlineAssignEnv(net, scale=2.0, hop_penalty=HOP)
    eb = OnlineAssignEnv(net, scale=2.0, hop_penalty=HOP, control_frac=0.9)
    ra, rb = run_pair(ea, policy_greedy_hop(HOP), m, t), run_pair(eb, policy_greedy_hop(HOP), m, t)
    v = sorted((x for x in m.values() if x > 0), reverse=True)
    n90 = next(i + 1 for i in range(len(v)) if sum(v[:i + 1]) >= 0.9 * sum(v) * (1 - 1e-12))
    same = ea.routing == eb.routing and ra["cost"] == rb["cost"]
    ok11 = ok11 and same and rb["n_controlled"] == n90 and abs(rb["return"] - ra["return"]) < 1e-9 * max(1, abs(ra["return"]))
    det11.append("%s: decide %d de %d, mismas rutas y costo %s" % (lab, rb["n_controlled"], rb["n_decided"], same))
check("11. el agente decide solo las demandas grandes (90 % del volumen)", ok11, "(" + "; ".join(det11) + ")")

# 12. recompensas normalizadas
ok12, det12, flips, steps12 = True, [], 0, 0
for lab, (m, t) in (("misma", (M09, M09)), ("15min", (prev, true)), ("A", pair_A(M13, random.Random(5))[:2])):
    en = OnlineAssignEnv(net, scale=2.0, hop_penalty=HOP, reward_norm=True, control_frac=0.9)
    eu = OnlineAssignEnv(net, scale=2.0, hop_penalty=HOP, control_frac=0.9)
    on, ou = en.reset_pair(m, t), eu.reset_pair(m, t)
    z = 1.0 / en.rscale
    gn, gu = policy_greedy_hop(0.0), policy_greedy_hop(HOP)
    retn = retu = 0.0
    while not eu.done():
        an, au = gn(on), gu(ou)
        flips += int(an != au)
        steps12 += 1
        on, rn, _, _ = en.step(au)
        ou, ru, _, _ = eu.step(au)
        retn += rn
        retu += ru
    err = abs(retn * z - retu) / max(1e-12, abs(retu))
    ok12 = ok12 and err < 1e-9
    det12.append("%s: Z %.4f, error del retorno %.1e" % (lab, z, err))
check("12. recompensas normalizadas", ok12 and flips <= 0.01 * steps12,
      "(" + "; ".join(det12) + "; voraz normalizada distinta en %d de %d pasos)" % (flips, steps12))

# 13. pares pico
pm, pt = pair_pico(M09, random.Random(11))
n_pairs = sum(1 for v in M09.values() if v > 0)
ch = [(pt[sd] / M09[sd]) for sd in M09 if M09[sd] > 0 and pt[sd] != M09[sd]]
check("13. pares pico", pm == M09 and len(ch) == round(0.1 * n_pairs) and min(ch) >= 2.0 and max(ch) <= 4.0,
      "(%d pares con demanda; %d crecen, factores entre %.2f y %.2f)" % (n_pairs, len(ch), min(ch), max(ch)))

# 14. base rápida = voraz sobre la observación completa
diff14, n14 = 0, 0
for lab, (m, t) in (("misma", (M09, M09)), ("15min", (prev, true)), ("A", pair_A(M13, random.Random(5))[:2]),
                    ("pico", pair_pico(M09, random.Random(4)))):
    for sc_ in (1.0, 3.0):
        e = OnlineAssignEnv(net, scale=sc_, hop_penalty=HOP)
        o = e.reset_pair(m, t)
        while o is not None:
            a = policy_greedy_hop(HOP)(o)
            diff14 += int(e._base_action_fast() != a)
            n14 += 1
            o, _, _, _ = e.step(a)
check("14. base rápida = voraz sobre la observación completa", n14 > 0 and diff14 == 0,
      "(%d pasos, %d diferencias)" % (n14, diff14))

# 15. observación 2 con los 5 mejores: la fila 0 es la voraz
ok15, det15, bad_rows, feats_ok = True, [], 0, True
for lab, (m, t) in (("misma", (M09, M09)), ("15min", (prev, true)), ("A", pair_A(M13, random.Random(5))[:2]),
                    ("pico", pair_pico(M09, random.Random(4)))):
    for cf in (1.0, 0.9):
        ea = OnlineAssignEnv(net, scale=2.0, hop_penalty=HOP, control_frac=cf)
        eb = OnlineAssignEnv(net, scale=2.0, hop_penalty=HOP, control_frac=cf, reward_norm=True, obs_version=2, topk=5)
        ra = run_pair(ea, policy_greedy_hop(HOP), m, t)
        ob = eb.reset_pair(m, t)
        while ob is not None:
            base_a = policy_greedy_hop(HOP)(super(OnlineAssignEnv, eb)._obs())
            bad_rows += int(int(ob["cand_idx"][0]) != base_a)
            feats_ok &= (ob["glob"].shape == (G2_DIM,) and ob["cand"].shape == (5, C2_DIM) and bool(np.isfinite(ob["glob"]).all())
                         and bool(np.isfinite(ob["cand"]).all()) and bool((ob["cand"][:, 7] >= 0).all()))
            ob, _, _, _ = eb.step(0)
        same = ea.routing == eb.routing and abs(ra["cost"] - eb.summary()["cost"]) < 1e-12 * max(1.0, ra["cost"])
        ok15 = ok15 and same
        det15.append("%s%s %s" % (lab, "" if cf >= 1 else " 90 %", "igual" if same else "DISTINTO"))
check("15. observación 2 con los 5 mejores: la fila 0 es la voraz", ok15 and bad_rows == 0 and feats_ok,
      "(%s; filas 0 distintas de la voraz: %d; rasgos finitos y con la forma esperada: %s)" % (
          ", ".join(det15), bad_rows, feats_ok))

# 16. historia: edad y tendencia frente a la hora de arranque de cada flujo
rng16 = random.Random(16)
ok16, n16, bad16, flat16 = True, 0, 0, 0
for trial in range(6):
    hosts = list(range(1, 24))
    rng16.shuffle(hosts)
    sch = Schedule(M09, "A", launch={h: CLIENT_GAP * i for i, h in enumerate(hosts)})
    t16 = 10.0 * rng16.randrange(4, 14)
    meas = sch.active_mean(t16 - WINDOW, t16)
    hist = [sch.active_mean(max(0.0, t16 - WINDOW * (j + 2)), max(0.0, t16 - WINDOW * (j + 1))) for j in range(HIST_N)]
    e = OnlineAssignEnv(net, scale=2.0, hop_penalty=HOP, reward_norm=True, obs_version=2, topk=5)
    e.reset_pair(meas, meas, hist)
    for sd, v in meas.items():
        if v <= 0:
            continue
        s0, s1 = sch.window(sd)
        # la ventana más vieja en que el flujo está activo, contando hacia atrás sin huecos
        exp_age = 1
        for j in range(HIST_N):
            a_, b_ = t16 - WINDOW * (j + 2), t16 - WINDOW * (j + 1)
            if min(b_, s1) - max(a_, s0) > 0 and b_ > 0:
                exp_age += 1
            else:
                break
        n16 += 1
        bad16 += int(e.age[(sd[0], sd[1])] != exp_age)
        full_prev = s0 <= t16 - 2 * WINDOW and s1 >= t16
        if full_prev:
            flat16 += 1
            ok16 &= abs(e.trend[sd]) < 1e-9
check("16. historia: edad y tendencia", n16 > 0 and bad16 == 0 and ok16,
      "(%d pares medidos en 6 muestras; edades distintas: %d; con tendencia 0 por estar activos en las dos ventanas: %d)" % (
          n16, bad16, flat16))

# 17. clone
e = OnlineAssignEnv(net, scale=2.0, hop_penalty=HOP, reward_norm=True, obs_version=2, topk=5, control_frac=0.9)
o = e.reset_pair(prev, true)
for _ in range(10):
    o, _, _, _ = e.step(1 if o["cand"].shape[0] > 1 else 0)
snap = (dict(e.load), dict(e.load_true), dict(e.routing), e.i, e.cost_true)
cl = e.clone()
oc = cl._obs()
acts = []
while not cl.done():
    a = len(acts) % 3 if oc is not None and oc["cand"].shape[0] > 2 else 0
    acts.append(a)
    oc, _, _, _ = cl.step(a)
unchanged = snap == (dict(e.load), dict(e.load_true), dict(e.routing), e.i, e.cost_true)
o = e._obs()
for a in acts:
    o, _, _, _ = e.step(a)
check("17. clone", unchanged and e.summary() == cl.summary(), "(original intacto: %s; mismas acciones, mismo resultado: %s)" % (
    unchanged, e.summary() == cl.summary()))

# 18. pair_A con historia y demora
pa = pair_A(M13, random.Random(21))
pb = pair_A(M13, random.Random(21), with_hist=True)
pc = pair_A(M13, random.Random(21), delay=2.0)
check("18. pair_A con historia y demora", pa == pb[:3] and len(pb[3]) == HIST_N and pc[2] == pa[2] and pc[1] != pa[1],
      "(mismo par: %s; ventanas de historia: %d; con 2 s cambia lo que llega: %s)" % (pa == pb[:3], len(pb[3]), pc[1] != pa[1]))

# 19. mirada hacia adelante frente a un cálculo independiente
CAPI19 = capacity_index(net)


def la_indep(e):
    (s_, d_), vol = e.queue[e.i]
    proj = {}
    for (sd, v) in e.queue[e.i + 1:]:
        Network.add_path_load(proj, net.kpaths[sd][CAPI19[sd]], v)
    out = []
    for a in e._cmap:
        p = net.kpaths[(s_, d_)][int(a)]
        lk = list(zip(p[:-1], p[1:]))
        cp = [net.cap[(u, v) if u < v else (v, u)] for u, v in lk]
        mx = max((e.load.get(l, 0.0) + vol + proj.get(l, 0.0)) / c for l, c in zip(lk, cp))
        mn = sum(proj.get(l, 0.0) / c for l, c in zip(lk, cp)) / len(lk)
        out.append((math.log1p(mx), math.log1p(mn)))
    return np.array(out)


worst19, n19 = 0.0, 0
for m_, t_ in ((M09, M09), (prev, true)):
    e = OnlineAssignEnv(net, scale=2.5, hop_penalty=HOP, reward_norm=True, obs_version=2, topk=5, control_frac=0.9)
    o = e.reset_pair(m_, t_)
    k = 0
    while o is not None:
        if k % 7 == 0:
            worst19 = max(worst19, float(np.abs(o["cand"][:, 8:10] - la_indep(e)).max()))
            n19 += 1
        if k == 20:
            c19 = e.clone()
            oc = c19._obs()
            for _ in range(5):
                oc, _, _, _ = c19.step(1)
            worst19 = max(worst19, float(np.abs(oc["cand"][:, 8:10] - la_indep(c19)).max()))
        o, _, _, _ = e.step(k % 2)
        k += 1
check("19. mirada hacia adelante", n19 > 0 and worst19 < 1e-5, "(%d puntos; diferencia máxima %.1e)" % (n19, worst19))

# tiempos por episodio, con la voraz
for lab, (m, t) in (("misma", (M09, M09)), ("15min", (prev, true)), ("A", pair_A(M09, random.Random(2))[:2])):
    e = OnlineAssignEnv(net, scale=2.0, hop_penalty=HOP)
    t0 = time.time()
    o = run_pair(e, policy_greedy_hop(HOP), m, t)
    print("     tiempo de un episodio %-5s: %d decisiones, %.2f s" % (lab, o["n_decided"], time.time() - t0))
print("\n%d de %d pruebas OK" % (sum(results), len(results)))
sys.exit(0 if all(results) else 1)
