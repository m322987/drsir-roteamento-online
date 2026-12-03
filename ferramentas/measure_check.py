"""La medición por par de una corrida (v2.7, T55; parte 2 de la compuerta B, DD80). Solo lee la corrida.

Uso (desde ~/masters/drsir/tools, en el entorno drsir-rl o con python3 del sistema; solo biblioteca estándar):
  python3 -I measure_check.py <carpeta de la corrida> [--tm <geant23_tm_from_iperf3.csv>]

Lo que reporta (y lo esperado, escrito antes de la primera corrida con MEASURE=1):
1. Rondas: cuántas, cada cuánto (esperado: ~10 s), cuántos switches responden (esperado: 23) y cuánto tardan las
   respuestas desde el pedido (esperado: decenas de ms).
2. Qué hace OVS 3.3.9 con los contadores al reinstalar una regla (DD77). Esperado [Inf, OpenFlow 1.3 sin
   OFPFF_RESET_COUNTS]: DRSIR reinstala cada regla en cada vuelta; la duración vuelve a empezar en cada
   reinstalación y los bytes se conservan (0 reinicios de bytes). Si los bytes vuelven a 0, hay que pasar al
   respaldo de DD77.
3. Lo medido frente a lo que mandaron los clientes de iperf3, por par y por ventana, solo en ventanas en que el
   flujo del par estuvo activo de punta a punta (±1 s, porque iperf3 da la hora de inicio en segundos enteros).
   Esperado: mediana ~1,03, porque el switch cuenta la trama entera (1502 bytes) e iperf3 la carga útil (1460).
4. En B, desde la tercera ronda: lo medido frente a la tasa pedida de la matriz (la tabla de Daniela, escalada).
   Es la parte 2 de la compuerta B: entre 0,95 y 1,10 (DD80). Esperado: mediana ~1,03 y casi todos los pares
   dentro de la banda.
5. (v2.9, DD98) Reglas de entrada que se pierden: faltan en las últimas rondas y no se ven desde hace al menos
   25 s. Las reglas de DRSIR vencen tras 270 s sin paquetes (idle_timeout); en DRSIR vuelven con la reinstalación
   de la vuelta siguiente, y con INSTALL_NOW, con el repaso de own_install.py. Esperado: 0. En las corridas f3b
   del 25 nov, sin el repaso, se perdieron 60 en B (entre ellas, los 41 sentidos de vuelta sin tráfico, cuyos
   clientes de iperf3 quedaron colgados) y 12 en A.
"""
import argparse
import collections
import csv
import json
import os
import re
import statistics as st
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import common  # noqa: E402

DEFAULT_TM = os.path.expanduser("~/masters/drsir/data/geant23_tm/geant23_tm_from_iperf3.csv")
BAND = (0.95, 1.10)


def q(xs, p):
    xs = sorted(xs)
    if not xs:
        return float("nan")
    k = (len(xs) - 1) * p
    i = int(k)
    return xs[i] if i + 1 >= len(xs) else xs[i] + (xs[i + 1] - xs[i]) * (k - i)


def dist(xs):
    if not xs:
        return "sin datos"
    inb = sum(1 for x in xs if BAND[0] <= x <= BAND[1])
    return "n %d; mediana %.4f; p10 %.4f; p90 %.4f; mín %.4f; máx %.4f; dentro de [%.2f, %.2f]: %.1f %%" % (
        len(xs), q(xs, 0.5), q(xs, 0.1), q(xs, 0.9), min(xs), max(xs), BAND[0], BAND[1], 100.0 * inb / len(xs))


def load_rounds(run):
    path = os.path.join(run, "measure", "rounds.jsonl")
    return [json.loads(x) for x in open(path)] if os.path.exists(path) else []


def load_counters(run):
    return list(csv.DictReader(open(os.path.join(run, "measure", "counters.csv"))))


def ovs_behavior(rows):
    """Por regla, entre rondas seguidas: ¿volvió a empezar la duración? ¿bajaron los bytes?"""
    by = collections.defaultdict(list)
    for r in rows:
        by[(r["dpid"], r["src"], r["dst"])].append(r)
    reinst = kept = zeroed = dec = steps = 0
    for seq in by.values():
        seq.sort(key=lambda r: int(r["ronda"]))
        for a, b in zip(seq, seq[1:]):
            steps += 1
            ta, tb = float(a["t_llegada"]), float(b["t_llegada"])
            da, db = float(a["duracion_s"]), float(b["duracion_s"])
            ba, bb = int(a["bytes"]), int(b["bytes"])
            if bb < ba:
                dec += 1
            if db < da + (tb - ta) - 1.0:   # la duración creció bastante menos que el tiempo: se reinstaló
                reinst += 1
                if bb >= ba:
                    kept += 1
                else:
                    zeroed += 1
    return {"reglas": len(by), "pasos": steps, "reinstalaciones": reinst, "bytes_conservados": kept,
            "bytes_reiniciados": zeroed, "bytes_que_bajan": dec}


def lost_rules(rows, gap_s=25.0):
    """Reglas de entrada (una por par, en el switch de origen) que dejaron de aparecer y no volvieron: las que no se
    ven desde hace al menos gap_s segundos antes de la última ronda. Una regla que vence y vuelve con la
    reinstalación siguiente falta a lo sumo una o dos rondas (~20 s). Devuelve [(origen, destino, hora vista)]."""
    seen, t_end = {}, 0.0
    for r in rows:
        k, t = (int(r["src"]), int(r["dst"])), float(r["t_llegada"])
        seen[k] = max(seen.get(k, 0.0), t)
        t_end = max(t_end, t)
    return sorted((s, d, t) for (s, d), t in seen.items() if t_end - t >= gap_s)


def sent_bits(flows_by_pair, s, d, a, b):
    """Bits que mandaron los clientes del par (s, d) en [a, b], con las tasas por intervalo de iperf3."""
    tot = 0.0
    for t0, ivs in flows_by_pair.get((s, d), []):
        for x, y, bps in ivs:
            lo, hi = max(a, t0 + x), min(b, t0 + y)
            if hi > lo:
                tot += bps * (hi - lo)
    return tot


def covered(flows_by_pair, s, d, a, b, slack=1.0):
    """¿Hubo un flujo del par activo en todo [a - slack, b + slack]?"""
    for t0, ivs in flows_by_pair.get((s, d), []):
        if ivs and t0 + ivs[0][0] <= a - slack and t0 + ivs[-1][1] >= b + slack:
            return True
    return False


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("run")
    ap.add_argument("--tm", default=DEFAULT_TM)
    a = ap.parse_args()
    run = a.run.rstrip("/")
    out = []
    P = out.append
    rounds = load_rounds(run)
    if not rounds:
        sys.exit("%s no tiene measure/rounds.jsonl: ¿la corrida tenía MEASURE=1?" % run)
    info = open(os.path.join(run, "run_info.txt")).read()
    scen_b = re.search(r"escenario:\s+B", info) is not None
    m = re.search(r"escala:\s+([0-9.]+)", info)
    scale = float(m.group(1)) if m else 1.0
    P("Medición por par de %s (escenario %s, escala %g)" % (os.path.basename(run), "B" if scen_b else "A", scale))

    # 1. rondas
    tp = [r["t_pedido"] for r in rounds]
    gaps = [y - x for x, y in zip(tp, tp[1:])]
    lat = [t - r["t_pedido"] for r in rounds for t in r["llegadas"].values()]
    P("1. Rondas: %d; período mediano %.2f s (mín %.2f, máx %.2f); switches que responden por ronda: mediana %d, mín %d;"
      " respuesta desde el pedido: mediana %.1f ms, máx %.1f ms" % (
          len(rounds), q(gaps, 0.5), min(gaps or [0]), max(gaps or [0]),
          q([r["switches_respondieron"] for r in rounds], 0.5), min(r["switches_respondieron"] for r in rounds),
          1e3 * q(lat, 0.5), 1e3 * max(lat or [0])))
    notes = collections.Counter()
    for r in rounds:
        notes.update(r["notas"])
    P("   notas de las muestras: %s" % dict(sorted(notes.items())))

    # 2. OVS
    rows = load_counters(run)
    o = ovs_behavior(rows)
    P("2. OVS al reinstalar: %d reglas, %d pasos entre rondas; la duración volvió a empezar en %d; en esos, bytes "
      "conservados %d y reiniciados %d; bytes que bajan en total: %d" % (
          o["reglas"], o["pasos"], o["reinstalaciones"], o["bytes_conservados"], o["bytes_reiniciados"],
          o["bytes_que_bajan"]))
    if o["bytes_que_bajan"]:
        # v2.11: una regla que vence (idle_timeout, V85) y vuelve con la reinstalación siguiente empieza de cero; es
        # esperable y la medición descarta esa muestra. Solo se avisa si los bytes bajan sin reinstalación o si pasa
        # en más del 1 % de los pasos.
        if o["bytes_que_bajan"] == o["bytes_reiniciados"] and o["bytes_que_bajan"] <= 0.01 * max(1, o["pasos"]):
            P("   bytes que bajan: %d reglas que vencieron y volvieron a instalarse (V85); la medición descarta esa muestra"
              % o["bytes_que_bajan"])
        else:
            P("   ATENCIÓN: hubo bytes que bajan sin reinstalación o en más del 1 %% de los pasos; si son sistemáticos, "
              "la regla de DD77 pasa a su respaldo")
    lost = lost_rules(rows)

    # 3. lo medido frente a lo enviado
    flows = collections.defaultdict(list)
    for s, d, t0, ivs in common.client_flows(run):
        flows[(s, d)].append((t0, ivs))
    arrivals = collections.defaultdict(dict)   # dpid -> ronda -> llegada
    for r in rounds:
        for k, t in r["llegadas"].items():
            arrivals[int(k)][r["ronda"]] = t
    ratios, ratios_by_round = [], collections.defaultdict(list)
    for r in rounds:
        for key, bps in r["tasas_bps"].items():
            s, d = map(int, key.split("-"))
            prev = [k for k in arrivals[s] if k < r["ronda"]]
            if not prev or r["ronda"] not in arrivals[s]:
                continue
            ta, tb = arrivals[s][max(prev)], arrivals[s][r["ronda"]]
            if not covered(flows, s, d, ta, tb):
                continue
            sb = sent_bits(flows, s, d, ta, tb)
            if sb > 0:
                ratios.append(bps * (tb - ta) / sb)
                ratios_by_round[r["ronda"]].append(ratios[-1])
    P("3. Medido / enviado por iperf3, por par y ventana con el flujo activo de punta a punta: " + dist(ratios))

    # 4. en B, lo medido frente a la matriz
    if scen_b:
        if not os.path.exists(a.tm):
            P("4. (falta la tabla de la matriz: --tm)")
        else:
            req = common.tm_rates(a.tm, common.matrix_of(run))
            mr = []
            for r in rounds[2:]:
                for key, bps in r["tasas_bps"].items():
                    s, d = map(int, key.split("-"))
                    if req.get((s, d), 0) > 0 and bps > 0:
                        mr.append(bps / (req[(s, d)] * scale))
            n_req = sum(1 for v in req.values() if v > 0)
            P("4. B, desde la tercera ronda: medido / pedido por la matriz (%d pares con demanda): %s" % (n_req, dist(mr)))
            P("   Compuerta B, parte 2 (DD80): mediana dentro de [%.2f, %.2f]: %s" % (
                BAND[0], BAND[1], "SÍ" if mr and BAND[0] <= q(mr, 0.5) <= BAND[1] else "NO"))
    # 5. reglas que se pierden (DD98)
    P("5. Reglas de entrada que se pierden (faltan al final y no se ven desde hace 25 s o más): %d" % len(lost))
    if lost:
        t_end = max(float(r["t_llegada"]) for r in rows)
        P("   ATENCIÓN: una regla vencida no volvió; con INSTALL_NOW, ¿falta el repaso de own_install.py? (DD98): %s%s"
          % (", ".join("%d-%d (hace %.0f s)" % (s, d, t_end - t) for s, d, t in lost[:10]),
             "; y %d más" % (len(lost) - 10) if len(lost) > 10 else ""))
    text = "\n".join(out)
    print(text)
    with open(os.path.join(run, "measure", "measure_check.txt"), "w") as fh:
        fh.write(text + "\n")


if __name__ == "__main__":
    main()
