"""Entrena el método (d) con los datos de gen_adv.py, elige δ con la validación (9 de enero) y deja una corrida que
compare_online.py compara con las de train_online.py (flowsim 0.7, DD93). Solo NumPy.

Uso (desde la carpeta de flowsim):
  python3 -I tools/train_adv.py --data <datos> [<datos> ...] --sdn <SDNapps_proac> --totem <carpeta TOTEM> --out <corrida> --seed 0

- Entrenamiento: la red de adv.py sobre los estados de todas las carpetas de datos (pérdida de validación con el
  10 % de los episodios, se queda con la mejor época).
- δ (DD93): la lista de --deltas, fijada antes de mirar, en fracciones de Z. Cada δ es un "punto" de la corrida
  (episodio 1, 2, ... en eval_log.csv y model_ep<N>.npz, el mismo modelo con su δ), y el mejor según el puntaje de
  validación (DD90) es model_best.npz. Las referencias (episodio 0) son las de train_online.py.
- La prueba no se calcula aquí (DD84).

Salidas: config.json, train_log.csv, eval_log.csv, best.json, gate_C.txt, model_ep<N>.npz y model_best.npz.
"""
import argparse
import csv
import glob
import json
import os
import shutil
import sys
import time

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from flowsim.adv import AdvScorer, load_shards, save_model, train  # noqa: E402
from flowsim.env import policy_shortest  # noqa: E402
from flowsim.net import Network  # noqa: E402
from flowsim.online import policy_greedy_hop, totem_times  # noqa: E402
from flowsim.online_eval import VAL_SEED, build_sets, eval_set, gate_c, medians_by, score  # noqa: E402
from flowsim.traffic import load_totem_xml  # noqa: E402

EVAL_COLS = ["episode", "type", "item", "scale", "policy", "cost", "cost_measured", "max_util", "links_over_1",
             "stretch_hops", "extra_hops", "J"]
DELTAS = "0,1e-5,3e-5,1e-4,3e-4,1e-3"


def write_rows(w, ep, res, lab):
    for (typ, iid, sc), r in sorted(res.items()):
        w.writerow([ep, typ, iid, sc, lab, round(r["cost"], 6), round(r["cost_measured"], 6), round(r["max_util"], 5),
                    r["links_over_1"], round(r["stretch_hops"], 5), r["extra_hops"], round(r["J"], 6)])


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--data", nargs="+", required=True)
    ap.add_argument("--sdn", required=True)
    ap.add_argument("--totem", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--hidden", type=int, default=64)
    ap.add_argument("--epochs", type=int, default=150)
    ap.add_argument("--lr", type=float, default=1e-3)
    ap.add_argument("--batch", type=int, default=256)
    ap.add_argument("--deltas", default=DELTAS)
    ap.add_argument("--val-day", default="2005-01-09")
    ap.add_argument("--test-day", default="2005-01-02")
    ap.add_argument("--a-per-matrix", type=int, default=2)
    ap.add_argument("--eval-scales", default="1,2,2.5,3")
    ap.add_argument("--high", type=float, default=2.0)
    ap.add_argument("--smoke", action="store_true", help="validación con dos horas")
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    if os.path.exists(os.path.join(a.out, "best.json")):
        sys.exit("%s ya tiene una corrida terminada (best.json); usa otra carpeta" % a.out)
    dcfg = [json.load(open(os.path.join(d, "config.json"))) for d in a.data]
    for k in ("topk", "control_frac", "a_delay", "hop_penalty", "background"):
        if len({json.dumps(c[k]) for c in dcfg}) > 1:
            sys.exit("los datos no son compatibles: %s distinto" % k)
    d0 = dcfg[0]
    deltas = [float(x) for x in a.deltas.split(",")]
    scales = [float(x) for x in a.eval_scales.split(",")]
    lam = d0["hop_penalty"]
    rounds = sorted({1 if c["policy"] == "base" else 2 for c in dcfg})
    t0 = time.time()

    G, Cc, R, A, M, grp = load_shards(a.data)
    print("datos: %d estados de %d episodios (%s); política de completar: %s" % (
        len(G), len(set(grp.tolist())), ", ".join(a.data), "; ".join(c["policy"] for c in dcfg)), flush=True)
    tlog = open(os.path.join(a.out, "train_log.csv"), "w", newline="")
    tw = csv.writer(tlog)
    tw.writerow(["epoch", "train_loss", "val_loss"])
    mlp, hist, best_epoch = train(G, Cc, R, grp, hidden=a.hidden, epochs=a.epochs, lr=a.lr, batch=a.batch, seed=a.seed,
                                  log=lambda s: print("  " + s, flush=True))
    for row in hist:
        tw.writerow(row)
    tlog.close()
    print("entrenamiento: mejor época %d de %d (%.0f s)" % (best_epoch, hist[-1][0], time.time() - t0), flush=True)

    cfg = {"agent": "adv", "q_form": "ventaja (d)", "method_round": max(rounds), "data": a.data, "seed": a.seed,
           "hidden": a.hidden, "epochs": a.epochs, "best_epoch": best_epoch, "lr": a.lr, "batch": a.batch,
           "deltas": deltas, "gamma": 1.0, "hop_penalty": lam, "popart": False, "episodes": int(len(set(grp.tolist()))),
           "n_states": int(len(G)), "pair_mix": d0["pair_mix"], "noise": d0["noise"],
           "scale_range": ",".join(str(x) for x in d0["scale_range"]), "eps_frac": d0["eps"],
           "control_frac": d0["control_frac"], "reward_norm": True, "obs_version": 2, "topk": d0["topk"],
           "background": d0["background"], "a_delay": d0["a_delay"], "val_day": a.val_day, "test_day": a.test_day,
           "a_per_matrix": a.a_per_matrix, "eval_scales": a.eval_scales, "high": a.high, "smoke": a.smoke,
           "flowsim": "0.7"}
    json.dump(cfg, open(os.path.join(a.out, "config.json"), "w"), indent=1)

    net = Network(a.sdn)
    times = totem_times(sorted(glob.glob(os.path.join(a.totem, "**", "IntraTM-*.xml"), recursive=True)))
    cache = {}

    def load(t):
        if t not in cache:
            cache[t] = load_totem_xml(times[t])
        return cache[t]

    val = build_sets(times, load, a.val_day, VAL_SEED, a.a_per_matrix, smoke=a.smoke, a_delay=d0["a_delay"],
                     with_hist=True)
    bg = d0["background"]
    envkw = dict(background=bg, control_frac=d0["control_frac"], reward_norm=True, obs_version=2, topk=d0["topk"])
    ref_g = eval_set(net, val, scales, policy_greedy_hop(lam), lam, background=bg)
    ref_s = eval_set(net, val, scales, policy_shortest, lam, oracle=True)
    ref_o = eval_set(net, val, scales, policy_greedy_hop(lam), lam, oracle=True)
    elog = open(os.path.join(a.out, "eval_log.csv"), "w", newline="")
    ew = csv.writer(elog)
    ew.writerow(EVAL_COLS)
    for lab, res in (("shortest", ref_s), ("greedy_online", ref_g), ("greedy_oracle", ref_o)):
        write_rows(ew, 0, res, lab)
    meta = {"topk": d0["topk"], "obs_version": 2, "hop_penalty": lam, "control_frac": d0["control_frac"],
            "a_delay": d0["a_delay"], "method_round": max(rounds), "seed": a.seed}
    scores, results = {}, {}
    for j, dl in enumerate(deltas, start=1):
        path = os.path.join(a.out, "model_ep%d.npz" % j)
        save_model(path, mlp, dl, meta)
        cur = eval_set(net, val, scales, AdvScorer(path).act, lam, **envkw)
        write_rows(ew, j, cur, "dqn")
        elog.flush()
        scores[j], results[j] = score(cur, ref_g), cur
        med = medians_by(cur, ref_g)
        print("δ = %g (punto %d): validación ΣJ/ΣJ base %.4f | costo/base (mediana): %s (%.0f s)" % (
            dl, j, scores[j], "; ".join("%s x%g %.4f" % (k[0], k[1], v) for k, v in med.items()), time.time() - t0),
            flush=True)
    elog.close()
    best = min(scores, key=lambda j: (scores[j], j))
    shutil.copyfile(os.path.join(a.out, "model_ep%d.npz" % best), os.path.join(a.out, "model_best.npz"))
    ok, _, lines = gate_c(results[best], ref_g, ref_s, a.high)
    txt = ["Compuerta C (DD84), %s a %gx, mejor δ de esta semilla (%g, punto %d, puntaje %.4f): %s" % (
        a.val_day, a.high, deltas[best - 1], best, scores[best], "PASA" if ok else "NO PASA"),
        "(informativa: la que cuenta es la de la configuración elegida, en compare_online.py)"] + lines
    open(os.path.join(a.out, "gate_C.txt"), "w").write("\n".join(txt) + "\n")
    print("\n".join(txt), flush=True)
    json.dump({"best_episode": best, "best_score": scores[best], "last_score": scores[len(deltas)],
               "scores": {str(k): v for k, v in scores.items()}, "gate_C_seed": ok, "best_delta": deltas[best - 1],
               "score_rule": "DD90: media por tipo y escala de suma de J / suma de J de la regla base",
               "seconds": round(time.time() - t0, 1)}, open(os.path.join(a.out, "best.json"), "w"), indent=1)
    print("listo: %s (mejor δ %g, puntaje %.4f; %.0f s)" % (a.out, deltas[best - 1], scores[best], time.time() - t0))


if __name__ == "__main__":
    main()
