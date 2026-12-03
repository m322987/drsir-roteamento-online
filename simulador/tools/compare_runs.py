"""Compara corridas de train_dqn.py (flowsim 0.5): por corrida y por configuración (forma de Q, castigo, episodios).

Uso: python3 -I compare_runs.py <carpeta de corrida> [<carpeta> ...]
Para cada corrida elige el mejor punto con la VALIDACIÓN (media de J DQN / J voraz con castigo) y muestra, en ese
punto, la prueba (las 16 matrices del 2 de enero): costo y stretch de la DQN contra la voraz. Al final agrupa por
configuración (todas las semillas): media y rango. Solo biblioteca estándar.
"""
import csv
import json
import os
import statistics as st
import sys
from collections import defaultdict


def load(run):
    cfg = json.load(open(os.path.join(run, "config.json")))
    rows = list(csv.DictReader(open(os.path.join(run, "eval_log.csv"))))
    return cfg, rows


def summarize(run):
    cfg, rows = load(run)
    ref = {(r["split"], r["scale"], r["hour"], r["policy"]): r for r in rows if r["episode"] == "0"}
    eps = sorted({int(r["episode"]) for r in rows if r["policy"] == "dqn"})
    sel = "val" if any(r["split"] == "val" for r in rows) else "test"

    def score(ep):
        d = [r for r in rows if r["policy"] == "dqn" and r["episode"] == str(ep) and r["split"] == sel]
        return st.mean(float(r["J"]) / float(ref[(sel, r["scale"], r["hour"], "greedy_hop")]["J"]) for r in d)
    sc = {ep: score(ep) for ep in eps}
    best = min(sc, key=sc.get)
    out = {"cfg": cfg, "best_ep": best, "best_score": sc[best], "last_score": sc[eps[-1]], "scales": {}}
    for scale in sorted({r["scale"] for r in rows}, key=float):
        d = [r for r in rows if r["policy"] == "dqn" and r["episode"] == str(best) and r["split"] == "test" and r["scale"] == scale]
        g = [ref[("test", scale, r["hour"], "greedy")] for r in d]
        out["scales"][scale] = {
            "cost_ratio": st.mean(float(r["cost"]) / float(x["cost"]) for r, x in zip(d, g)),
            "stretch": st.mean(float(r["stretch_hops"]) for r in d),
            "stretch_greedy": st.mean(float(x["stretch_hops"]) for x in g),
            "over1": st.mean(float(r["links_over_1"]) for r in d)}
    return out


def label(cfg):
    return "Q %s | castigo %g | %d episodios" % (cfg.get("q_form", "direct"), cfg.get("hop_penalty", 0.0), cfg["episodes"])


def main():
    groups = defaultdict(list)
    print("corrida                         semilla  mejor ep.  val J/voraz (mejor; último)  prueba en el mejor punto: costo DQN/voraz y stretch DQN (voraz)")
    for run in sys.argv[1:]:
        s = summarize(run.rstrip("/"))
        groups[label(s["cfg"])].append(s)
        parts = ["x%s %.3f %.2f (%.2f)" % (k, v["cost_ratio"], v["stretch"], v["stretch_greedy"]) for k, v in s["scales"].items()]
        print("%-31s %7d  %9d  %.4f; %.4f              %s" % (os.path.basename(run.rstrip("/"))[:31], s["cfg"]["seed"],
                                                           s["best_ep"], s["best_score"], s["last_score"], "  ".join(parts)))
    print("\nPor configuración (media [mín, máx] sobre las semillas):")
    for lab, ss in groups.items():
        line = ["val J %.4f [%.4f, %.4f]" % (st.mean(x["best_score"] for x in ss), min(x["best_score"] for x in ss),
                                             max(x["best_score"] for x in ss))]
        for k in ss[0]["scales"]:
            cr = [x["scales"][k]["cost_ratio"] for x in ss]
            sr = [x["scales"][k]["stretch"] for x in ss]
            line.append("x%s costo %.3f [%.3f, %.3f] stretch %.2f [%.2f, %.2f]" % (k, st.mean(cr), min(cr), max(cr),
                                                                               st.mean(sr), min(sr), max(sr)))
        print("  %s (%d semillas): %s" % (lab, len(ss), "; ".join(line)))


if __name__ == "__main__":
    main()
