"""Análisis de un lote de corridas de DRSIR (nivel 3): salud de cada corrida, métricas de la Fig. 4,
variabilidad entre repeticiones y comparación con el artículo. Solo lee las corridas.

Uso:
  python3 -I analyze_batch.py --analyze <analyze_run.py> --sdn <SDNapps_proac> --tm <tabla.csv> \
      --out <carpeta de salida> <corrida> [<corrida> ...]

Para cada corrida ejecuta analyze_run.py (el mismo de los hitos; su salida queda en <out>/analysis/) y
paper_metrics.one(). Escribe <out>/per_run.csv, <out>/per_hour.csv y <out>/report.txt.

Criterios de nivel 2 por corrida (DD22): 28 ciclos; 0 Traceback; clientes de iperf3 completos; 0 paquetes
perdidos; CPU media durante el tráfico < 10 %; time_DRL mediana con tráfico < 2 s; tiempo restante mínimo > 0;
carga medida/esperada enlace a enlace con mediana entre 0,95 y 1,10 y p10 de al menos 0,70.
Repeticiones: media, desviación, CV e intervalo de confianza del 95 % (t de Student); para cada métrica,
la semiamplitud del intervalo con N = 3 y N = 5, en % de la media, estimada con la desviación observada.

Versión 2 (19 nov, noche): agrupa por configuración (política, escenario, escala, opciones AJUSTE_*,
pérdida configurada y retardo, leídas de run_info.txt; las corridas anteriores quedan como DRSIR
original). En configuraciones con pérdida configurada o escala distinta de 1, los paquetes perdidos y la
razón medida/esperada se reportan pero no cuentan como falla. Agrega una comparación entre
configuraciones sobre las horas en común, contra la reproducción (drsir | A | x1 | orig).

Versión 2.3 (21 nov, DD52): quinta métrica, la pérdida de extremo a extremo de iperf3 (paquetes perdidos
/ paquetes, en los servidores, sobre toda la corrida). La pérdida de Ryu se sigue reportando igual que en el
artículo. Como la pérdida de iperf3 pasa a ser un resultado, los paquetes perdidos son un aviso, no una
falla: una corrida donde un sistema congestiona la red no debe quedar fuera de los promedios.

Versión 2.6 (24 nov, DD64, T40): (1) el umbral de CPU de la salud es por sistema: 25 % en B para todos; en A,
15 % para el DRSIR con ajustes (sus corridas de c2 con el ciclo normal llegaron a 12,4 %) y 10 % para los demás;
(2) en B, la ventana de análisis es fija (B_DURATION + 15 s, cortada 2 s antes del cierre de la red; V65), en
analyze_run.py y en common.traffic_window; (3) los argumentos que no son carpetas de corrida (sin run_info.txt)
se ignoran y se avisan, en vez de tumbar el resumen (V79)."""
import argparse
import csv
import math
import os
import re
import statistics as st
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common as C  # noqa: E402
import paper_metrics as PM  # noqa: E402

T975 = {1: 12.71, 2: 4.30, 3: 3.18, 4: 2.78, 5: 2.57, 6: 2.45, 7: 2.36, 8: 2.31, 9: 2.26, 10: 2.23}
METRICS = ["stretch", "delay_ms", "loss_pct", "thr_kbps", "iperf_loss_pct"]
LABEL = {"stretch": "stretch", "delay_ms": "retardo (ms)", "loss_pct": "pérdida Ryu (%)", "thr_kbps": "throughput (kbit/s)",
         "iperf_loss_pct": "pérdida iperf3 (%)"}
SHORT = {"stretch": "stretch", "delay_ms": "retardo", "loss_pct": "pérdida Ryu", "thr_kbps": "throughput",
         "iperf_loss_pct": "pérdida iperf3"}


def num(pat, txt, cast=float, group=1):
    m = re.search(pat, txt)
    return cast(m.group(group)) if m else None


def parse_analysis(txt):
    r = {}
    tb = re.findall(r"(\w+)\.log: Traceback=(\d+) D4=(\d+)", txt)
    r["traceback"] = sum(int(x[1]) for x in tb)
    r["d4"] = sum(int(x[2]) for x in tb)
    r["cycles"] = num(r"== agente: (\d+) ciclos", txt, int)
    r["cpu_during"] = num(r"durante\s+n=\s*\d+\s+CPU media ([\d.]+) %", txt)
    r["tdrl_med"] = num(r"con tráfico: ciclos [\d-]+ \(n=\d+\) time_DRL mediana ([\d.]+) s", txt)
    r["remain_min"] = num(r"tiempo restante del ciclo \(agent\.log\): mín ([-\d.]+) s", txt)
    m = re.search(r"clientes (\d+) de (\d+) completos \(pedidos en la matriz: (\d+)\)", txt)
    r["clients_ok"], r["clients_req"] = (int(m.group(1)), int(m.group(3))) if m else (None, None)
    r["lost"] = num(r"servidores: (\d+) perdidos de", txt, int)
    r["pkts"] = num(r"servidores: \d+ perdidos de (\d+) paquetes", txt, int)
    r["iperf_loss_pct"] = num(r"pérdida iperf3 \(servidores\): ([\d.]+|nan) %", txt)
    r["sent_req"] = num(r"enviado [\d.]+ Mbit/s, pedido [\d.]+ Mbit/s, razón ([\d.]+)", txt)
    r["maxutil"] = num(r"resumen fotos con tráfico \(n=\d+\): máx used/cap ([\d.]+)", txt)
    r["ratio_med"] = num(r"razón medida/esperada mediana ([\d.]+), p10", txt)
    r["ratio_p10"] = num(r"razón medida/esperada mediana [\d.]+, p10 ([\d.]+)", txt)
    m = re.search(r"resumen: acciones distintas (\d+)-(\d+); acción 0 en (\d+)-(\d+) %; coincidencia (\d+)-(\d+) %", txt)
    if m:
        r["act_min"], r["act_max"] = int(m.group(1)), int(m.group(2))
        r["argmin_min"], r["argmin_max"] = int(m.group(5)), int(m.group(6))
    dom = re.findall(r"ciclo\s+\d+: \d+ acciones distintas, dominante (\d+)", txt)
    r["cycles_dom0"] = sum(1 for x in dom if x == "0")
    m = re.search(r"no se aplica al instalar: mín (\d+), mediana (\d+), máx (\d+)", txt)
    if m:
        r["noaplic_min"], r["noaplic_med"], r["noaplic_max"] = map(int, m.groups())
    r["loss_vals"] = num(r"valores > 0: (\d+)", txt, int)
    m = re.search(r"pares cuyo argmin cambia por la pérdida: (\d+) a (\d+)", txt)
    if m:
        r["argmin_loss_min"], r["argmin_loss_max"] = map(int, m.groups())
    return r


def cpu_limit(r):
    """v2.6 (DD64): umbral de CPU media durante el tráfico, por sistema. v2.5: 10 % en A y 25 % en B para todos.
    En B van los 465 flujos a la vez (p4: 12 a 15 %). El DRSIR con ajustes gasta más CPU que el original en A: en c2
    tres corridas con el ciclo normal dieron 10,4 a 12,4 %, y se usaron con aviso (DD64). Para él, 15 % en A."""
    if r.get("scenario", "A") != "A":
        return 25
    if r.get("policy", "drsir") == "drsir" and "ajustes" in r.get("ajustes", "orig"):
        return 15
    return 10


def health(r):
    bad = []
    nominal = r.get("nominal", True)
    if r.get("cycles") != 28:
        bad.append("ciclos=%s" % r.get("cycles"))
    if r.get("traceback"):
        bad.append("Traceback=%d" % r["traceback"])
    if r.get("clients_ok") is None or (nominal and r["clients_ok"] != r["clients_req"]):
        bad.append("clientes %s/%s" % (r.get("clients_ok"), r.get("clients_req")))
    cpu_max = cpu_limit(r)  # v2.6 (DD64): por sistema
    if r.get("cpu_during") is None or r["cpu_during"] >= cpu_max:
        bad.append("CPU=%s" % r.get("cpu_during"))
    # v2.2: time_DRL alto es un aviso; lo que importa es que el ciclo termine a tiempo (restante > 0)
    if r.get("tdrl_med") is None or r["tdrl_med"] >= 5:
        bad.append("time_DRL=%s" % r.get("tdrl_med"))
    if r.get("remain_min") is None or r["remain_min"] <= 0:
        bad.append("restante=%s" % r.get("remain_min"))
    if r.get("ratio_med") is None or (nominal and not (0.95 <= r["ratio_med"] <= 1.10)):
        bad.append("medida/esperada=%s" % r.get("ratio_med"))
    # p10 bajo: el camino que se instaló no es el que supone el análisis (instalación del controlador / AJUSTE_INSTALL).
    # Umbral fijado con la noche 1: con la semántica correcta, p10 de 0,79 a 0,96 (28 corridas);
    # con la equivocada, 0,52 y 0,61 (dos pruebas). Las primeras fotos con tráfico bajan el p10.
    if nominal and (r.get("ratio_p10") is None or r["ratio_p10"] < 0.70):
        bad.append("medida/esperada p10=%s" % r.get("ratio_p10"))
    warn = []
    if r.get("battery"):
        warn.append("sin cargador")
    if r.get("lost"):  # v2.3: la pérdida de iperf3 es un resultado (DD52)
        warn.append("iperf3 perdió %d paquetes" % r["lost"])
    if r.get("tdrl_med") is not None and 2 <= r["tdrl_med"] < 5:
        warn.append("time_DRL %.2f s" % r["tdrl_med"])
    if not nominal and r.get("clients_ok") is not None and r["clients_ok"] != r["clients_req"]:
        warn.append("clientes %s/%s" % (r["clients_ok"], r["clients_req"]))
    if bad:
        return "FALLA: " + ", ".join(bad)
    return "OK" + (" (aviso: " + ", ".join(warn) + ")" if warn else "")


def config_of(run):
    info = open(os.path.join(run, "run_info.txt")).read()
    g = lambda pat, d: (re.search(pat, info).group(1).strip() if re.search(pat, info) else d)
    aj = g(r"ajustes:\s+(.*)", "A1=0 A2=0 INSTALL=orig")
    flags = dict(x.split("=") for x in aj.split())
    sl = "ajustes" if any(flags.get(k) == "1" for k in ("A1", "A2")) else ""
    if flags.get("INSTALL", "orig") != "orig":
        sl = (sl + "+" if sl else "") + "install_" + flags["INSTALL"]
    c = {"policy": g(r"política:\s+(\S+)", "drsir"), "scenario": g(r"escenario:\s+(\S+)", "A"),
         "scale": float(g(r"escala:\s+(\S+)", "1")), "ajustes": sl or "orig",
         "loss_conf": g(r"pérdida conf:\s+(.*)", "ninguna"), "delay": g(r"retardo:\s+(\S+)", "1ms")}
    c["branch"] = g(r"\(rama (\S+?)[,)]", "own-env-py3")
    c["battery"] = "cargador=0" in info  # v2.4 (V46): sin cargador, el agente es más lento
    c["measure"] = g(r"medición:\s+(\S+)", "apagada") != "apagada"   # v2.7 (DD77): con la medición por par
    lab = "%s | %s | x%g | %s" % (c["policy"], c["scenario"], c["scale"], c["ajustes"])
    if c["branch"] != "own-env-py3":
        lab += " | rama " + c["branch"]
    if c["measure"]:
        lab += " | medición"
    if c["loss_conf"] != "ninguna":
        lab += " | pérdida " + c["loss_conf"]
    if c["delay"] != "1ms":
        lab += " | retardo " + c["delay"]
    c["config"] = lab
    c["nominal"] = c["loss_conf"] == "ninguna" and c["scale"] == 1.0
    return c


REPRO = "drsir | A | x1 | orig"


def rep_of(name):
    m = re.search(r"_r(\d+)_\d\d$", name)
    return int(m.group(1)) if m else 0


def ci(xs):
    n = len(xs)
    m = st.mean(xs)
    if n < 2:
        return m, float("nan"), float("nan"), float("nan")
    sd = st.stdev(xs)
    return m, sd, (sd / m * 100 if m else float("nan")), T975[n - 1] * sd / math.sqrt(n)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--analyze", required=True)
    ap.add_argument("--sdn", required=True)
    ap.add_argument("--tm", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("runs", nargs="+")
    a = ap.parse_args()
    os.makedirs(os.path.join(a.out, "analysis"), exist_ok=True)
    rows = []
    # v2.6 (V79): solo carpetas de corrida; lo demás que atrape el patrón (por ejemplo diag_c2_B.txt) se avisa
    runs = []
    for run in a.runs:
        if os.path.isdir(run) and os.path.isfile(os.path.join(run, "run_info.txt")):
            runs.append(run)
        else:
            print("se ignora (no es una carpeta de corrida): %s" % run, flush=True)
    if not runs:
        raise SystemExit("ninguna carpeta de corrida entre los argumentos")
    for run in sorted(runs):
        run = run.rstrip("/")
        name = os.path.basename(run)
        out = subprocess.run([sys.executable, "-I", a.analyze, run, a.sdn, a.tm], capture_output=True, text=True)
        open(os.path.join(a.out, "analysis", name + ".txt"), "w").write(out.stdout + out.stderr)
        r = parse_analysis(out.stdout)
        r["run"], r["rep"] = name, rep_of(name)
        r.update(config_of(run))
        r["hour"], pm = PM.one(run)
        s, d, l, b, nph = pm["tráfico"]
        r.update(stretch=s, delay_ms=d, loss_pct=l, thr_kbps=b, photos=nph,
                 stretch_all=pm["todas"][0], analyze_rc=out.returncode)
        r["health"] = health(r) if out.returncode == 0 else "FALLA: analyze_run.py terminó con código %d" % out.returncode
        if nph == 0 and r["health"].startswith("OK"):  # v2.4
            r["health"] = "FALLA: sin fotos de métricas con tráfico"
        rows.append(r)
        print("%-34s %s" % (name, r["health"]), flush=True)

    keys = ["run", "config", "policy", "scenario", "scale", "ajustes", "loss_conf", "delay", "hour", "rep", "health", "cycles", "traceback", "d4", "cpu_during", "tdrl_med", "remain_min",
            "clients_ok", "clients_req", "lost", "sent_req", "ratio_med", "ratio_p10", "maxutil", "act_min", "act_max",
            "cycles_dom0", "argmin_min", "argmin_max", "noaplic_min", "noaplic_med", "noaplic_max", "loss_vals",
            "argmin_loss_min", "argmin_loss_max", "photos", "stretch", "stretch_all", "delay_ms", "loss_pct", "thr_kbps",
            "pkts", "iperf_loss_pct"]
    with open(os.path.join(a.out, "per_run.csv"), "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=keys, extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)

    ok = [r for r in rows if r["health"].startswith("OK")]
    hrows, rep = [], []
    P = rep.append
    P("== Lote: %d corridas; nivel 2 OK en %d" % (len(rows), len(ok)))
    for r in rows:
        if not r["health"].startswith("OK") or "aviso" in r["health"]:
            P("   %s: %s" % (r["run"], r["health"]))
    configs = sorted(set(r["config"] for r in ok), key=lambda c: (c != REPRO, c))
    for cfg in configs:
        cok = [r for r in ok if r["config"] == cfg]
        P("\n######## Configuración: %s (%d corridas OK)" % (cfg, len(cok)))
        P("== Por hora: media de las repeticiones frente a la Fig. 4 del artículo (a ojo; DRSIR original)")
        P("hora  N  " + "  ".join("%-24s" % ("%s nos / art" % SHORT[m]) for m in METRICS))
        chrows = []
        for h in sorted(set(r["hour"] for r in cok)):
            sub = [r for r in cok if r["hour"] == h]
            art = PM.ART.get(h, (float("nan"),) * 4)
            hr = {"config": cfg, "hour": h, "n": len(sub)}
            cells = []
            for k, m in enumerate(METRICS):
                mean, sd, cv, hw = ci([r[m] for r in sub])
                ak = art[k] if k < len(art) else float("nan")  # el artículo no reporta la pérdida de iperf3
                hr.update({m + "_mean": mean, m + "_sd": sd, m + "_cv_pct": cv, m + "_ci95": hw, m + "_art": ak,
                           m + "_ratio_art": mean / ak if ak else float("nan")})
                fmt = "%.3f / %.3f" if m == "stretch" else ("%.4f / %.4f" if m in ("loss_pct", "iperf_loss_pct") else "%.1f / %.1f")
                txt = (fmt % (mean, ak)) if not math.isnan(ak) else (fmt.split(" / ")[0] % mean + " / —")
                cells.append("%-24s" % txt)
            for extra in ("cycles_dom0", "argmin_min", "argmin_max", "noaplic_med", "act_max"):
                vals = [r[extra] for r in sub if r.get(extra) is not None]
                hr[extra + "_mean"] = st.mean(vals) if vals else float("nan")
            chrows.append(hr)
            P("%s   %d  %s" % (h, len(sub), "  ".join(cells)))
        hrows += chrows
        if chrows:
            P("== Razón nosotros / artículo, sobre las horas medidas: mediana [mín, máx]")
            for m in METRICS:
                rr = [x[m + "_ratio_art"] for x in chrows if not math.isnan(x[m + "_ratio_art"])]
                if rr:
                    P("  %-20s %.2f  [%.2f, %.2f]" % (LABEL[m], st.median(rr), min(rr), max(rr)))
        multi = [x for x in chrows if x["n"] >= 2]
        if multi:
            P("== Variabilidad entre repeticiones (horas con N >= 2)")
            P("hora  N  métrica               media      desv.     CV %   IC95 ± (% media)   IC95 con N=3 / N=5 (% media)")
            for x in multi:
                for m in METRICS:
                    mean, sd, n = x[m + "_mean"], x[m + "_sd"], x["n"]
                    hw3 = T975[2] * sd / math.sqrt(3) / mean * 100 if mean else float("nan")
                    hw5 = T975[4] * sd / math.sqrt(5) / mean * 100 if mean else float("nan")
                    P("%s   %d  %-20s %9.4f  %9.4f  %5.1f   %5.1f               %5.1f / %5.1f" % (
                        x["hour"], n, LABEL[m], mean, sd, x[m + "_cv_pct"],
                        x[m + "_ci95"] / mean * 100 if mean else float("nan"), hw3, hw5))
    others = [c for c in configs if c != REPRO]
    if REPRO in configs and others:
        P("\n######## Comparación entre configuraciones, sobre las horas en común con la reproducción (%s)" % REPRO)
        P("Diferencia relativa de la media por hora, configuración frente a reproducción: mediana [mín, máx] en %; acciones e instalación")
        base = {x["hour"]: x for x in hrows if x["config"] == REPRO}
        for cfg in others:
            cur = {x["hour"]: x for x in hrows if x["config"] == cfg}
            hs = sorted(set(base) & set(cur))
            if not hs:
                continue
            P("-- %s (horas en común: %s)" % (cfg, " ".join(hs)))
            for m in METRICS:
                if m == "iperf_loss_pct":  # suele ser 0 en la reproducción: se dan los valores, no la diferencia relativa
                    P("   %-20s reproducción %.4f %%   esta %.4f %%" % (LABEL[m], st.mean(base[h][m + "_mean"] for h in hs),
                                                                       st.mean(cur[h][m + "_mean"] for h in hs)))
                    continue
                d = [100 * (cur[h][m + "_mean"] / base[h][m + "_mean"] - 1) for h in hs if base[h][m + "_mean"]]
                if d:
                    P("   %-20s %+7.1f %%  [%+.1f, %+.1f]" % (LABEL[m], st.median(d), min(d), max(d)))
            for extra, lab in (("cycles_dom0", "ciclos con acción 0 dominante (de 28)"), ("act_max", "máx. acciones distintas por ciclo"),
                               ("argmin_min", "coincidencia mín. con argmin (%)"), ("argmin_max", "coincidencia máx. con argmin (%)"),
                               ("noaplic_med", "pares no aplicados al instalar (mediana)")):
                b = [base[h][extra + "_mean"] for h in hs]
                c = [cur[h][extra + "_mean"] for h in hs]
                P("   %-42s reproducción %6.1f   esta %6.1f" % (lab, st.mean(b), st.mean(c)))
    P("\n== Acciones, instalación y pérdida por corrida (solo OK)")
    P("corrida                             configuración                 acciones  acción 0 dominante  argmin    no aplic. mín/med/máx  pérdida>0")
    for r in ok:
        P("%-34s  %-28s  %s-%s      %2s de 28            %s-%s %%   %s/%s/%s      %s" % (
            r["run"], r["config"][:28], r.get("act_min"), r.get("act_max"), r.get("cycles_dom0"), r.get("argmin_min"),
            r.get("argmin_max"), r.get("noaplic_min"), r.get("noaplic_med"), r.get("noaplic_max"), r.get("loss_vals")))
    with open(os.path.join(a.out, "per_hour.csv"), "w", newline="") as f:
        if hrows:
            w = csv.DictWriter(f, fieldnames=list(hrows[0].keys()))
            w.writeheader()
            w.writerows(hrows)
    open(os.path.join(a.out, "report.txt"), "w").write("\n".join(rep) + "\n")
    print("\n".join(rep))


if __name__ == "__main__":
    main()
