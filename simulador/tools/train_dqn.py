"""Entrena la DQN del sistema propio en el simulador y la compara con las referencias.

Uso (entorno con PyTorch; ver README, secciones "Primer entrenamiento" y "Plan de pruebas"):
  python train_dqn.py --sdn <SDNapps_proac> --tm <geant23_tm_from_iperf3.csv> --out <carpeta> [opciones]
  python train_dqn.py ... --smoke          prueba mínima: 3 episodios, CPU, unos segundos

Datos (P4a):
  --totem <carpeta con IntraTM-*.xml>   entrenar con el conjunto público de GÉANT (otros días)
  sin --totem                          entrenar con las 20 matrices de la tabla, con variaciones (solo pruebas)
Prueba: siempre las 16 matrices del 2 de enero de 2005 (las de la Fig. 4), a 1x, 1,7x y 2,5x.
Validación (flowsim 0.5): con --totem, las matrices de --val-day a la hora en punto. Ese día no se usa para
entrenar, y el mejor punto del entrenamiento se elige con la validación, nunca con la prueba.

flowsim 0.5:
  --q-form afterstate     Q(s, a) = r(s, a) + gamma * g(s, a) (ver dqn.py); direct es la red de la 0.4
  --hop-penalty L         la recompensa resta L por cada salto de más respecto del camino 0 (objetivo declarado:
                          costo de la red + L * saltos de más)
  Puntaje de validación: media de (costo + L * saltos de más) de la DQN dividido por lo mismo de la voraz con el
  castigo (la que elige el menor cambio de costo + L * saltos de más). Menor es mejor; 1,000 = igual a esa voraz.
  Las referencias se calculan una sola vez al empezar.

Salidas en --out: config.json, train_log.csv, eval_log.csv (columna split: test o val), model_best.pt,
model_final.pt y, por hora y escala de prueba, routing_<hora>_x<escala>.json del mejor punto según la validación
(formato de drl_paths.json, para evaluar en emulación).
"""
import argparse
import csv
import glob
import json
import math
import os
import random
import statistics as st
import sys
import time

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from flowsim.env import AssignEnv, policy_greedy, policy_shortest, run_episode  # noqa: E402
from flowsim.net import Network  # noqa: E402
from flowsim.traffic import load_demands, load_totem_xml  # noqa: E402

HOURS16 = ["00", "01", "03", "05", "07", "08", "09", "10", "11", "12", "13", "15", "17", "19", "21", "23"]


def matrices_from_csv(tm):
    names = sorted({r["matrix"] for r in csv.DictReader(open(tm))})
    return {n: load_demands(tm, n) for n in names}


def augment(dem, rng, noise):
    if noise <= 0:
        return dict(dem)
    return {sd: v * math.exp(rng.gauss(-noise * noise / 2, noise)) for sd, v in dem.items()}


def policy_greedy_hop(lam):
    """La voraz del objetivo con castigo: menor cambio de costo + lam * saltos de más (empates: menor índice)."""
    def pol(obs):
        c = obs["cand"]
        return int(np.argmin(c[:, 5] + lam * (c[:, 0] - c[0, 0]) * 10.0))
    return pol


def extra_hops(net, routing):
    return sum(len(p) - len(net.kpaths[sd][0]) for sd, p in routing.items())


def run_set(net, mats, scales, pol, lam):
    """{(escala, nombre): (métricas, routing, J)} con J = costo + lam * saltos de más."""
    out = {}
    for sc in scales:
        env = AssignEnv(net, mats, scale=sc)
        for name in sorted(mats):
            r = run_episode(env, pol, name)
            out[(sc, name)] = (r, dict(env.routing), r["cost"] + lam * extra_hops(net, env.routing))
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--sdn", required=True)
    ap.add_argument("--tm", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--totem", default=None)
    ap.add_argument("--val-day", default="2005-01-09")
    ap.add_argument("--episodes", type=int, default=3000)
    ap.add_argument("--scale-range", default="0.8,2.5")
    ap.add_argument("--noise", type=float, default=0.3)
    ap.add_argument("--eval-scales", default="1,1.7,2.5")
    ap.add_argument("--eval-every", type=int, default=250)
    ap.add_argument("--device", default="cuda")
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--q-form", default="direct", choices=["direct", "afterstate"])
    ap.add_argument("--hop-penalty", type=float, default=0.0,
                    help="castigo por salto de más respecto del camino más corto (0 = como 0.3)")
    ap.add_argument("--smoke", action="store_true")
    a = ap.parse_args()
    if a.smoke:
        a.episodes, a.eval_every, a.device = 3, 3, "cpu"
    import torch
    from flowsim.dqn import Agent
    if a.device == "cuda" and not torch.cuda.is_available():
        sys.exit("No hay GPU visible para PyTorch (torch.cuda.is_available() es False). Usa --device cpu o revisa el entorno.")
    os.makedirs(a.out, exist_ok=True)
    json.dump(vars(a), open(os.path.join(a.out, "config.json"), "w"), indent=1)
    rng = random.Random(a.seed)
    net = Network(a.sdn)
    lam = a.hop_penalty
    testm = {h: load_demands(a.tm, "IntraTM-2005-01-02-%s-00" % h) for h in (HOURS16[:2] if a.smoke else HOURS16)}
    valm = {}
    if a.totem:
        files = sorted(glob.glob(os.path.join(a.totem, "**", "IntraTM-*.xml"), recursive=True))
        val_files = [f for f in files if os.path.basename(f).startswith("IntraTM-%s-" % a.val_day)
                     and os.path.basename(f).endswith("-00.xml")]
        if a.smoke:
            val_files = val_files[:2]
        valm = {os.path.basename(f)[8:-4]: load_totem_xml(f) for f in val_files}
        files = [f for f in files if "2005-01-02" not in os.path.basename(f)
                 and ("IntraTM-%s-" % a.val_day) not in os.path.basename(f)]  # sin prueba ni validación
        trainm = {os.path.basename(f): f for f in files}
        print("entrenamiento: %d matrices del conjunto público (sin el 2 de enero ni el %s); validación: %d" % (
            len(trainm), a.val_day, len(valm)))
    else:
        trainm = matrices_from_csv(a.tm)
        print("entrenamiento: %d matrices de la tabla, con variaciones (solo pruebas; sin validación)" % len(trainm))
    lo, hi = (float(x) for x in a.scale_range.split(","))
    scales = [float(x) for x in a.eval_scales.split(",")]
    agent = Agent(device=a.device, seed=a.seed, eps_steps=max(1000, int(0.4 * a.episodes * 500)),
                  q_form=a.q_form, hop_penalty=lam)
    print("PyTorch %s, dispositivo %s, torch.cuda.is_available()=%s; forma de Q %s; castigo por salto %g; semilla %d" % (
        torch.__version__, a.device, torch.cuda.is_available(), a.q_form, lam, a.seed), flush=True)
    t_ref = time.time()
    ref = {}
    for split, mats in (("test", testm), ("val", valm)):
        if mats:
            ref[split] = {lab: run_set(net, mats, scales, pol, lam) for lab, pol in
                          (("shortest", policy_shortest), ("greedy", policy_greedy), ("greedy_hop", policy_greedy_hop(lam)))}
    print("referencias calculadas en %.0f s" % (time.time() - t_ref), flush=True)
    tlog = open(os.path.join(a.out, "train_log.csv"), "w", newline="")
    tw = csv.writer(tlog)
    tw.writerow(["episode", "matrix", "scale", "return", "cost", "max_util", "eps", "loss_mean", "seconds"])
    elog = open(os.path.join(a.out, "eval_log.csv"), "w", newline="")
    ew = csv.writer(elog)
    ew.writerow(["episode", "scale", "hour", "policy", "cost", "max_util", "links_over_1", "loss_fluid_pct",
                 "stretch_hops", "split", "J"])
    for split, R in ref.items():
        for lab, res in R.items():
            for (sc, name), (r, _, J) in res.items():
                ew.writerow([0, sc, name, lab, round(r["cost"], 3), round(r["max_util"], 4), r["links_over_1"],
                             round(r["loss_fluid_pct"], 4), round(r["stretch_hops"], 4), split, round(J, 3)])
    greedy_pol = lambda o: agent.act(o, greedy=True)
    best = (math.inf, None, 0)
    t_start = time.time()
    for ep in range(1, a.episodes + 1):
        name = rng.choice(sorted(trainm))
        base = load_totem_xml(trainm[name]) if a.totem else trainm[name]
        sc = rng.uniform(lo, hi)
        env = AssignEnv(net, {"m": augment(base, rng, a.noise)}, scale=sc, seed=rng.randrange(1 << 30),
                        hop_penalty=lam)
        obs = env.reset("m")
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
        tw.writerow([ep, name, round(sc, 3), round(ret, 3), round(s["cost"], 3), round(s["max_util"], 4),
                     round(agent.eps(), 3), round(st.mean(losses), 5) if losses else "", round(time.time() - t_start, 1)])
        tlog.flush()
        if ep % a.eval_every == 0 or ep == a.episodes:
            cur = {split: run_set(net, mats, scales, greedy_pol, lam) for split, mats in (("test", testm), ("val", valm)) if mats}
            for split, res in cur.items():
                for (sc_e, name_e), (r, _, J) in res.items():
                    ew.writerow([ep, sc_e, name_e, "dqn", round(r["cost"], 3), round(r["max_util"], 4), r["links_over_1"],
                                 round(r["loss_fluid_pct"], 4), round(r["stretch_hops"], 4), split, round(J, 3)])
            elog.flush()
            sel = "val" if "val" in cur else "test"
            score = st.mean(cur[sel][k][2] / ref[sel]["greedy_hop"][k][2] for k in cur[sel])
            if score < best[0]:
                best = (score, agent.snapshot(), ep)
            parts = []
            for sc_e in scales:
                ks = [k for k in cur["test"] if k[0] == sc_e]
                parts.append("x%g costo DQN/corto/voraz %.1f/%.1f/%.1f stretch DQN/voraz %.2f/%.2f" % (
                    sc_e, st.mean(cur["test"][k][0]["cost"] for k in ks),
                    st.mean(ref["test"]["shortest"][k][0]["cost"] for k in ks),
                    st.mean(ref["test"]["greedy"][k][0]["cost"] for k in ks),
                    st.mean(cur["test"][k][0]["stretch_hops"] for k in ks),
                    st.mean(ref["test"]["greedy"][k][0]["stretch_hops"] for k in ks)))
            print("episodio %d (%.0f s): %s %.4f (mejor %.4f, ep. %d) | prueba: %s" % (
                ep, time.time() - t_start, "validación J DQN/voraz+castigo" if sel == "val" else "prueba J (sin validación)",
                score, best[0], best[2], "; ".join(parts)), flush=True)
    agent.save(os.path.join(a.out, "model_final.pt"))
    if best[1] is not None:
        agent.restore(best[1])
    agent.save(os.path.join(a.out, "model_best.pt"))
    fin = run_set(net, testm, scales, greedy_pol, lam)
    for (sc_e, h), (r, routing, _) in fin.items():
        drl = {}
        for (s, d), p in routing.items():
            drl.setdefault(str(s), {})[str(d)] = [p]
        for (s, d) in net.pairs:  # pares sin demanda: camino 0
            drl.setdefault(str(s), {}).setdefault(str(d), [net.kpaths[(s, d)][0]])
        json.dump(drl, open(os.path.join(a.out, "routing_%s_x%g.json" % (h, sc_e)), "w"))
    print("listo: %s (caminos del mejor punto según la %s: episodio %d, puntaje %.4f)" % (
        a.out, "validación" if valm else "prueba", best[2], best[0]))


if __name__ == "__main__":
    main()
