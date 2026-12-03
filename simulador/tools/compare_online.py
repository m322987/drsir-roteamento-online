"""Elige la configuración de la DQN en línea con la validación (DD70), recalcula la compuerta C con el evaluador en
NumPy y, solo si se pide, calcula la prueba UNA vez para la configuración elegida (DD84). flowsim 0.7.

Uso (desde la carpeta de flowsim; solo NumPy):
  python3 -I tools/compare_online.py --sdn <SDNapps_proac> --totem <carpeta TOTEM> --out <carpeta> <corrida> [<corrida> ...]
  ... --test --tm <geant23_tm_from_iperf3.csv>      además, la prueba (las 16 horas del 2 de enero), una sola vez

Reglas (fijadas antes de mirar la prueba):
1. Por corrida (una semilla): el mejor punto de validación (lo guarda train_online.py; aquí se recalcula desde
   eval_log.csv y se comprueba).
2. Entre configuraciones: la menor media, entre semillas, del puntaje del mejor punto (DD70). Empate exacto: la
   primera en orden alfabético de la etiqueta, y se avisa.
3. El modelo que va al controlador: la semilla con mejor puntaje de validación dentro de la configuración elegida
   (como en DD58). Empate: la semilla menor.
4. La selección se escribe en seleccion.txt antes de calcular nada de la prueba. La compuerta C (DD84) se calcula
   con model_best.npz y NumpyScorer, con el 9 de enero a la escala de carga alta; cuenta la del modelo elegido y las
   demás semillas se muestran como información. Además se comprueba que NumpyScorer reproduce los costos que
   train_online.py registró con PyTorch en ese punto.
5. La prueba (--test) es solo para la configuración elegida: sus semillas, la voraz en línea, la voraz-oráculo, el
   camino más corto y el camino más corto por capacidad (estos dos, como rutas estáticas para todos los pares que
   llegan). Se reporta y no decide nada. Si ya existe test_summary.txt en --out, no se vuelve a calcular.
"""
import argparse
import csv
import glob
import json
import os
import statistics as st
import sys
from collections import defaultdict

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from flowsim.env import policy_shortest  # noqa: E402
from flowsim.net import Network  # noqa: E402
from flowsim.adv import load_scorer  # noqa: E402
from flowsim.online import INSTALL_DELAY, policy_capacity, policy_greedy_hop, totem_times  # noqa: E402
from flowsim.online_eval import (TEST_SEED, VAL_SEED, build_sets, eval_set, gate_c, medians_by, score,  # noqa: E402
                                 score_from_J)
from flowsim.traffic import load_totem_xml  # noqa: E402

SHARED = ("val_day", "test_day", "a_per_matrix", "eval_scales", "high", "hop_penalty", "smoke", "background", "a_delay")


def label(cfg):
    if cfg.get("agent") == "adv":   # método (d), flowsim 0.7
        return " | ".join(["ventaja (d), ronda %d" % cfg["method_round"], "los %d mejores" % cfg["topk"],
                           "decide el %.0f %% del volumen" % (100 * cfg["control_frac"]),
                           "%d estados de %d episodios" % (cfg["n_states"], cfg["episodes"]),
                           "red %d" % cfg["hidden"], "lr %g" % cfg["lr"], "mezcla %s" % cfg["pair_mix"],
                           "ruido %g" % cfg["noise"], "escalas %s" % cfg["scale_range"]])
    parts = ["Q %s%s" % (cfg["q_form"], " + PopArt" if cfg.get("popart") else ""), "castigo %g" % cfg["hop_penalty"],
             "lr %g" % cfg["lr"], "gamma %g" % cfg["gamma"], "%d ep." % cfg["episodes"], "mezcla %s" % cfg["pair_mix"],
             "ruido %g" % cfg["noise"], "escalas %s" % cfg["scale_range"], "eps %g" % cfg["eps_frac"]]
    if cfg.get("popart"):
        parts.insert(1, "beta %g" % cfg["popart_beta"])
    if cfg.get("control_frac", 1.0) < 1.0:
        parts.insert(1, "decide el %.0f %% del volumen" % (100 * cfg["control_frac"]))
    if cfg.get("reward_norm"):
        parts.insert(1, "recompensa normalizada")
    if cfg.get("obs_version", 1) == 2 or cfg.get("topk"):
        parts.insert(1, "observación %d%s" % (cfg.get("obs_version", 1),
                                              ", los %d mejores" % cfg["topk"] if cfg.get("topk") else ""))
    if cfg.get("agent", "dqn") != "dqn":
        parts.insert(0, "[agente %s]" % cfg["agent"])
    return " | ".join(parts)


def envkw(cfg):
    """Las opciones del entorno con que se entrenó (y se evalúa) la DQN de una corrida."""
    return dict(background=cfg.get("background", "shortest"), control_frac=cfg.get("control_frac", 1.0),
                reward_norm=cfg.get("reward_norm", False), obs_version=cfg.get("obs_version", 1), topk=cfg.get("topk"))


def model_path(r):
    """El modelo del mejor punto: model_ep<N>.npz (0.6.1) o, si no está, model_best.npz (0.6)."""
    p = os.path.join(r["run"], "model_ep%d.npz" % r["best_ep"])
    return p if os.path.exists(p) else os.path.join(r["run"], "model_best.npz")


def load_run(run):
    cfg = json.load(open(os.path.join(run, "config.json")))
    best = json.load(open(os.path.join(run, "best.json")))
    rows = list(csv.DictReader(open(os.path.join(run, "eval_log.csv"))))
    key = lambda r: (r["type"], r["item"], float(r["scale"]))  # noqa: E731
    ref = {key(r): float(r["J"]) for r in rows if r["episode"] == "0" and r["policy"] == "greedy_online"}
    by_ep = defaultdict(dict)
    for r in rows:
        if r["policy"] == "dqn":
            by_ep[int(r["episode"])][key(r)] = r
    sc = {}
    for ep, d in by_ep.items():
        if set(d) != set(ref):
            raise ValueError("%s: el episodio %d no tiene los mismos intervalos que la referencia" % (run, ep))
        sc[ep] = score_from_J({k: float(r["J"]) for k, r in d.items()}, ref)
    bep = best["best_episode"]   # el de train_online.py (con J sin redondear); aquí se comprueba con el CSV
    if bep not in sc or abs(sc[bep] - best["best_score"]) > 1e-4 or sc[bep] - min(sc.values()) > 1e-4:
        raise ValueError("%s: best.json (episodio %d, %.5f) no coincide con eval_log.csv (mínimo %.5f en el %d)" % (
            run, bep, best["best_score"], min(sc.values()), min(sc, key=sc.get)))
    return {"run": run, "cfg": cfg, "best_ep": bep, "best_score": sc[bep], "last_score": sc[max(sc)],
            "rows_best": by_ep[bep]}


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--sdn", required=True)
    ap.add_argument("--totem", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--test", action="store_true", help="calcular la prueba (una sola vez, después de la selección)")
    ap.add_argument("--tm", help="tabla de Daniela (necesaria con --test)")
    ap.add_argument("runs", nargs="+")
    a = ap.parse_args()
    if a.test and not a.tm:
        sys.exit("--test necesita --tm (la tabla de Daniela)")
    os.makedirs(a.out, exist_ok=True)
    test_done = os.path.join(a.out, "test_summary.txt")
    if a.test and os.path.exists(test_done):
        sys.exit("La prueba ya se calculó (%s). No se vuelve a calcular (DD84)." % test_done)

    runs = [load_run(r.rstrip("/")) for r in a.runs]
    for k in SHARED:
        vals = {json.dumps(r["cfg"].get(k)) for r in runs}
        if len(vals) > 1:
            sys.exit("Las corridas no son comparables: %s distinto (%s)" % (k, ", ".join(sorted(vals))))
    c0 = runs[0]["cfg"]
    groups = defaultdict(list)
    for r in runs:
        groups[label(r["cfg"])].append(r)
    for lab, rs in groups.items():
        seeds = [r["cfg"]["seed"] for r in rs]
        if len(set(seeds)) != len(seeds):
            sys.exit("Configuración con semillas repetidas: %s %s" % (lab, seeds))

    # ------------------------------------------------------------ 1-3: selección
    out = ["Selección de la DQN en línea (DD70), flowsim %s. Validación: %s, escalas %s." % (
        c0.get("flowsim", "0.6"), c0["val_day"], c0["eval_scales"]),
           "Puntaje (DD90): media por tipo y escala de ΣJ(DQN)/ΣJ(regla base); 1,0000 = la regla base; menor es mejor.", "",
           "Por corrida: semilla, mejor episodio, puntaje en el mejor punto (en el último)"]
    for lab in sorted(groups):
        out.append("  " + lab)
        for r in sorted(groups[lab], key=lambda x: x["cfg"]["seed"]):
            out.append("    semilla %-3d ep. %-5d %.4f (%.4f)  %s" % (r["cfg"]["seed"], r["best_ep"], r["best_score"],
                                                                     r["last_score"], r["run"]))
    out += ["", "Por configuración: media [mín, máx] de los mejores puntos"]
    means = {}
    for lab in sorted(groups):
        v = [r["best_score"] for r in groups[lab]]
        means[lab] = st.mean(v)
        out.append("  %.4f [%.4f, %.4f] (%d semillas)  %s" % (means[lab], min(v), max(v), len(v), lab))
    chosen = min(sorted(means), key=lambda l: means[l])
    ties = [l for l in means if l != chosen and means[l] == means[chosen]]
    dep = min(groups[chosen], key=lambda r: (r["best_score"], r["cfg"]["seed"]))
    if any(len(g) < 3 for g in groups.values()):
        out.append("  ATENCIÓN: hay configuraciones con menos de 3 semillas (DD70 pide 3 o más)")
    out += ["", "ELEGIDA: %s (media %.4f)%s" % (chosen, means[chosen],
                                               " -- EMPATE EXACTO con: %s" % "; ".join(ties) if ties else ""),
            "MODELO PARA EL CONTROLADOR: semilla %d, episodio %d (%.4f): %s" % (
                dep["cfg"]["seed"], dep["best_ep"], dep["best_score"], model_path(dep))]
    open(os.path.join(a.out, "seleccion.txt"), "w").write("\n".join(out) + "\n")
    json.dump({"chosen": chosen, "mean": means[chosen], "deployed_run": dep["run"], "deployed_seed": dep["cfg"]["seed"],
               "deployed_episode": dep["best_ep"], "runs": [r["run"] for r in groups[chosen]]},
              open(os.path.join(a.out, "seleccion.json"), "w"), indent=1)
    print("\n".join(out), flush=True)

    # ------------------------------------------------------------ 4: compuerta C con NumpyScorer
    net = Network(a.sdn)
    lam = c0["hop_penalty"]
    scales = [float(x) for x in c0["eval_scales"].split(",")]
    high = float(c0["high"])
    files = sorted(glob.glob(os.path.join(a.totem, "**", "IntraTM-*.xml"), recursive=True))
    times = totem_times(files)
    cache = {}

    def load(t):
        if t not in cache:
            cache[t] = load_totem_xml(times[t])
        return cache[t]

    a_delay = c0.get("a_delay", INSTALL_DELAY)
    val = build_sets(times, load, c0["val_day"], VAL_SEED, c0["a_per_matrix"], smoke=c0["smoke"], a_delay=a_delay,
                     with_hist=True)
    bg = c0.get("background", "shortest")
    ekw = envkw(groups[chosen][0]["cfg"])
    ref_g = eval_set(net, val, scales, policy_greedy_hop(lam), lam, background=bg)
    ref_s = eval_set(net, val, scales, policy_shortest, lam, oracle=True)
    gout = ["", "Compuerta C (DD84), %s a %gx, con el modelo del mejor punto y su evaluador en NumPy" % (c0["val_day"], high)]
    gate_dep = None
    for r in sorted(groups[chosen], key=lambda x: x["cfg"]["seed"]):
        ns = load_scorer(model_path(r))
        cur = eval_set(net, val, scales, ns.act, lam, **ekw)
        if set(cur) != set(r["rows_best"]):
            sys.exit("%s: la validación recalculada no tiene los mismos intervalos que eval_log.csv" % r["run"])
        dev = max(abs(cur[k]["cost"] - float(r["rows_best"][k]["cost"])) / max(1e-9, float(r["rows_best"][k]["cost"]))
                  for k in cur)
        ok, _, lines = gate_c(cur, ref_g, ref_s, high)
        mine = r is dep
        if mine:
            gate_dep = ok
        gout.append("  semilla %d%s: %s; puntaje recalculado %.4f (registrado %.4f); diferencia relativa máxima de costo "
                    "con lo registrado %.1e %s" % (r["cfg"]["seed"], " (MODELO ELEGIDO)" if mine else " (información)",
                                                    "PASA" if ok else "NO PASA", score(cur, ref_g), r["best_score"], dev,
                                                    "OK" if dev < 1e-4 else "-> NO REPRODUCE"))
        gout += ["    " + x for x in lines]
    gout += ["", "COMPUERTA C DEL MODELO ELEGIDO: %s" % ("PASA" if gate_dep else "NO PASA")]
    open(os.path.join(a.out, "seleccion.txt"), "a").write("\n".join(gout) + "\n")
    print("\n".join(gout), flush=True)
    if not a.test:
        print("\n(la prueba no se calculó; con --test se calcula una sola vez)")
        return

    # ------------------------------------------------------------ 5: prueba, una sola vez
    test = build_sets(times, load, c0["test_day"], TEST_SEED, c0["a_per_matrix"], daniela=a.tm, smoke=c0["smoke"],
                      a_delay=a_delay, with_hist=True)
    res = {"greedy_online": eval_set(net, test, scales, policy_greedy_hop(lam), lam, background=bg),
           "greedy_oracle": eval_set(net, test, scales, policy_greedy_hop(lam), lam, oracle=True),
           "shortest": eval_set(net, test, scales, policy_shortest, lam, oracle=True),
           "capacity": eval_set(net, test, scales, policy_capacity(net), lam, oracle=True)}
    for r in sorted(groups[chosen], key=lambda x: x["cfg"]["seed"]):
        res["dqn_s%d" % r["cfg"]["seed"]] = eval_set(net, test, scales, load_scorer(model_path(r)).act, lam, **ekw)
    with open(os.path.join(a.out, "test_log.csv"), "w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["type", "item", "scale", "policy", "cost", "cost_measured", "max_util", "links_over_1",
                    "stretch_hops", "extra_hops", "J"])
        for lab, rr in res.items():
            for (typ, iid, sc), x in sorted(rr.items()):
                w.writerow([typ, iid, sc, lab, round(x["cost"], 6), round(x["cost_measured"], 6), round(x["max_util"], 5),
                            x["links_over_1"], round(x["stretch_hops"], 5), x["extra_hops"], round(x["J"], 6)])
    tout = ["Prueba (%s; lo que llega es la tabla de Daniela), una sola vez, configuración elegida: %s" % (c0["test_day"], chosen),
            "Pares sin demanda medida (DQN y voraz en línea): %s." % ("camino más corto (DD85)" if bg == "shortest" else "camino por capacidad"),
            "Se reporta; no decide nada (DD84). Mediana por tipo y escala de costo(política)/costo(voraz en línea);",
            "entre paréntesis, intervalos con algún enlace sobre 1 / intervalos.", ""]
    g = res["greedy_online"]
    for lab, rr in res.items():
        med = medians_by(rr, g)
        parts = []
        for (typ, sc), v in med.items():
            ks = [k for k in rr if k[0] == typ and k[2] == sc]
            parts.append("%s x%g %.3f (%d/%d)" % (typ, sc, v, sum(1 for k in ks if rr[k]["links_over_1"] > 0), len(ks)))
        extra = ""
        if lab.startswith("dqn"):
            extra = " | puntaje ΣJ/ΣJ base %.4f" % score(rr, g)
        tout.append("  %-14s %s%s" % (lab, "; ".join(parts), extra))
    n_dqn = sum(1 for lab in res if lab.startswith("dqn"))
    tout += ["", "Stretch en saltos (media): " + "; ".join(
        "%s %.3f" % (lab, st.mean(x["stretch_hops"] for x in rr.values())) for lab, rr in res.items())]
    if n_dqn > 1:
        tout.append("(las semillas de la DQN se muestran todas; el modelo para el controlador es la semilla %d)" % dep["cfg"]["seed"])
    open(test_done, "w").write("\n".join(tout) + "\n")
    print("\n" + "\n".join(tout))


if __name__ == "__main__":
    main()
