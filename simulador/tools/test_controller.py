"""Pruebas del controlador del sistema propio (flowsim 0.8, fase 3). Solo NumPy: corren en el chat y en el equipo.

Uso: python3 -I tools/test_controller.py <SDNapps_proac> <geant23_tm_from_iperf3.csv> [<modelo (d) .npz> <config.json>]

Lo esperado (escrito antes de correrlas, 25 nov): todas dicen OK.
 1. capacity_routing: los 506 pares, cada camino va de s a d y es el de capacity_index.
 2. routing_J del enrutamiento de la regla base es la J medida del entorno (cost_now + castigo × saltos de más),
    con error relativo < 1e-9, a 1× y 2,5× en tres horas.
 3. La decisión de la regla base es exactamente la de run_pair con OnlineAssignEnv y policy_greedy_hop (la voraz en
    línea de la evaluación); los pares sin demanda medida quedan por el camino por capacidad.
 4. Umbral de estabilidad: desde el camino por capacidad, la primera ronda a 2× cambia; con la misma demanda no hay
    nada distinto y no cambia; con umbral 1 (100 %) nunca cambia; con umbral 0 sigue a la decisión.
 5. Con un modelo (d) de red en cero, (d) decide exactamente lo mismo que la regla base (la fila 0 es la base).
 6. La historia: las 2 últimas ventanas, de la más reciente a la más vieja; al empezar, ventanas vacías.
 7. demand.json -> demanda medida (sin los pares con tasa 0) y enrutamiento -> drl_paths.json (23 × 22 caminos).
 8. (con el modelo) Las opciones del .npz son las de la corrida (topk 5, observación 2, 90 % del volumen, castigo
    0,01) y el controlador con (d) decide exactamente lo mismo que la evaluación (run_pair con AdvScorer y la misma
    historia), en tres horas a 1×, 2× y 3×.
"""
import json
import os
import random
import sys
import tempfile

import numpy as np

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from flowsim import controller as K  # noqa: E402
from flowsim.adv import AdvScorer  # noqa: E402
from flowsim.net import Network  # noqa: E402
from flowsim.online import OnlineAssignEnv, capacity_index, policy_greedy_hop, run_pair  # noqa: E402
from flowsim.traffic import load_demands  # noqa: E402

SDN, TM = sys.argv[1:3]
MODEL = sys.argv[3] if len(sys.argv) > 3 else None
CONFIG = sys.argv[4] if len(sys.argv) > 4 else None
LAM = 0.01
HOURS = ("03", "09", "13")
R = []


def check(name, cond, detail=""):
    R.append((name, bool(cond), detail))


def matrix(h, scale, drop=0.0, seed=0):
    m = load_demands(TM, "IntraTM-2005-01-02-%s-00" % h, scale)
    rng = random.Random(seed)
    return {sd: v for sd, v in m.items() if v > 0 and rng.random() >= drop}


def main():
    net = Network(SDN)
    cap = K.capacity_routing(net)
    idx = capacity_index(net)
    check("1. camino por capacidad para los 506 pares", len(cap) == 506 and all(
        p[0] == s and p[-1] == d and p == net.kpaths[(s, d)][idx[(s, d)]] for (s, d), p in cap.items()))

    errs, same, n = [], True, 0
    for h in HOURS:
        for sc in (1.0, 2.5):
            meas = matrix(h, sc, drop=0.3, seed=int(h))   # un 30 % de los pares sin tasa
            c = K.Controller(net, K.BASE, hop_penalty=LAM)
            routing, _ = c.decide(meas)
            env = OnlineAssignEnv(net, 1.0, LAM, "volume", 0, background="capacity")
            out = run_pair(env, policy_greedy_hop(LAM), meas, meas)
            j_env = env.cost_now + LAM * out["extra_hops"]
            errs.append(abs(K.routing_J(net, routing, meas, LAM) - j_env) / j_env)
            same &= all(routing[sd] == env.routing[sd] for sd in env.routing)
            same &= all(routing[sd] == cap[sd] for sd in routing if sd not in env.routing)
            n += 1
    check("2. routing_J = J medida del entorno (error relativo máx. %.1e)" % max(errs), max(errs) < 1e-9)
    check("3. la regla base decide lo mismo que la voraz en línea de la evaluación (%d casos)" % n, same)

    meas = matrix("09", 2.0)
    c = K.Controller(net, K.BASE, hop_penalty=LAM, stability=0.01)
    r1, i1 = c.cycle(meas)
    r2, i2 = c.cycle(meas)
    check("4a. primera ronda a 2×: cambia desde el camino por capacidad", i1["cambia"] and i1["mejora"] >= 0.01, i1)
    check("4b. misma demanda: nada distinto, no cambia", not i2["cambia"] and i2["pares_distintos"] == 0 and r2 == r1, i2)
    c100 = K.Controller(net, K.BASE, hop_penalty=LAM, stability=1.0)
    r, i = c100.cycle(meas)
    check("4c. umbral 1: se mantiene el camino por capacidad", not i["cambia"] and r == cap, i)
    c0 = K.Controller(net, K.BASE, hop_penalty=LAM, stability=0.0)
    m2 = matrix("13", 2.0)
    prev, _ = c0.cycle(meas)
    new, _ = c0.decide(m2)
    r, i = c0.cycle(m2)
    check("4d. umbral 0: cambia si hay pares distintos y la J no empeora", i["cambia"] == (
        i["pares_distintos"] > 0 and i["mejora"] >= 0) and r == (new if i["cambia"] else prev), i)

    if MODEL:
        z = dict(np.load(MODEL, allow_pickle=False))
        for k in list(z):
            if k[0] in "Wb" and k[1:].isdigit():
                z[k] = np.zeros_like(z[k])
        zero = os.path.join(tempfile.mkdtemp(), "cero.npz")
        np.savez(zero, **z)
        ok = True
        for h in HOURS:
            for sc in (1.0, 2.0, 3.0):
                meas = matrix(h, sc)
                rb, _ = K.Controller(net, K.BASE, hop_penalty=LAM).decide(meas)
                rd, info = K.Controller(net, K.ADV, model=zero, hop_penalty=LAM).decide(meas)
                ok &= rb == rd and info["n_desvios"] == 0
        check("5. (d) con la red en cero = la regla base (9 casos)", ok)

    c = K.Controller(net, K.BASE, hop_penalty=LAM)
    check("6a. al empezar, 2 ventanas vacías", c.history() == [{}, {}])
    ms = [matrix(h, 1.0) for h in HOURS]
    for m in ms:
        c.cycle(m)
    check("6b. después: las dos últimas, de la más reciente a la más vieja", c.history() == [ms[2], ms[1]])

    pay = {"tasas_bps": {"1-2": 1000.0, "2-1": 0.0, "3-4": 5.5}}
    check("7a. demand.json: sin los pares con tasa 0", K.from_rates(pay) == {(1, 2): 1000.0, (3, 4): 5.5})
    dp = K.to_drl_paths(cap)
    check("7b. drl_paths.json: 23 × 22 caminos con el formato del controlador", len(dp) == 23 and all(
        len(v) == 22 and all(isinstance(p, list) and len(p) == 1 for p in v.values()) for v in dp.values())
        and dp["1"]["2"] == [cap[(1, 2)]])

    if MODEL and CONFIG:
        cfg = json.load(open(CONFIG))
        st = K.model_settings(MODEL)
        check("8a. opciones del modelo = las de la corrida", st["topk"] == cfg["topk"] and st["obs_version"] ==
              cfg["obs_version"] and abs(st["control_frac"] - cfg["control_frac"]) < 1e-12 and
              abs(st["hop_penalty"] - cfg["hop_penalty"]) < 1e-12, (st, {k: cfg[k] for k in ("topk", "obs_version", "control_frac", "hop_penalty")}))
        sc_ = AdvScorer(MODEL)
        ok, ndev, n = True, 0, 0
        for h in HOURS:
            for sc in (1.0, 2.0, 3.0):
                c = K.Controller(net, K.ADV, model=MODEL, hop_penalty=LAM)
                hist = []
                for k, m in enumerate([matrix(h, sc, drop=0.2, seed=s) for s in (1, 2, 3)]):
                    rd, info = c.decide(m)
                    env = OnlineAssignEnv(net, 1.0, LAM, "volume", 0, background=cfg["background"],
                                          control_frac=cfg["control_frac"], reward_norm=cfg["reward_norm"],
                                          obs_version=cfg["obs_version"], topk=cfg["topk"])
                    run_pair(env, sc_.act, m, m, (hist + [{}, {}])[:2])
                    ok &= all(rd[sd] == env.routing[sd] for sd in env.routing)
                    ndev += info["n_desvios"]
                    n += 1
                    c.cycle(m)
                    hist = ([m] + hist)[:2]
        check("8b. (d) en el controlador = (d) en la evaluación (%d decisiones; %d desvíos de la base)" % (n, ndev), ok)

    ok = sum(1 for _, c_, _ in R if c_)
    for name, c_, d in R:
        print("%s  %s%s" % ("OK  " if c_ else "FALLA", name, "" if c_ else "  -> %s" % (d,)))
    print("%d de %d pruebas OK" % (ok, len(R)))
    sys.exit(0 if ok == len(R) else 1)


if __name__ == "__main__":
    main()
