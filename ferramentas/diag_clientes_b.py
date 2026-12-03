#!/usr/bin/env python3
"""Diagnóstico de solo lectura de los clientes de iperf3 en corridas del escenario B (22 de noviembre de 2026).

Para cada corrida dice:
  - cuántos flujos pedía la matriz (líneas "iperf3 -c" en Clients/*.sh) y cuántos JSON de cliente hay;
  - cuáles no están completos y por qué (vacío, JSON cortado, campo "error", sin end.sum), con el par,
    la tasa pedida y el texto del error;
  - cuándo terminó cada cliente, medido por la fecha de modificación de su JSON contra "client_01 launched"
    (iperf3 con -J escribe el JSON al terminar);
  - cuánto tarda en arrancar cada prueba (start.timestamp contra el lanzamiento);
  - cuántos servidores se quedaron sin cliente (JSON de servidor vacío).
No modifica nada. Uso:
  python3 diag_clientes_b.py ~/masters/drsir/experiments 'c1_*B_r1_*' > ~/masters/drsir/experiments/diag_c1_B.txt
"""
import glob, json, os, re, statistics, sys

base = os.path.expanduser(sys.argv[1]) if len(sys.argv) > 1 else os.path.expanduser("~/masters/drsir/experiments")
patron = sys.argv[2] if len(sys.argv) > 2 else "c1_*B_r1_*"
RX_CLI = re.compile(r"iperf3 -c (\S+) -p (\d+) .*?-b (\S+) .*?--logfile (\S+)")


def t_lanzamiento(run):
    try:
        for linea in open(os.path.join(run, "logs", "events.tsv"), encoding="utf-8", errors="replace"):
            p = linea.rstrip("\n").split("\t")
            if len(p) >= 3 and p[2].strip() == "client_01 launched":
                return float(p[0])
    except OSError:
        pass
    return None


def espera(run):
    try:
        for linea in open(os.path.join(run, "logs", "events.tsv"), encoding="utf-8", errors="replace"):
            m = re.search(r"terminados, ([\d.]+) s", linea)
            if m:
                return float(m.group(1))
    except OSError:
        pass
    return None


def tasa_kbit(s):
    m = re.match(r"([\d.]+)([kKmMgG]?)", s)
    if not m:
        return 0.0
    return float(m.group(1)) * {"": 1e-3, "k": 1, "K": 1, "m": 1e3, "M": 1e3, "g": 1e6, "G": 1e6}[m.group(2)]


def clasifica(ruta):
    try:
        tam = os.path.getsize(ruta)
    except OSError:
        return "no existe", "", None, None
    if tam == 0:
        return "vacío", "", tam, None
    try:
        d = json.load(open(ruta, encoding="utf-8", errors="replace"))
    except Exception:
        return "JSON cortado", "", tam, None
    inicio = (d.get("start", {}).get("timestamp", {}) or {}).get("timesecs")
    if d.get("error"):
        return "error", str(d["error"])[:90], tam, inicio
    if "sum" not in d.get("end", {}):
        return "sin end.sum", "", tam, inicio
    return "ok", "", tam, inicio


runs = sorted(r for r in glob.glob(os.path.join(base, "*" + patron)) if os.path.isdir(r))
if not runs:
    sys.exit("No encontré corridas con el patrón %s en %s" % (patron, base))
print("Diagnóstico de clientes de iperf3, %d corridas (%s)" % (len(runs), patron))
print("columnas: corrida | flujos pedidos | JSON | incompletos | demanda perdida (kbit/s) | fin de clientes ok: mediana / máx (s) | "
      "terminan después de 290 s | arrancan > 1 s después de su lugar en el script | servidores sin cliente | espera registrada (s)")
resumen = {}
for run in runs:
    nombre = os.path.basename(run)
    t0 = t_lanzamiento(run)
    flujos = []
    for sh in sorted(glob.glob(os.path.join(run, "mininet", "traffic", "*", "Clients", "*.sh"))):
        lugar = 0.0  # segundos de "sleep" del script antes de esta línea: cuándo debía arrancar el cliente
        for linea in open(sh, encoding="utf-8", errors="replace"):
            ms = re.match(r"\s*sleep\s+([\d.]+)", linea)
            if ms:
                lugar += float(ms.group(1))
            m = RX_CLI.search(linea)
            if m:
                log = m.group(4)
                rel = log.split("clientOutputs/", 1)[-1]
                flujos.append((os.path.join(run, "mininet", "clientOutputs", rel), os.path.basename(log), tasa_kbit(m.group(3)), lugar))
    jsons = glob.glob(os.path.join(run, "mininet", "clientOutputs", "*", "*", "*.json"))
    malos, fines, tardes, arranques = [], [], 0, []
    perdida = 0.0
    for ruta, nom, kb, lugar in flujos:
        clase, err, tam, inicio = clasifica(ruta)
        mt = os.path.getmtime(ruta) if os.path.exists(ruta) else None
        fin = (mt - t0) if (mt is not None and t0 is not None) else None
        if inicio is not None and t0 is not None:
            arranques.append(inicio - t0 - lugar)  # start.timestamp tiene resolución de 1 s
        if clase == "ok":
            if fin is not None:
                fines.append(fin)
                if fin > 290:
                    tardes += 1
        else:
            perdida += kb
            malos.append((nom, kb, clase, err, tam, fin, (inicio - t0 - lugar) if (inicio and t0) else None, lugar))
    srv_vacios = sum(1 for s in glob.glob(os.path.join(run, "mininet", "serverOutputs", "*", "*", "*.json")) if os.path.getsize(s) == 0)
    med = statistics.median(fines) if fines else float("nan")
    mx = max(fines) if fines else float("nan")
    tarde_arr = sum(1 for a in arranques if a > 1.0)
    max_arr = max(arranques) if arranques else float("nan")
    esp = espera(run)
    print("%s | %d | %d | %d | %.0f | %.1f / %.1f | %d | %d (máx %.0f s) | %d | %s" % (
        nombre, len(flujos), len(jsons), len(malos), perdida, med, mx, tardes, tarde_arr, max_arr, srv_vacios,
        "%.1f" % esp if esp is not None else "-"))
    for nom, kb, clase, err, tam, fin, arr, lugar in malos:
        print("    incompleto: %-28s %8.1f kbit/s  %-12s tamaño=%s  lugar=%.1f s  archivo tocado=%s s  retraso de arranque=%s  %s" % (
            nom, kb, clase, tam, lugar, "%.1f" % fin if fin is not None else "-", "%.0f" % arr if arr is not None else "-", err))
    resumen[nombre] = (len(malos), [m[0] for m in malos])
    totales = resumen.setdefault("__totales__", {"corridas": 0, "con_incompletos": 0, "incompletos": 0, "clases": {},
                                                 "perdida": 0.0, "demanda": 0.0, "max_fin_ok": 0.0})
    totales["corridas"] += 1
    totales["con_incompletos"] += 1 if malos else 0
    totales["incompletos"] += len(malos)
    for m in malos:
        totales["clases"][m[2]] = totales["clases"].get(m[2], 0) + 1
    totales["perdida"] += perdida
    totales["demanda"] += sum(f[2] for f in flujos)
    if not malos and fines:
        totales["max_fin_ok"] = max(totales["max_fin_ok"], mx)

tot = resumen.pop("__totales__")
print()
print("Totales: %d corridas, %d con clientes incompletos, %d clientes incompletos (%s); demanda perdida %.0f kbit/s de %.0f (%.2f %%)."
      % (tot["corridas"], tot["con_incompletos"], tot["incompletos"],
         ", ".join("%s %d" % kv for kv in sorted(tot["clases"].items())) or "ninguno",
         tot["perdida"], tot["demanda"], 100 * tot["perdida"] / tot["demanda"] if tot["demanda"] else 0))
print("En las corridas sin incompletos, el último cliente terminó a los %.1f s del lanzamiento." % tot["max_fin_ok"])

# Pares que fallan en más de una corrida (¿algo sistemático por par?)
cuenta = {}
for nombre, (n, lista) in resumen.items():
    for nom in lista:
        cuenta.setdefault(nom, []).append(nombre)
rep = {k: v for k, v in cuenta.items() if len(v) > 1}
print()
print("Pares incompletos en más de una corrida: %d" % len(rep))
for k, v in sorted(rep.items(), key=lambda kv: -len(kv[1])):
    print("    %s: %d corridas (%s)" % (k, len(v), ", ".join(x.split("_c1_")[-1] if "_c1_" in x else x for x in v)))
