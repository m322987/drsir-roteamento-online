"""Genera los datos del método (d) (flowsim 0.7, DD93): estados del agente con la ventaja exacta de cada uno de los K
mejores candidatos sobre la política de completar, por rollouts en el simulador, en varios procesos.

Uso (desde la carpeta de flowsim; solo NumPy):
  python3 -I tools/gen_adv.py --sdn <SDNapps_proac> --totem <carpeta TOTEM> --out <carpeta> [opciones]
  ... --policy base                 ronda 1: completar con la regla base (lo predeterminado)
  ... --policy <run>/model_best.npz ronda 2: completar con la política de la ronda 1 (con su δ)
  ... --smoke                       prueba mínima: 2 procesos, 2 episodios cada uno

Los pares, cargas y ruido son los de train_online.py (TrainPairs, T53: sin el día de prueba ni el de validación).
Escribe <carpeta>/shard_NN.npz (uno por proceso), config.json y resumen.txt (estadísticas de las etiquetas).
"""
import argparse
import json
import multiprocessing as mp
import os
import sys
import time

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from flowsim.adv import generate_shard, load_shards  # noqa: E402
from flowsim.online import A_DELAY_OURS, PAIR_TYPES  # noqa: E402


def summary_lines(A, meta):
    """Estadísticas de las etiquetas: por tipo, estados, fracción con algún candidato mejor que la fila 0 (por más de
    1e-6 de Z) y la mayor ventaja (mediana y percentil 99) en fracciones de Z."""
    out = ["tipo   estados  con mejora  ventaja máx. (mediana, p99)  ventaja media de las filas 1..K"]
    best = A[:, 1:].max(axis=1)
    for j, typ in enumerate(PAIR_TYPES):
        ii = meta[:, 1] == j
        if not ii.any():
            continue
        b = best[ii]
        out.append("%-6s %7d  %9.1f %%  %.2e, %.2e                  %.2e" % (
            typ, ii.sum(), 100.0 * (b > 1e-6).mean(), np.median(b), np.percentile(b, 99), A[ii, 1:].mean()))
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--sdn", required=True)
    ap.add_argument("--totem", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--policy", default="base")
    ap.add_argument("--episodes", type=int, default=40000)
    ap.add_argument("--workers", type=int, default=max(1, (os.cpu_count() or 2) - 2))
    ap.add_argument("--states-per-episode", type=int, default=8)
    ap.add_argument("--eps", type=float, default=0.1, help="probabilidad de una fila al azar al recorrer el episodio")
    ap.add_argument("--topk", type=int, default=5)
    ap.add_argument("--control-frac", type=float, default=0.9)
    ap.add_argument("--scale-range", default="0.8,3.0")
    ap.add_argument("--noise", type=float, default=0.3)
    ap.add_argument("--pair-mix", default="1,1,1,1", help="pesos de %s" % ",".join(PAIR_TYPES))
    ap.add_argument("--a-delay", type=float, default=A_DELAY_OURS)
    ap.add_argument("--hop-penalty", type=float, default=0.01)
    ap.add_argument("--background", default="capacity", choices=["capacity", "shortest"])
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--smoke", action="store_true")
    a = ap.parse_args()
    if a.smoke:
        a.episodes, a.workers = 4, 2
    if a.policy != "base" and not os.path.exists(a.policy):
        sys.exit("no existe la política %s" % a.policy)
    os.makedirs(a.out, exist_ok=True)
    if any(f.startswith("shard_") for f in os.listdir(a.out)):
        sys.exit("%s ya tiene datos; usa otra carpeta" % a.out)
    mix = [float(x) for x in a.pair_mix.split(",")]
    cfg = {"sdn": a.sdn, "totem": a.totem, "policy": a.policy, "mix": mix,
           "scale_range": [float(x) for x in a.scale_range.split(",")], "noise": a.noise, "a_delay": a.a_delay,
           "hop_penalty": a.hop_penalty, "background": a.background, "control_frac": a.control_frac,
           "topk": a.topk, "states_per_episode": a.states_per_episode, "eps": a.eps}
    json.dump(dict(cfg, episodes=a.episodes, workers=a.workers, seed=a.seed, pair_mix=a.pair_mix, flowsim="0.7"),
              open(os.path.join(a.out, "config.json"), "w"), indent=1)
    per = [a.episodes // a.workers + (1 if w < a.episodes % a.workers else 0) for w in range(a.workers)]
    jobs = [(w, cfg, per[w], a.seed * 1000 + w, os.path.join(a.out, "shard_%02d.npz" % w)) for w in range(a.workers)
            if per[w] > 0]
    print("generando: %d episodios en %d procesos; política de completar: %s; los %d mejores candidatos; %d estados por "
          "episodio; demora de A %g s" % (a.episodes, len(jobs), a.policy, a.topk, a.states_per_episode, a.a_delay),
          flush=True)
    t0 = time.time()
    with mp.get_context("fork").Pool(len(jobs)) as pool:
        for r in pool.imap_unordered(generate_shard, jobs):
            print("  proceso %d: %d episodios, %d estados (%.0f s)" % (r["worker"], r["episodes"], r["states"],
                                                                       time.time() - t0), flush=True)
    G, Cc, R, A, M, grp = load_shards([a.out])
    lines = ["%d estados etiquetados de %d episodios en %.0f s (%d candidatos cada uno)" % (
        len(G), len(np.unique(grp)), time.time() - t0, Cc.shape[1])] + summary_lines(A, M)
    open(os.path.join(a.out, "resumen.txt"), "w").write("\n".join(lines) + "\n")
    print("\n".join(lines))


if __name__ == "__main__":
    main()
