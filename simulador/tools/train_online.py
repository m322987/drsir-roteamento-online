"""Entrena la DQN en línea (flowsim 0.7) con pares (lo medido -> lo que llega) y elige su mejor punto con la validación.

Uso (desde la carpeta de flowsim, con drsir-rl activo):
  python tools/train_online.py --sdn <SDNapps_proac> --totem <carpeta TOTEM> --out <carpeta> [opciones]
  ... --smoke            prueba mínima: 3 episodios, CPU, validación con dos horas (~1 min)
  ... --agent greedy     agente de reemplazo sin PyTorch: la regla base; no aprende (prueba el guion: puntaje 1,0000)

Configuraciones (DD79): (a) --q-form afterstate; (b) --q-form direct; (c) --q-form afterstate --popart. Todas con
castigo 0,01 por salto de más (DD57). Selección (DD70): el mejor punto de validación por semilla (aquí) y, entre
configuraciones, la mejor media entre semillas (compare_online.py).

- Entorno: online.OnlineAssignEnv, con dos cuentas (DD81): lo que ve el agente sale de lo medido; la recompensa, de
  lo verdadero. Los pares sin demanda medida van por el camino por capacidad (DD88). La regla base, contra la que se
  mide todo, es la voraz en línea con esa misma regla.
- 0.6.1 (DD89): --control-frac f: el agente decide solo las demandas grandes que cubren la fracción f del volumen
  medido; las chicas, la regla base. --reward-norm: recompensas y cand[:, 5] divididos por la J de la regla base con
  lo medido (constante en el episodio). Se guarda el modelo de cada punto de evaluación (model_ep<N>.npz).
- Pares de entrenamiento: "misma", "15min", "A" y "pico", con los pesos de --pair-mix (1,1,1,1 por defecto,
  declarados antes de entrenar). Ni las matrices ni los pares tocan el día de prueba o el de validación (T53).
  Escala al azar en --scale-range y el mismo ruido por par en las dos matrices (--noise).
- Validación: el 9 de enero, a las escalas de --eval-scales (1, 2, 2,5 y 3: la carga real, la alta de DD84 y la
  saturación); conjuntos y puntaje (DD90: media por tipo y escala de ΣJ/ΣJ base) en online_eval.py.
- 0.7 (DD91, DD92): --obs-version 2 (rasgos acotados e historia por par; implica --reward-norm), --topk K (el agente
  elige entre los K mejores candidatos de la base; la fila 0 es la base) y --a-delay (la demora entre medir e
  instalar de los pares A: 2 s para el controlador propio; 11 s, la vuelta de DRSIR). Los pares de entrenamiento
  salen de adv.TrainPairs, los mismos que usa el método (d).
- LA PRUEBA NO SE CALCULA AQUÍ (DD84): la calcula compare_online.py una sola vez, después de elegir la configuración.
- La compuerta C de cada semilla se escribe en gate_C.txt como información; la que cuenta es la de la configuración
  elegida, que recalcula compare_online.py con model_best.npz.

Salidas en --out: config.json, train_log.csv, eval_log.csv, best.json, gate_C.txt, model_best.npz y, con la DQN,
model_best.pt y model_final.pt. Código de salida 2 si el evaluador en NumPy no reproduce la red (paridad).
"""
import argparse
import csv
import json
import math
import os
import random
import statistics as st
import sys
import time

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from flowsim.env import policy_shortest  # noqa: E402
from flowsim.net import Network  # noqa: E402
from flowsim.adv import TrainPairs  # noqa: E402
from flowsim.env import C_DIM, G_DIM  # noqa: E402
from flowsim.online import (C2_DIM, G2_DIM, INSTALL_DELAY, PAIR_TYPES, NumpyScorer, OnlineAssignEnv,  # noqa: E402
                            export_greedy_npz, policy_greedy_hop)
from flowsim.online_eval import (VAL_SEED, build_sets, decisions_per_episode, eval_set, gate_c,  # noqa: E402
                                 medians_by, score)
from flowsim.traffic import load_totem_xml  # noqa: E402

EVAL_COLS = ["episode", "type", "item", "scale", "policy", "cost", "cost_measured", "max_util", "links_over_1",
             "stretch_hops", "extra_hops", "J"]


class GreedyStub:
    """Agente de reemplazo sin PyTorch: actúa como la regla base y no aprende. Prueba el guion de punta a punta; su
    model_best.npz (red en cero, afterstate) hace que NumpyScorer también sea la regla base. hop: el castigo del r̂
    del agente (0 con --reward-norm, donde ya está en cand[:, 5])."""

    def __init__(self, hop, gamma, rows_sorted=False, dims=(G_DIM, C_DIM)):
        """rows_sorted: con topk, la fila 0 es la base y el reemplazo la elige siempre."""
        self.pol = (lambda o: 0) if rows_sorted else policy_greedy_hop(hop)
        self.hop, self.gamma, self.dims = hop, gamma, dims

    def act(self, obs, greedy=False):
        return self.pol(obs)

    def remember(self, *a):
        pass

    def learn(self):
        return None

    def eps(self):
        return 0.0

    def snapshot(self):
        return None

    def restore(self, snap):
        pass

    def export_npz(self, path):
        export_greedy_npz(path, self.gamma, self.hop, *self.dims)


def write_rows(w, ep, res, lab):
    for (typ, iid, sc), r in sorted(res.items()):
        w.writerow([ep, typ, iid, sc, lab, round(r["cost"], 6), round(r["cost_measured"], 6), round(r["max_util"], 5),
                    r["links_over_1"], round(r["stretch_hops"], 5), r["extra_hops"], round(r["J"], 6)])


def parity_check(agent, net, sets, scale, lam, npz, envkw, max_obs=2000):
    """Compara la Q de PyTorch con la de NumpyScorer (model_best.npz) en observaciones de la validación. Error y
    empates, en la escala de float32: |ΔQ| / máx(1, |Q|, |μ| + σ) < 1e-4; una acción distinta solo se acepta si los
    dos mejores candidatos están a menos de 1e-5 × esa misma escala (empate numérico)."""
    ns = NumpyScorer(npz)
    pa = abs(ns.mu) + ns.sigma
    env = OnlineAssignEnv(net, scale=scale, hop_penalty=lam, **envkw)
    worst, n, diff, diff_real = 0.0, 0, 0, 0
    for typ in PAIR_TYPES:
        for item in sets[typ][:3]:
            obs = env.reset_pair(item[1], item[2], item[3] if len(item) > 3 else None)
            while obs is not None and n < max_obs:
                qt, qn = agent.q_values(obs), ns.q(obs)
                worst = max(worst, float(np.max(np.abs(qt - qn) / np.maximum(max(1.0, pa), np.abs(qt)))))
                if int(np.argmax(qt)) != int(np.argmax(qn)):
                    diff += 1
                    top = np.sort(qt)[-2:]
                    diff_real += int(top[1] - top[0] >= 1e-5 * max(1.0, pa, float(np.abs(qt).max())))
                n += 1
                obs, _, _, _ = env.step(int(np.argmax(qt)))
    ok = worst < 1e-4 and diff_real == 0
    return ok, "%d observaciones; error relativo máximo de Q %.1e; acciones distintas %d (fuera de empate numérico %d)" % (
        n, worst, diff, diff_real)


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--sdn", required=True, help="carpeta SDNapps_proac (bw_r.txt y k_paths.json)")
    ap.add_argument("--totem", required=True, help="carpeta con los IntraTM-*.xml del conjunto público")
    ap.add_argument("--out", required=True)
    ap.add_argument("--val-day", default="2005-01-09")
    ap.add_argument("--test-day", default="2005-01-02", help="solo para dejarlo fuera del entrenamiento")
    ap.add_argument("--episodes", type=int, default=1000)
    ap.add_argument("--eval-every", type=int, default=125)
    ap.add_argument("--scale-range", default="0.8,2.5")
    ap.add_argument("--noise", type=float, default=0.3)
    ap.add_argument("--eval-scales", default="1,2,2.5,3")
    ap.add_argument("--high", type=float, default=2.0, help="escala de carga alta (DD84)")
    ap.add_argument("--pair-mix", default="1,1,1,1", help="pesos de los tipos misma,15min,A,pico")
    ap.add_argument("--a-per-matrix", type=int, default=2)
    ap.add_argument("--background", default="capacity", choices=["shortest", "capacity"],
                    help="por dónde van los pares sin demanda medida (DD88: capacity)")
    ap.add_argument("--control-frac", type=float, default=1.0,
                    help="fracción del volumen medido que decide el agente (las demandas grandes); el resto, la base")
    ap.add_argument("--reward-norm", action="store_true", help="normalizar por la J de la regla base con lo medido")
    ap.add_argument("--obs-version", type=int, default=1, choices=[1, 2], help="2: rasgos acotados e historia (0.7)")
    ap.add_argument("--topk", type=int, default=None, help="el agente elige entre los K mejores candidatos de la base")
    ap.add_argument("--a-delay", type=float, default=INSTALL_DELAY, help="demora entre medir e instalar en los pares A")
    ap.add_argument("--q-form", default="afterstate", choices=["direct", "afterstate"])
    ap.add_argument("--popart", action="store_true")
    ap.add_argument("--popart-beta", type=float, default=3e-4)
    ap.add_argument("--hop-penalty", type=float, default=0.01)
    ap.add_argument("--lr", type=float, default=1e-3)
    ap.add_argument("--gamma", type=float, default=0.99)
    ap.add_argument("--eps-frac", type=float, default=0.4, help="fracción del entrenamiento en que epsilon llega a 0,05")
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--device", default="cuda")
    ap.add_argument("--agent", default="dqn", choices=["dqn", "greedy"])
    ap.add_argument("--smoke", action="store_true")
    a = ap.parse_args()
    if a.smoke:
        a.episodes, a.eval_every, a.device = 3, 3, "cpu"
    mix = [float(x) for x in a.pair_mix.split(",")]
    if len(mix) != len(PAIR_TYPES) or min(mix) < 0 or sum(mix) <= 0:
        sys.exit("--pair-mix necesita %d pesos no negativos (%s)" % (len(PAIR_TYPES), ",".join(PAIR_TYPES)))
    if not 0.0 < a.control_frac <= 1.0:
        sys.exit("--control-frac debe estar en (0, 1]")
    if (a.obs_version == 2 or a.topk is not None) and not a.reward_norm:
        a.reward_norm = True
        print("--obs-version 2 y --topk usan el costo normalizado: se activa --reward-norm", flush=True)
    lo, hi = (float(x) for x in a.scale_range.split(","))
    scales = [float(x) for x in a.eval_scales.split(",")]
    if a.high not in scales:
        sys.exit("--high tiene que estar entre las escalas de --eval-scales")
    lam = a.hop_penalty
    os.makedirs(a.out, exist_ok=True)
    if os.path.exists(os.path.join(a.out, "best.json")):
        sys.exit("%s ya tiene una corrida terminada (best.json); usa otra carpeta" % a.out)
    rng = random.Random(a.seed)
    net = Network(a.sdn)

    try:
        pairs = TrainPairs(a.totem, mix, (lo, hi), a.noise, a.a_delay, with_hist=a.obs_version == 2,
                           test_day=a.test_day, val_day=a.val_day)
    except ValueError as e:
        sys.exit(str(e))
    times, train_t, cp = pairs.times, pairs.train_t, {"train": pairs.cp}
    _cache = {}

    def load_cached(t):  # solo para la validación (≈ 50 matrices); el entrenamiento lee del disco
        if t not in _cache:
            _cache[t] = load_totem_xml(times[t])
        return _cache[t]

    val = build_sets(times, load_cached, a.val_day, VAL_SEED, a.a_per_matrix, smoke=a.smoke, a_delay=a.a_delay,
                     with_hist=True)
    dpe = decisions_per_episode(val, mix, a.control_frac)
    eps_steps = max(1000, int(a.eps_frac * a.episodes * dpe))
    cfg = dict(vars(a), flowsim="0.7", eps_steps=eps_steps, decisions_per_episode=round(dpe, 1),
               n_train_matrices=len(train_t), n_train_pairs_15min=len(cp["train"]),
               n_val={k: len(v) for k, v in val.items()})
    json.dump(cfg, open(os.path.join(a.out, "config.json"), "w"), indent=1)
    print("entrenamiento: %d matrices y %d pares de 15 min (sin %s ni %s); mezcla %s = %s" % (
        len(train_t), len(cp["train"]), a.test_day, a.val_day, "/".join(PAIR_TYPES), a.pair_mix), flush=True)
    print("validación (%s): %s; escalas %s; ~%.0f decisiones del agente por episodio -> epsilon llega a 0,05 en %d pasos" % (
        a.val_day, ", ".join("%s %d" % (k, len(v)) for k, v in val.items()), a.eval_scales, dpe, eps_steps), flush=True)
    print("lo no medido por %s; el agente decide %s; recompensas %s" % (
        "el camino por capacidad (DD88)" if a.background == "capacity" else "el camino más corto (DD85)",
        "todo" if a.control_frac >= 1.0 else "las demandas grandes hasta el %.0f %% del volumen" % (100 * a.control_frac),
        "normalizadas por la J de la base" if a.reward_norm else "sin normalizar"), flush=True)
    hop_agent = 0.0 if a.reward_norm else lam     # con --reward-norm el castigo ya está en cand[:, 5]
    envkw = dict(background=a.background, control_frac=a.control_frac, reward_norm=a.reward_norm,
                 obs_version=a.obs_version, topk=a.topk)
    dims = (G2_DIM, C2_DIM) if a.obs_version == 2 else (G_DIM, C_DIM)
    print("observación %d (%d + %d rasgos); candidatos: %s; demora de los pares A: %g s" % (
        a.obs_version, dims[0], dims[1], "los %d mejores de la base" % a.topk if a.topk else "los 20", a.a_delay),
        flush=True)

    if a.agent == "dqn":
        import torch
        from flowsim.dqn import Agent
        if a.device == "cuda" and not torch.cuda.is_available():
            sys.exit("No hay GPU visible para PyTorch. Usa --device cpu o revisa el entorno.")
        agent = Agent(device=a.device, seed=a.seed, lr=a.lr, gamma=a.gamma, eps_steps=eps_steps, q_form=a.q_form,
                      hop_penalty=hop_agent, popart=a.popart, popart_beta=a.popart_beta, g_dim=dims[0], c_dim=dims[1])
        print("PyTorch %s, dispositivo %s; Q %s%s; castigo %g; lr %g; gamma %g; semilla %d" % (
            torch.__version__, a.device, a.q_form, " + PopArt (beta %g)" % a.popart_beta if a.popart else "", lam,
            a.lr, a.gamma, a.seed), flush=True)
    else:
        agent = GreedyStub(hop_agent, a.gamma, rows_sorted=a.topk is not None or a.obs_version == 2, dims=dims)
        print("agente de reemplazo: la regla base (sin PyTorch, no aprende)", flush=True)

    t0 = time.time()
    bg = a.background
    ref_g = eval_set(net, val, scales, policy_greedy_hop(lam), lam, background=bg)
    ref_s = eval_set(net, val, scales, policy_shortest, lam, oracle=True)   # ruta estática: todos por el más corto
    ref_o = eval_set(net, val, scales, policy_greedy_hop(lam), lam, oracle=True)
    print("referencias de validación en %.0f s" % (time.time() - t0), flush=True)
    elog = open(os.path.join(a.out, "eval_log.csv"), "w", newline="")
    ew = csv.writer(elog)
    ew.writerow(EVAL_COLS)
    for lab, res in (("shortest", ref_s), ("greedy_online", ref_g), ("greedy_oracle", ref_o)):
        write_rows(ew, 0, res, lab)
    elog.flush()
    tlog = open(os.path.join(a.out, "train_log.csv"), "w", newline="")
    tw = csv.writer(tlog)
    tw.writerow(["episode", "type", "matrix", "scale", "n_decisions", "return", "cost", "max_util", "eps", "loss_mean",
                 "seconds"])

    def sample_episode():
        """Un par de entrenamiento válido (con al menos una demanda medida). Reintenta si el par sale vacío."""
        while True:
            typ, name, sc, m, tr, hist = pairs.sample(rng)
            env = OnlineAssignEnv(net, scale=sc, hop_penalty=lam, seed=rng.randrange(1 << 30), **envkw)
            obs = env.reset_pair(m, tr, hist)
            if obs is not None:
                return typ, name, sc, env, obs

    pol_dqn = lambda o: agent.act(o, greedy=True)  # noqa: E731
    best_score, best_snap, best_ep, scores = math.inf, None, 0, {}
    t_start = time.time()
    for ep in range(1, a.episodes + 1):
        typ, name, sc, env, obs = sample_episode()
        ret, losses = 0.0, []
        while not env.done():
            act = agent.act(obs)
            nobs, r, done, _ = env.step(act)
            agent.remember(obs, act, r, nobs, done)
            lv = agent.learn()
            if lv is not None:
                losses.append(lv)
            ret += r
            obs = nobs
        s = env.summary()
        tw.writerow([ep, typ, name, round(sc, 3), s["n_controlled"], round(ret, 4), round(s["cost"], 4),
                     round(s["max_util"], 4), round(agent.eps(), 3), round(st.mean(losses), 6) if losses else "",
                     round(time.time() - t_start, 1)])
        tlog.flush()
        if ep % a.eval_every == 0 or ep == a.episodes:
            cur = eval_set(net, val, scales, pol_dqn, lam, **envkw)
            write_rows(ew, ep, cur, "dqn")
            elog.flush()
            agent.export_npz(os.path.join(a.out, "model_ep%d.npz" % ep))
            sc_val = score(cur, ref_g)
            scores[ep] = sc_val
            if sc_val < best_score:
                best_score, best_snap, best_ep = sc_val, agent.snapshot(), ep
            med = medians_by(cur, ref_g)
            print("episodio %d (%.0f s): validación ΣJ DQN/ΣJ base %.4f (mejor %.4f, ep. %d) | costo DQN/base "
                  "(mediana): %s" % (ep, time.time() - t_start, sc_val, best_score, best_ep,
                                     "; ".join("%s x%g %.3f" % (k[0], k[1], v) for k, v in med.items())), flush=True)
    tlog.close()

    # ---------------------------------------------------------------- cierre: mejor punto, .npz, paridad, compuerta
    npz = os.path.join(a.out, "model_best.npz")
    if a.agent == "dqn":
        agent.save(os.path.join(a.out, "model_final.pt"))
        agent.restore(best_snap)
        agent.save(os.path.join(a.out, "model_best.pt"))
    agent.export_npz(npz)
    parity_ok = True
    if a.agent == "dqn":
        parity_ok, txt = parity_check(agent, net, val, a.high, lam, npz, envkw)
        print("paridad PyTorch / NumPy (model_best.npz): %s -> %s" % (txt, "OK" if parity_ok else "DIFERENTE"), flush=True)
        if not parity_ok:
            print("ATENCIÓN: el evaluador en NumPy no reproduce la red; no uses este model_best.npz en el controlador",
                  flush=True)
    cur = eval_set(net, val, scales, pol_dqn, lam, **envkw)
    if abs(score(cur, ref_g) - best_score) > 1e-9:
        print("ATENCIÓN: el mejor punto restaurado da %.6f y no %.6f" % (score(cur, ref_g), best_score), flush=True)
    ok, _, lines = gate_c(cur, ref_g, ref_s, a.high)
    txt = ["Compuerta C (DD84), %s a %gx, mejor punto de esta semilla (episodio %d, puntaje %.4f): %s" % (
        a.val_day, a.high, best_ep, best_score, "PASA" if ok else "NO PASA"),
        "(informativa: la que cuenta es la de la configuración elegida, en compare_online.py)"] + lines
    open(os.path.join(a.out, "gate_C.txt"), "w").write("\n".join(txt) + "\n")
    print("\n".join(txt), flush=True)
    json.dump({"best_episode": best_ep, "best_score": best_score, "last_score": scores[a.episodes],
               "scores": {str(k): v for k, v in scores.items()}, "gate_C_seed": ok,
               "score_rule": "DD90: media por tipo y escala de suma de J / suma de J de la regla base",
               "seconds": round(time.time() - t_start, 1)}, open(os.path.join(a.out, "best.json"), "w"), indent=1)
    elog.close()
    print("listo: %s (mejor punto según la validación: episodio %d, puntaje %.4f; %.0f s)" % (
        a.out, best_ep, best_score, time.time() - t_start))
    if not parity_ok:
        sys.exit(2)   # el .npz no reproduce la red: que una cadena de comandos se detenga aquí


if __name__ == "__main__":
    main()
