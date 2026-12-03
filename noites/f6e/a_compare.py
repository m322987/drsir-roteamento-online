"""La comparación de A con carga alta (fase 6e, T88): la regla de A fijada antes de correr (DD105).

Uso (entorno drsir-rl), después de analyze_batch.py:
  python -I a_compare.py --tools ~/masters/drsir/tools --per-run <per_run.csv> --out <carpeta>
         [--flowsim ~/masters/drsir/flowsim] [--sdn ~/masters/drsir/repo/SDNapps_proac]
         [--anchor <corrida>] [--title <título>] <corrida> [<corrida> ...]

Usa las funciones de night_compare.py (v2.14) con estos cambios, que son la regla de A:
1. Ventana: las rondas de medición pedidas de 20 a 135 s desde el lanzamiento de los clientes. En A, cada 6 s arranca
   un origen y sus flujos duran 30 s: el tráfico va de ~5 a ~140 s. Con la ventana de B (20 a 270 s), la mitad de las
   rondas caen sin tráfico y la mediana cae en la bajada (6b, V95).
2. Uso máximo por sentido, la medida principal: en cada ronda, la carga de cada sentido con cada enrutamiento ponderado
   por la fracción de la ronda en que estuvo en vigor. Los caminos en vigor y sus horas son los de night_compare:
   installed/ para el sistema propio, y las versiones de drl_paths en la vuelta del controlador para DRSIR. De la
   corrida: la mediana de los máximos por ronda, el mayor y cuántas rondas pasan de 1. En A el sistema propio cambia de
   caminos casi en cada ciclo e instala ~1 s después de pedir la ronda; con la convención de DD100 (los caminos en vigor
   al empezar la ronda), cada ronda se le cuenta con la decisión anterior a la que rigió el ~90 % de ella.
3. Secundaria: la misma medida con la convención de DD100, en la misma ventana.
4. Congestión: la mediana, sobre las fotos de Metrics/ de la ventana, del retardo máximo de Ryu en los enlaces de
   1,55 Mbit/s es mayor que 5 ms.
5. Pérdida de iperf3 y retardo de la Fig. 4: los de analyze_batch (toda la corrida).
6. Qué corrida cuenta y la prueba de signo: como DD100 (la última sana; tolerancias 0,005, 0,05 ms y 0,001 puntos;
   con 12 horas pasa con 10 o más a favor, P = 0,019).
7. Además, la IPA en línea frente a la voraz en línea, con las mismas medidas y tolerancias.
El ancla (camino más corto en B a 1×) se mide como en B: ventana de 20 a 270 s.
"""
import argparse
import csv
import json
import os
import statistics as st
import sys

A_WINDOW = (20.0, 135.0)
B_WINDOW = (20.0, 270.0)


def weighted_direction(nc, run, net, window):
    """Uso máximo por sentido, ronda por ronda, con los enrutamientos ponderados por su tiempo en vigor."""
    tc = nc.t_clients(run)
    tl = nc.timeline(run, net)
    rounds = [json.loads(x) for x in open(os.path.join(run, "measure/rounds.jsonl"))]
    maxima = []
    for prev, r in zip(rounds, rounds[1:]):
        a, b = prev["t_pedido"], r["t_pedido"]
        if not (window[0] <= b - tc <= window[1]) or b <= a:
            continue
        start = None
        for t0, routing in tl:
            if t0 <= a:
                start = routing
        if start is None:
            continue
        segs = [(a, start)] + [(t0, routing) for t0, routing in tl if a < t0 < b]
        load = {}
        for i, (t0, routing) in enumerate(segs):
            t1 = segs[i + 1][0] if i + 1 < len(segs) else b
            w = (t1 - t0) / (b - a)
            for k, bps in r["tasas_bps"].items():
                p = routing.get(tuple(map(int, k.split("-"))))
                if p is None or bps <= 0:
                    continue
                for l in nc.path_links(p):
                    load[l] = load.get(l, 0.0) + w * bps
        if load:
            maxima.append(max(x / net.cap[tuple(sorted(l))] for l, x in load.items()))
    if not maxima:
        return None
    return {"u_med": st.median(maxima), "u_max": max(maxima), "rounds_over": sum(1 for x in maxima if x > 1.0),
            "rounds": len(maxima)}


def signs(nc, by, hours, mine, ref, keys):
    """[(nombre, a favor, empates, en contra)] de mine frente a ref, con las reglas de night_compare."""
    out = []
    for metric, key in keys:
        w = l = t = 0
        for h in hours:
            a, b = by.get((mine, h)), by.get((ref, h))
            if (not a or not b or not a.get("valid", True) or not b.get("valid", True)
                    or a.get(key) is None or b.get(key) is None):
                t += 1
                continue
            if key == "congested":
                if b[key] and not a[key]:
                    w += 1
                elif a[key] and not b[key]:
                    l += 1
                else:
                    t += 1
            else:
                diff = b[key] - a[key]
                tol = nc.TOL["u_med" if key.startswith("u_med") else key]
                if diff > tol:
                    w += 1
                elif diff < -tol:
                    l += 1
                else:
                    t += 1
        out.append((metric, w, t, l))
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("runs", nargs="+")
    ap.add_argument("--tools", required=True)
    ap.add_argument("--per-run", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--flowsim", default=os.path.expanduser("~/masters/drsir/flowsim"))
    ap.add_argument("--sdn", default=os.path.expanduser("~/masters/drsir/repo/SDNapps_proac"))
    ap.add_argument("--anchor", default=None)
    ap.add_argument("--title", default="A con carga alta")
    a = ap.parse_args()
    sys.path.insert(0, os.path.expanduser(a.tools))
    sys.path.insert(1, os.path.expanduser(a.flowsim))
    import night_compare as nc
    from flowsim.net import Network
    net = Network(os.path.expanduser(a.sdn))
    pr = {r["run"]: r for r in csv.DictReader(open(a.per_run))}
    chosen, notes = nc.pick_runs(a.runs, pr)
    rows = []
    nc.STEADY = A_WINDOW                       # la ventana de A para la convención y para las fotos de 1,55
    for run in chosen:
        row = nc.measure_run(run, net, pr)
        conv = {k: row.get(k) for k in ("u_med", "u_max", "rounds_over", "rounds")}
        try:
            wd = weighted_direction(nc, run, net, A_WINDOW)
        except (OSError, ValueError, KeyError, json.JSONDecodeError) as e:
            print("a_compare: %s sin la medida ponderada (%s: %s)" % (row["run"], type(e).__name__, e), file=sys.stderr)
            wd, row["valid"], row["error"] = None, False, "%s: %s" % (type(e).__name__, e)
        for k in ("u_med", "u_max", "rounds_over", "rounds"):
            row[k] = (wd or {}).get(k)
            row[k + "_conv"] = conv[k]
        rows.append(row)
    os.makedirs(a.out, exist_ok=True)
    keys = ["run", "system", "hour", "valid", "u_med", "u_max", "rounds_over", "rounds", "u_med_conv", "u_max_conv",
            "rounds_over_conv", "d155_med", "d155_max", "congested", "photos", "loss", "clients", "delay", "stretch",
            "health", "error"]
    with open(os.path.join(a.out, "noche_por_corrida.csv"), "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=keys, extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)
    out = ["%s: %d corridas, %d horas, %d sistemas" % (
        a.title, len(rows), len({r["hour"] for r in rows}), len({r["system"] for r in rows})),
        "Regla de A (DD105): rondas de %g a %g s; uso máximo ponderado por el tiempo en vigor de cada enrutamiento "
        "(la convención de DD100, al lado); congestión con las fotos de la misma ventana." % A_WINDOW, ""]
    present = {r["system"] for r in rows}
    hours = sorted({r["hour"] for r in rows})
    missing = [(s, h) for s in nc.LABEL if s in present for h in hours
               if not any(r["system"] == s and r["hour"] == h for r in rows)]
    if missing:
        out.append("ATENCIÓN: faltan corridas: %s" % ", ".join("%s %s" % (nc.LABEL[s], h) for s, h in missing))
    if notes:
        out.append("Repetidas o sin corrida sana:")
        out.extend("   " + x for x in notes)
    if missing or notes:
        out.append("")
    nc.compare(rows, out)
    by = {(r["system"], r["hour"]): r for r in rows}
    need = nc.need_for(len(hours))
    keys4 = (("uso máximo", "u_med"), ("congestión", "congested"), ("pérdida", "loss"), ("retardo", "delay"))
    out.append("")
    out.append("== Secundaria: el uso máximo con la convención de DD100 (caminos en vigor al empezar la ronda), misma ventana")
    for h in hours:
        out.append("   hora %s: %s" % (h, "; ".join("%s %s" % (nc.LABEL[s], nc.fmt(by[(s, h)].get("u_med_conv"), 3))
                                                   for s in ("ipa", "on", "dr", "sp", "cap", "san") if (s, h) in by)))
    for mine in (m for m in ("ipa", "on") if m in present):
        for ref in (x for x in ("dr", "sp", "cap", "san") if x in present):
            (_, w_, t_, l_), = signs(nc, by, hours, mine, ref, (("uso", "u_med_conv"),))
            out.append("   %-15s frente a %-21s uso máximo (convención) %d-%d-%d%s" % (
                nc.LABEL[mine], nc.LABEL[ref], w_, t_, l_, " PASA" if w_ >= need else ""))
    if "ipa" in present and "on" in present:
        out.append("")
        out.append("== La IPA en línea frente a la voraz en línea (mismas medidas y tolerancias)")
        cells = signs(nc, by, hours, "ipa", "on", keys4 + (("uso máximo (convención)", "u_med_conv"),))
        out.append("   " + "; ".join("%s %d-%d-%d" % c for c in cells))
        diffs = [abs(by[("ipa", h)]["u_med"] - by[("on", h)]["u_med"]) for h in hours
                 if ("ipa", h) in by and ("on", h) in by and by[("ipa", h)].get("u_med") is not None
                 and by[("on", h)].get("u_med") is not None]
        if diffs:
            out.append("   diferencia de uso máximo: mediana %.4f, máxima %.4f" % (st.median(diffs), max(diffs)))
    if a.anchor:
        nc.STEADY = B_WINDOW
        r = nc.measure_run(a.anchor, net, pr)
        out.append("")
        out.append("== Ancla (camino más corto en B a 1×, a las 09; ventana de B)")
        out.append("   %s: uso %s; 1,55 %s ms; retardo %s ms; pérdida %s" % (
            r["run"], nc.fmt(r.get("u_med"), 3), nc.fmt(r.get("d155_med"), 2), nc.fmt(r.get("delay"), 3),
            nc.fmt(r.get("loss"), 4)))
        out.append("   referencias: 6b 0,551 y 0,552, retardo 2,045 y 2,109 ms; 6d 0,553 y 0,554, retardo 2,036 y 2,046 ms")
    text = "\n".join(out) + "\n"
    open(os.path.join(a.out, "noche_resumen.txt"), "w").write(text)
    print(text)


if __name__ == "__main__":
    main()
