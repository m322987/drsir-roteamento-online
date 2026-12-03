"""La comparación de la noche de carga alta (fase 6; DD78, DD84 y DD100): una tabla por hora y la prueba de signo.
v2.14: también la 6b. Solo entran a la tabla, a las pruebas y a los conteos los sistemas que tienen corridas; la
estabilidad de DD84 se calcula solo en B; --title cambia el título del resumen. Se corre una vez por escenario.

Uso (entorno drsir-rl, desde tools/), después de analyze_batch.py:
  python -I night_compare.py --per-run <per_run.csv de analyze_batch> --out <carpeta>
         [--flowsim ~/masters/drsir/flowsim] [--sdn ~/masters/drsir/repo/SDNapps_proac]
         [--anchors <corrida inicial> <corrida final>] <corrida> [<corrida> ...]

El sistema de cada corrida sale del nombre de su carpeta, <fecha>_<hora>_<prefijo>_r<n>_<hh>, con el prefijo
f6_<sistema>_B2. Los sistemas son sp (camino más corto), dr (DRSIR original), san (DRSIR con ajustes), on (voraz en línea),
ipa (IPA en línea) y cap (camino por capacidad). La hora es la <hh> de la matriz.

Medidas por corrida, fijadas antes de la noche (DD100). Todas se toman en régimen, de 20 a 270 s desde el
lanzamiento de los clientes:
1. Uso máximo por sentido.
   - En cada ronda de medición y en cada sentido de cada enlace, la utilización es la suma de las tasas medidas de los
     pares cuyo camino en vigor lo cruza (measure/rounds.jsonl), dividida por la capacidad.
   - De cada ronda se toma el máximo. De la corrida se reportan la mediana de esos máximos, el mayor de ellos y cuántas
     rondas pasan de 1.
   - Caminos en vigor: installed/ si existe (INSTALL_NOW). Si no, las versiones de history/drl_paths, instaladas en
     la vuelta del controlador; cada foto de Metrics/ marca el fin de una vuelta. Se usa la semántica de instalación
     que dice run_info.txt (orig o dir).
2. Hora con congestión (DD84): la mediana, sobre las fotos de Metrics/, del retardo máximo de Ryu en los enlaces de
   1,55 Mbit/s es mayor que 5 ms.
3. Pérdida de iperf3 (%), la de analyze_batch, con los clientes incompletos al lado. Si faltan clientes, la pérdida es
   una cota inferior: los flujos que más sufren pueden no completar su informe.
4. Retardo (ms), el de la Fig. 4, de analyze_batch.
5. Solo para el sistema propio, la estabilidad de DD84: desde el tercer ciclo, el máximo de pares que cambian en un
   ciclo instalado.

Qué corrida cuenta. run_batch.sh repite una vez la corrida que falla, con el nombre terminado en _re. Por sistema y
hora cuenta la última corrida sana según analyze_batch (salud OK, con aviso o sin él). Si ninguna está sana, esa hora
cuenta como empate en todas las pruebas de ese sistema: no suma a favor de nadie. La tabla la muestra marcada.

Prueba de signo, por medida, del sistema propio (IPA en línea y voraz en línea) contra cada referencia:
- Una hora cuenta a favor si el sistema propio es mejor por más de la tolerancia: 0,005 en el uso, 0,05 ms en el
  retardo y 0,001 puntos porcentuales en la pérdida. Cuenta en contra si es peor por más de la tolerancia. Si no, es
  empate.
- En congestión, una hora cuenta a favor si la referencia congestiona y el sistema propio no, y en contra al revés.
- Los empates cuentan como no a favor.
- Con 12 horas, pasa con 10 o más a favor (P = 0,019, DD78). Con 16, pasa con 12 o más (P = 0,038, DD84).
Para cada medida se reporta también el sistema que gana más horas.
"""
import argparse
import csv
import glob
import json
import os
import re
import statistics as st
import sys
from math import comb

LABEL = {"sp": "camino más corto", "dr": "DRSIR original", "san": "DRSIR con ajustes", "cap": "camino por capacidad",
         "on": "voraz en línea", "ipa": "IPA en línea"}
MINE = ("ipa", "on")
REFS = ("dr", "san", "sp", "cap")
TOL = {"u_med": 0.005, "delay": 0.05, "loss": 0.001}
STEADY = (20.0, 270.0)
NAME = re.compile(r"^\d{4}-\d{2}-\d{2}_\d{4}_(.+)_r(\d+)_(\d{2})(_re)?$")


def p_sign(k, n):
    """P(X >= k) con X ~ Binomial(n, 1/2)."""
    return sum(comb(n, i) for i in range(k, n + 1)) / 2.0 ** n


def need_for(n):
    for k in range(n + 1):
        if p_sign(k, n) <= 0.05:
            return k
    return n + 1


def system_of(run):
    m = NAME.match(os.path.basename(run.rstrip("/")))
    if not m:
        return None, None
    prefix, hour = m.group(1), m.group(3)
    parts = prefix.split("_")
    return (parts[1] if len(parts) > 1 and parts[0].startswith("f6") else prefix), hour


def info(run):
    return open(os.path.join(run, "run_info.txt")).read()


def install_of(run):
    m = re.search(r"ajustes:.*INSTALL=(\S+)", info(run))
    return m.group(1) if m else "orig"


def t_clients(run):
    for l in open(os.path.join(run, "logs/events.tsv")):
        if "client_01 launched" in l:
            return float(l.split("\t")[0])
    raise ValueError("%s: sin el lanzamiento de los clientes en events.tsv" % run)


def path_links(p):
    return list(zip(p[:-1], p[1:]))


def timeline(run, net):
    """[(desde, {par: camino efectivo})], en orden."""
    recs = sorted(glob.glob(os.path.join(run, "installed/*.json")))
    if recs:
        out = []
        for f in recs:
            r = json.load(open(f))
            out.append((r["t_fin"], {tuple(map(int, k.split("-"))): v for k, v in r["caminos"].items()}))
        return out
    inst = install_of(run)
    versions = []
    for f in sorted(glob.glob(os.path.join(run, "history/drl_paths/*.json"))):
        m = re.match(r"\d+_([0-9.]+)\.json$", os.path.basename(f))
        if not m:
            continue
        d = json.load(open(f))
        dec = {(int(s), int(t)): list(d[s][t][0]) for s in d for t in d[s] if s != t}
        versions.append((float(m.group(1)), dec))
    out = []
    for f in sorted(glob.glob(os.path.join(run, "Metrics/*_net_metrics.csv")), key=os.path.getmtime):
        t_end = os.path.getmtime(f)
        older = [v for v in versions if v[0] <= t_end - 1.0]
        if older:
            out.append((t_end, net.effective_paths(older[-1][1], install=inst) if inst == "orig" else older[-1][1]))
    return out


def per_direction(run, net):
    tc = t_clients(run)
    tl = timeline(run, net)
    rounds = [json.loads(x) for x in open(os.path.join(run, "measure/rounds.jsonl"))]
    maxima = []
    for prev, r in zip(rounds, rounds[1:]):
        if not (STEADY[0] <= r["t_pedido"] - tc <= STEADY[1]):
            continue
        rt = None
        for t0, routing in tl:
            if t0 <= prev["t_pedido"]:
                rt = routing
        if rt is None:
            continue
        load = {}
        for k, bps in r["tasas_bps"].items():
            p = rt.get(tuple(map(int, k.split("-"))))
            if p is None or bps <= 0:
                continue
            for l in path_links(p):
                load[l] = load.get(l, 0.0) + bps
        if load:
            maxima.append(max(x / net.cap[tuple(sorted(l))] for l, x in load.items()))
    if not maxima:
        return None
    return {"u_med": st.median(maxima), "u_max": max(maxima), "rounds_over": sum(1 for x in maxima if x > 1.0),
            "rounds": len(maxima)}


def slow_delay(run, net):
    tc = t_clients(run)
    slow = {l for l in net.dlinks if net.cap[tuple(sorted(l))] < 2e6}
    per_photo = []
    for f in glob.glob(os.path.join(run, "Metrics/*_net_metrics.csv")):
        if not (STEADY[0] <= os.path.getmtime(f) - tc <= STEADY[1]):
            continue
        rows = [l.strip().split(",") for l in open(f)][1:]
        d = [float(x[4]) for x in rows if len(x) > 4 and ((int(x[0]), int(x[1])) in slow or (int(x[1]), int(x[0])) in slow)]
        if d:
            per_photo.append(max(d))
    if not per_photo:
        return None
    med = st.median(per_photo)
    return {"d155_med": med, "d155_max": max(per_photo), "congested": med > 5.0, "photos": len(per_photo)}


def stability(run):
    f = os.path.join(run, "online/cycles.csv")
    if not os.path.exists(f):
        return None
    info = os.path.join(run, "run_info.txt")
    if os.path.exists(info) and re.search(r"^escenario:\s+A\b", open(info).read(), re.M):
        return None                       # v2.14: la estabilidad de DD84 es de B; en A el tráfico cambia

    worst = 0
    for r in csv.DictReader(open(f)):
        if int(r["ciclo"]) >= 3 and r["cambia"] == "1":
            worst = max(worst, int(r["pares_distintos"]))
    return worst


def measure_run(run, net, pr):
    sysname, hour = system_of(run)
    row = {"run": os.path.basename(run.rstrip("/")), "system": sysname, "hour": hour}
    p = pr.get(row["run"], {})
    row["valid"] = p.get("health", "").startswith("OK")
    try:
        row.update(per_direction(run, net) or {})
        row.update(slow_delay(run, net) or {})
    except (OSError, ValueError, KeyError, json.JSONDecodeError) as e:
        # una corrida que no se puede medir no cuenta (empate), y la noche sigue con las demás
        print("night_compare: %s no se puede medir (%s: %s)" % (row["run"], type(e).__name__, e), file=sys.stderr)
        row["valid"] = False
        row["error"] = "%s: %s" % (type(e).__name__, e)
    row["loss"] = float(p["iperf_loss_pct"]) if p.get("iperf_loss_pct") not in (None, "") else None
    row["delay"] = float(p["delay_ms"]) if p.get("delay_ms") not in (None, "") else None
    row["clients"] = "%s/%s" % (p.get("clients_ok", "?"), p.get("clients_req", "?"))
    row["health"] = p.get("health", "?")
    row["stretch"] = float(p["stretch"]) if p.get("stretch") not in (None, "") else None
    try:
        row["stab"] = stability(run) if sysname in MINE else None
    except (OSError, ValueError, KeyError) as e:
        row["stab"] = None
        print("night_compare: %s sin estabilidad (%s)" % (row["run"], e), file=sys.stderr)
    return row


def pick_runs(runs, pr):
    """Por sistema y hora, la corrida que cuenta: la última sana; si ninguna lo está, la última (que no cuenta).
    Devuelve las elegidas y una nota por cada sistema y hora con más de un intento o sin corrida sana."""
    groups = {}
    for run in runs:
        s, h = system_of(run)
        if s not in LABEL:
            print("night_compare: se salta %s (sistema desconocido)" % run, file=sys.stderr)
            continue
        groups.setdefault((s, h), []).append(run)
    chosen, notes = [], []
    for (s, h), rs in sorted(groups.items()):
        rs = sorted(rs, key=lambda r: os.path.basename(r.rstrip("/")))
        ok = [r for r in rs if pr.get(os.path.basename(r.rstrip("/")), {}).get("health", "").startswith("OK")]
        chosen.append(ok[-1] if ok else rs[-1])
        if len(rs) > 1 or not ok:
            notes.append("%s %s: %d intento(s); %s" % (
                LABEL[s], h, len(rs), ("cuenta " + os.path.basename(ok[-1].rstrip("/"))) if ok
                else "ninguno sano, la hora cuenta como empate"))
    return chosen, notes


def compare(rows, out):
    by = {(r["system"], r["hour"]): r for r in rows}
    hours = sorted({r["hour"] for r in rows})
    present = [s for s in ("ipa", "on", "cap", "sp", "dr", "san") if any(r["system"] == s for r in rows)]   # v2.14
    n = len(hours)
    need = need_for(n)
    P = out.append
    P("== Por hora (uso máximo por sentido: mediana de las rondas | máx. | rondas > 1; retardo en los enlaces de "
      "1,55 Mbit/s: mediana de las fotos, * = congestión; pérdida de iperf3 % y clientes; retardo de la Fig. 4)")
    for h in hours:
        P("hora %s" % h)
        for s in present:
            r = by.get((s, h))
            if not r:
                P("   %-21s (sin corrida)" % LABEL[s])
                continue
            P("   %-21s uso %s | %s | %s   1,55: %s%s   pérdida %s (%s)   retardo %s ms%s" % (
                LABEL[s], fmt(r.get("u_med"), 3), fmt(r.get("u_max"), 3), r.get("rounds_over", "-"),
                fmt(r.get("d155_med"), 1), "*" if r.get("congested") else " ", fmt(r.get("loss"), 4), r["clients"],
                fmt(r.get("delay"), 2), "   estabilidad %s" % r["stab"] if r.get("stab") is not None else "")
              + ("" if r.get("valid", True) else "   NO CUENTA (%s)" % (r.get("error") or r.get("health", "?"))))
    P("")
    if need > n:
        P("== Prueba de signo: con %d horas no puede pasar (hacen falta al menos 5)" % n)
    else:
        P("== Prueba de signo, %d horas: pasa con %d o más a favor (P = %.3f). Tolerancias: uso %.3f, retardo %.2f ms, "
          "pérdida %.3f puntos" % (n, need, p_sign(need, n), TOL["u_med"], TOL["delay"], TOL["loss"]))
    verdicts = {}
    for mine in (m for m in MINE if m in present):
        for ref in (x for x in REFS if x in present):
            cells = []
            for metric, key in (("uso máximo", "u_med"), ("congestión", "congested"), ("pérdida", "loss"), ("retardo", "delay")):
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
                        diff = b[key] - a[key]        # positivo: el sistema propio es menor (mejor)
                        if diff > TOL[key]:
                            w += 1
                        elif diff < -TOL[key]:
                            l += 1
                        else:
                            t += 1
                ok = w >= need
                verdicts[(mine, ref, metric)] = ok
                cells.append("%s %d-%d-%d%s" % (metric, w, t, l, " PASA" if ok else ""))
            P("   %-15s frente a %-21s %s" % (LABEL[mine], LABEL[ref], "; ".join(cells)))
    P("   (a favor-empate-en contra; PASA = %d o más horas a favor)" % need)
    valid = lambda s, h: (s, h) in by and by[(s, h)].get("valid", True)
    cong = {s: sum(1 for h in hours if valid(s, h) and by[(s, h)].get("congested")) for s in LABEL}
    nval = {s: sum(1 for h in hours if valid(s, h)) for s in LABEL}
    P("")
    P("Horas con congestión, de %d: %s" % (n, "; ".join("%s %d%s" % (LABEL[s], cong[s], "" if nval[s] == n else
                                                                     " (de %d que cuentan)" % nval[s])
                                                         for s in present)))
    stab = [by[(s, h)]["stab"] for s in MINE for h in hours if valid(s, h) and by[(s, h)].get("stab") is not None]
    if stab:
        P("Estabilidad del sistema propio (DD84, como mucho 5 pares por ciclo desde el tercero): peor caso %d pares; %s"
          % (max(stab), "SÍ" if max(stab) <= 5 else "NO"))
    return verdicts


def fmt(x, nd):
    return "-" if x is None else ("%." + str(nd) + "f") % x


def selftest():
    assert need_for(12) == 10 and abs(p_sign(10, 12) - 0.0193) < 1e-3, "regla de 12 horas"
    assert need_for(16) == 12 and abs(p_sign(12, 16) - 0.0384) < 1e-3, "regla de 16 horas"
    rows = [{"system": s, "hour": h, "u_med": u, "congested": c, "loss": lo, "delay": d, "clients": "1/1", "stab": None}
            for h in ("05", "07") for s, u, c, lo, d in (("ipa", 0.80, False, 0.0, 2.0), ("on", 0.80, False, 0.0, 2.0),
                                                           ("sp", 1.20, True, 0.1, 30.0), ("dr", 0.802, False, 0.0, 2.03),
                                                           ("san", 0.70, True, 0.5, 1.0), ("cap", 0.9, False, 0.0, 2.0))]
    v = compare(rows, [])
    assert v[("ipa", "sp", "uso máximo")] is False                      # 2 horas no alcanzan
    out = []
    compare(rows, out)
    text = "\n".join(out)
    assert "frente a DRSIR original        uso máximo 0-2-0" in text, text      # 0,002 está dentro de la tolerancia
    assert "frente a DRSIR con ajustes     uso máximo 0-0-2; congestión 2-0-0; pérdida 2-0-0; retardo 0-0-2" in text, text
    assert "frente a camino más corto      uso máximo 2-0-0; congestión 2-0-0; pérdida 2-0-0; retardo 2-0-0" in text, text
    # una referencia sin corrida sana en una hora: esa hora es empate, no a favor
    rows[2]["valid"] = False                                            # camino más corto, hora 05
    out = []
    compare(rows, out)
    text = "\n".join(out)
    assert "frente a camino más corto      uso máximo 1-1-0; congestión 1-1-0" in text, text
    assert "camino más corto 1 (de 1 que cuentan)" in text, text
    # qué intento cuenta: el último sano; el humo y los nombres ajenos se saltan
    pr = {"2026-11-26_1900_f6_sp_B2_r1_13": {"health": "FALLA: ciclos=3"},
          "2026-11-26_1908_f6_sp_B2_r1_13_re": {"health": "OK (aviso: iperf3 perdió 5 paquetes)"},
          "2026-11-26_1916_f6_dr_B2_r1_13": {"health": "FALLA: Traceback=1"},
          "2026-11-26_1924_f6_dr_B2_r1_13_re": {"health": "FALLA: Traceback=2"},
          "2026-11-26_1932_f6a_sp_B2_r2_21": {"health": "OK"}}
    names = list(pr) + ["2026-11-26_1850_noche_humo"]
    chosen, notes = pick_runs(["/x/%s/" % n for n in names], pr)
    got = [os.path.basename(c.rstrip("/")) for c in chosen]
    assert got == ["2026-11-26_1924_f6_dr_B2_r1_13_re", "2026-11-26_1908_f6_sp_B2_r1_13_re",
                   "2026-11-26_1932_f6a_sp_B2_r2_21"], got
    assert len(notes) == 2 and "ninguno sano" in notes[0] and "cuenta 2026-11-26_1908" in notes[1], notes
    assert system_of("/x/2026-11-26_1932_f6a_sp_B2_r2_21/") == ("sp", "21")
    # v2.14: con solo dos sistemas (la 6b), las pruebas y los conteos son de esos dos
    two = [dict(r) for r in rows if r["system"] in ("ipa", "dr")]
    out = []
    compare(two, out)
    text = "\n".join(out)
    assert "frente a DRSIR original" in text and "camino más corto" not in text and "voraz en línea" not in text, text
    print("night_compare: autoprueba OK")


def main():
    if sys.argv[1:] == ["--selftest"]:
        selftest()
        return
    ap = argparse.ArgumentParser()
    ap.add_argument("runs", nargs="+")
    ap.add_argument("--per-run", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--flowsim", default=os.path.expanduser("~/masters/drsir/flowsim"))
    ap.add_argument("--sdn", default=os.path.expanduser("~/masters/drsir/repo/SDNapps_proac"))
    ap.add_argument("--anchors", nargs=2, default=None)
    ap.add_argument("--title", default="Noche de carga alta")
    a = ap.parse_args()
    sys.path.insert(0, a.flowsim)
    from flowsim.net import Network
    net = Network(a.sdn)
    pr = {r["run"]: r for r in csv.DictReader(open(a.per_run))}
    chosen, notes = pick_runs(a.runs, pr)
    rows = [measure_run(run, net, pr) for run in chosen]
    os.makedirs(a.out, exist_ok=True)
    keys = ["run", "system", "hour", "valid", "u_med", "u_max", "rounds_over", "rounds", "d155_med", "d155_max",
            "congested", "photos", "loss", "clients", "delay", "stretch", "stab", "health", "error"]
    with open(os.path.join(a.out, "noche_por_corrida.csv"), "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=keys, extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)
    out = ["%s: %d corridas, %d horas, %d sistemas" % (
        a.title, len(rows), len({r["hour"] for r in rows}), len({r["system"] for r in rows})), ""]
    present = {r["system"] for r in rows}
    missing = [(s, h) for s in LABEL if s in present for h in sorted({r["hour"] for r in rows})
               if not any(r["system"] == s and r["hour"] == h for r in rows)]
    if missing:
        out.append("ATENCIÓN: faltan corridas: %s" % ", ".join("%s %s" % (LABEL[s], h) for s, h in missing))
    if notes:
        out.append("Repetidas o sin corrida sana:")
        out.extend("   " + x for x in notes)
    if missing or notes:
        out.append("")
    compare(rows, out)
    if a.anchors:
        out.append("")
        out.append("== Anclas (la misma corrida al empezar y al terminar la noche; deriva del equipo)")
        an = [measure_run(r, net, pr) for r in a.anchors]
        for r in an:
            out.append("   %s: uso %s; 1,55 %s ms; retardo %s ms; pérdida %s" % (
                r["run"], fmt(r.get("u_med"), 3), fmt(r.get("d155_med"), 2), fmt(r.get("delay"), 3), fmt(r.get("loss"), 4)))
        if an[0].get("delay") is not None and an[1].get("delay") is not None:
            out.append("   deriva del retardo de la Fig. 4: %+.3f ms" % (an[1]["delay"] - an[0]["delay"]))
    text = "\n".join(out) + "\n"
    open(os.path.join(a.out, "noche_resumen.txt"), "w").write(text)
    print(text)


if __name__ == "__main__":
    main()
