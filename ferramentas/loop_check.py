"""La prueba del lazo del sistema propio (compuerta B, DD80; fase 3, T56). Solo lee la corrida.

Uso (desde ~/masters/drsir/tools, en el entorno drsir-rl):
  python3 -I loop_check.py <carpeta de la corrida> [--tm <geant23_tm_from_iperf3.csv>] [--flowsim <carpeta>]

Las partes de DD80, y lo esperado (escrito antes de la primera corrida con POLICY=online):
1. Decisión e instalación. (a) La réplica fuera de línea: el controlador de flowsim, con las demandas medidas
   registradas en el mismo orden, da en cada ciclo el mismo enrutamiento que registró online_runner.py (esperado:
   todos los ciclos idénticos). (b) Lo instalado: los caminos que instaló el controlador (installed/, con
   INSTALL_NOW=1), en la ronda siguiente de cada ciclo, frente a esa réplica (esperado: 100 % de los pares). (c) La
   primera instalación es el camino por capacidad (DD88). Además, las demoras del lazo: de pedir la medición a
   tenerla escrita, de ahí a decidir, y de decidir a instalar (esperado, en total, ~1–2 s; DD91).
2. Medición: la hace measure_check.py (aquí se copia su resultado si ya corrió).
3. Todo el lazo, solo en B: desde el tercer ciclo, lo instalado frente a la voraz con información perfecta (el
   oráculo: la regla base con la tasa de la matriz por 1502/1460, que es lo que cuenta el switch). Esperado: ≥ 95 %
   de los pares con demanda iguales, con las diferencias explicadas por la diferencia entre lo medido y la matriz.
4. Si la corrida tiene flows/ (FLOW_DUMP), los caminos de 20 pares reconstruidos desde las tablas de flujos de OVS,
   frente a lo instalado en ese momento (esperado: 20 de 20).
"""
import argparse
import collections
import glob
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import common  # noqa: E402

DEFAULT_TM = os.path.expanduser("~/masters/drsir/data/geant23_tm/geant23_tm_from_iperf3.csv")
FRAME = 1502.0 / 1460.0
N_RECON = 20


def key(sd):
    return "%d-%d" % sd


def unkey(k):
    s, d = k.split("-")
    return int(s), int(d)


def load_decisions(run):
    out = []
    for f in sorted(glob.glob(os.path.join(run, "online", "decisions", "*.json"))):
        r = json.load(open(f))
        r["medidos"] = {unkey(k): v for k, v in r["medidos"].items()}
        r["enrutamiento"] = {unkey(k): v for k, v in r["enrutamiento"].items()}
        out.append(r)
    return out


def load_installs(run):
    out = [json.load(open(f)) for f in sorted(glob.glob(os.path.join(run, "installed", "*.json")))]
    for r in out:
        r["caminos"] = {unkey(k): v for k, v in r["caminos"].items()}
    return out


def installed_at(installs, t):
    """La última instalación terminada antes de t (None si no hay)."""
    best = None
    for r in installs:
        if r["t_fin"] <= t and (best is None or r["t_fin"] > best["t_fin"]):
            best = r
    return best


def run_settings(run):
    """Política, modelo, umbral y castigo de la corrida, de run_info.txt y del registro del agente."""
    info = open(os.path.join(run, "run_info.txt")).read()
    pol = re.search(r"política:\s+(\S+)", info).group(1)
    model = re.search(r"modelo:\s+(\S+)", info)
    st = re.search(r"estabilidad:\s+([0-9.eE+-]+)", info)
    hop = re.search(r"castigo por saltos:\s+([0-9.eE+-]+)", info)
    scen_b = re.search(r"escenario:\s+B", info) is not None
    scale = float(re.search(r"escala:\s+([0-9.]+)", info).group(1))
    skip = re.search(r"primera ventana:\s+no se decide", info) is not None      # v2.13, T81
    return {"policy": pol, "model": model.group(1) if model else None, "stability": float(st.group(1)) if st else 0.01,
            "hop": float(hop.group(1)) if hop else 0.01, "B": scen_b, "scale": scale, "skip_first": skip}


def parse_flows(path):
    """{(nw_src, nw_dst): puerto de salida} de un volcado de ovs-ofctl dump-flows (con --no-names)."""
    rules = {}
    for line in open(path):
        m = re.search(r"nw_src=(\d+\.\d+\.\d+\.(\d+)),nw_dst=(\d+\.\d+\.\d+\.(\d+)).*actions=output:(\d+)", line)
        if m:
            rules[(int(m.group(2)), int(m.group(4)))] = int(m.group(5))
    return rules


def reconstruct(tables, ports, s, d, host_port=1, max_hops=30):
    """El camino de s a d siguiendo las reglas (nw_src = h_s, nw_dst = h_d) switch por switch."""
    nxt = {(u, pu): v for (u, v), (pu, _) in ports.items()}
    path, u = [s], s
    for _ in range(max_hops):
        out = tables.get(u, {}).get((s, d))
        if out is None:
            return path + ["?"]
        if out == host_port and u == d:
            return path
        v = nxt.get((u, out))
        if v is None:
            return path + ["?"]
        path.append(v)
        u = v
    return path + ["..."]


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("run")
    ap.add_argument("--tm", default=DEFAULT_TM)
    ap.add_argument("--flowsim", default=os.path.expanduser(os.environ.get("FLOWSIM_DIR", "~/masters/drsir/flowsim")))
    ap.add_argument("--sdn", default=os.path.expanduser("~/masters/drsir/repo/SDNapps_proac"))
    a = ap.parse_args()
    sys.path.insert(0, a.flowsim)
    from flowsim import controller as K
    from flowsim.net import Network

    run = a.run.rstrip("/")
    out = []
    P = out.append
    cfg = run_settings(run)
    if cfg["policy"] not in ("online", "ipa"):
        sys.exit("%s no es una corrida del sistema propio (política %s)" % (run, cfg["policy"]))
    net = Network(a.sdn)
    dec = load_decisions(run)
    ins = load_installs(run)
    P("Prueba del lazo de %s: %s, %s, umbral %g, castigo %g%s" % (os.path.basename(run), cfg["policy"],
                                                               "B" if cfg["B"] else "A", cfg["stability"], cfg["hop"],
                                                               "; la primera ventana con tráfico no decide (T81)"
                                                               if cfg["skip_first"] else ""))
    pol = K.ADV if cfg["policy"] == "ipa" else K.BASE
    ctl = K.Controller(net, pol, model=cfg["model"], hop_penalty=cfg["hop"], stability=cfg["stability"])
    replay = []
    same_cycles = 0
    prev = False
    for r in dec:
        m = r["medidos"]
        skip = cfg["skip_first"] and bool(m) and not prev         # la misma regla de online_runner.py (T81)
        prev = bool(m)
        if skip:
            ctl.hist = ([{sd: v for sd, v in m.items() if v > 0}] + ctl.hist)[:K.HIST_N]
            rt = ctl.installed
        else:
            rt, _ = ctl.cycle(m)
        replay.append(dict(rt))
        same_cycles += int(rt == r["enrutamiento"] and skip == ("ventana" in r))
    P("1a. Réplica fuera de línea: %d de %d ciclos idénticos a lo registrado" % (same_cycles, len(dec)))
    held = sum(1 for r in dec if not r["cambia"] and r["pares_distintos"] > 0)
    P("    Cambios: %d; frenados por el umbral de estabilidad (decisión distinta, mejora menor que %g): %d" % (
        sum(1 for r in dec if r["cambia"]), cfg["stability"], held))
    if not ins:
        P("1b. Sin registro de instalación (installed/): la corrida no tenía INSTALL_NOW=1")
    else:
        tot = eq = full = n = 0
        for k, r in enumerate(dec[:-1]):
            t_check = dec[k + 1]["t_ronda"]
            got = installed_at(ins, t_check)
            if got is None:
                continue
            n += 1
            same = sum(1 for sd, p in replay[k].items() if got["caminos"].get(sd) == p)
            tot += len(replay[k])
            eq += same
            full += int(same == len(replay[k]))
        P("1b. Lo instalado en la ronda siguiente frente a la réplica: %d de %d ciclos completos; %.2f %% de los pares"
          % (full, n, 100.0 * eq / max(1, tot)))
        cap = K.capacity_routing(net)
        P("1c. Primera instalación = camino por capacidad: %s" % ("SÍ" if ins[0]["caminos"] == cap else "NO"))
        rounds = {}
        for line in open(os.path.join(run, "measure", "rounds.jsonl")):
            p = json.loads(line)
            rounds[p["ronda"]] = p
        lat = collections.defaultdict(list)
        for r in dec:
            if not r["cambia"]:
                continue
            after = [i for i in ins if r["t_ronda"] <= i["t_archivo"] <= r["t_fin"] + 1e-3]   # instaló este archivo
            if not after or r["ronda"] not in rounds:
                continue
            i = min(after, key=lambda x: x["t_inicio"])
            rd = rounds[r["ronda"]]
            lat["medir"].append(rd["t_escrito"] - rd["t_pedido"])
            lat["decidir"].append(r["t_fin"] - rd["t_escrito"])
            lat["instalar"].append(i["t_fin"] - r["t_fin"])
            lat["total"].append(i["t_fin"] - rd["t_pedido"])
        if lat:
            med = lambda xs: sorted(xs)[len(xs) // 2]
            P("    Demoras del lazo en los %d cambios (mediana / máx., s): pedir → medición escrita %.3f / %.3f; → "
              "decidido %.3f / %.3f; → instalado %.3f / %.3f; total %.3f / %.3f" % (
                  len(lat["total"]), med(lat["medir"]), max(lat["medir"]), med(lat["decidir"]), max(lat["decidir"]),
                  med(lat["instalar"]), max(lat["instalar"]), med(lat["total"]), max(lat["total"])))
    mc = os.path.join(run, "measure", "measure_check.txt")
    if not cfg["B"]:
        P("2. Medición: la parte 2 es solo en B (DD80); measure_check.py da en A lo medido frente a lo enviado")
    else:
        P("2. Medición: %s" % ([x.strip() for x in open(mc) if "Compuerta B, parte 2" in x] or ["(correr measure_check.py)"])[0]
          if os.path.exists(mc) else "2. Medición: (correr measure_check.py)")
    if cfg["B"]:
        if not os.path.exists(a.tm):
            P("3. (falta la tabla de la matriz: --tm)")
        else:
            req = common.tm_rates(a.tm, common.matrix_of(run))
            true = {sd: v * cfg["scale"] * FRAME for sd, v in req.items() if v > 0}
            orc, _ = K.Controller(net, K.BASE, hop_penalty=cfg["hop"]).decide(true)
            vals, diffs = [], collections.Counter()
            for k, r in enumerate(dec):
                if k < 2 or not ins:
                    continue
                got = installed_at(ins, r["t_fin"] + 5.0)
                if got is None:
                    continue
                same = [sd for sd in true if got["caminos"].get(sd) == orc[sd]]
                vals.append(100.0 * len(same) / len(true))
                diffs.update(sd for sd in true if got["caminos"].get(sd) != orc[sd])
            if vals:
                P("3. Todo el lazo (B, desde el tercer ciclo): pares con demanda iguales a la voraz con información perfecta: mín %.1f %%,"
                  " mediana %.1f %% (%d ciclos). Compuerta B, parte 3 (≥ 95 %%): %s" % (
                      min(vals), sorted(vals)[len(vals) // 2], len(vals), "SÍ" if min(vals) >= 95.0 else "NO"))
                last = dec[-1]["medidos"]
                for sd, c in diffs.most_common(8):
                    ratio = ("medido / matriz en el último ciclo %.3f" % (last[sd] / true[sd] * FRAME) if sd in last
                             else "sin tasa en el último ciclo")
                    P("    distinto en %d ciclos: %s (la matriz pide %.3f kbit/s); %s" % (
                        c, key(sd), true[sd] / FRAME / 1e3, ratio))
            else:
                P("3. Todo el lazo: sin instalaciones registradas para comparar")
    else:
        P("3. Todo el lazo: solo en B (DD80)")
    fl = sorted(glob.glob(os.path.join(run, "flows", "s*.txt")))
    lp = os.path.join(run, "measure", "link_to_port.json")
    if fl and os.path.exists(lp) and ins:
        tables = {int(re.search(r"s(\d+)\.txt$", f).group(1)): parse_flows(f) for f in fl}
        ports = {unkey(k): tuple(v) for k, v in json.load(open(lp)).items()}
        t_dump = min(os.path.getmtime(f) for f in fl)
        got = installed_at(ins, t_dump)
        pairs = sorted(got["caminos"])[::max(1, len(got["caminos"]) // N_RECON)][:N_RECON]
        ok = 0
        for sd in pairs:
            rec = reconstruct(tables, ports, sd[0], sd[1])
            if rec == got["caminos"][sd]:
                ok += 1
            else:
                P("    %s: tablas %s; instalado %s" % (key(sd), rec, got["caminos"][sd]))
        P("4. Caminos reconstruidos desde las tablas de flujos (%d switches): %d de %d iguales a lo instalado" % (
            len(tables), ok, len(pairs)))
    else:
        P("4. Sin tablas de flujos (FLOW_DUMP) o sin link_to_port.json")
    text = "\n".join(out)
    print(text)
    with open(os.path.join(run, "online", "loop_check.txt"), "w") as fh:
        fh.write(text + "\n")


if __name__ == "__main__":
    main()
