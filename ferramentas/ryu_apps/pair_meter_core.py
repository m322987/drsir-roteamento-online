"""Núcleo de la medición por par (T55, DD77), sin Ryu: lo usa pair_meter.py y lo prueban las pruebas sin emulador.

La regla (DD77, con el ajuste del 23 nov):
- Cada switch i responde con las reglas cuyo ipv4_src es la IP de su host (10.0.0.i). Todo el tráfico de h_i entra
  por el switch i, así que el contador de bytes de la regla (h_i -> h_j) en ese switch cuenta todo el par (i, j),
  vaya por el camino que vaya.
- La tasa es 8·Δbytes / Δt entre dos respuestas de ese mismo switch, con la hora de llegada de cada respuesta según
  el reloj del controlador. No se usa la duración de la regla: según OpenFlow 1.3, un OFPFC_ADD con la misma
  coincidencia y prioridad reemplaza la regla, la duración vuelve a 0 y los contadores se copian (salvo con
  OFPFF_RESET_COUNTS). DRSIR reinstala cada regla en cada vuelta, así que bytes/duración sobrestimaría la tasa.
- Si los bytes bajan, el contador se reinició: la muestra se descarta (el par queda sin tasa en esa ronda) y la
  siguiente se mide desde el reinicio.
- La primera muestra de una regla no tiene tasa: el par cuenta como sin demanda medida (va por el camino por
  capacidad, DD88).
Solo biblioteca estándar (corre en el entorno drsir-ryu, con la versión de Python que tenga).
"""
import csv
import json
import os

HOST_PREFIX = "10.0.0."
NOTE_FIRST, NOTE_OK, NOTE_RESET, NOTE_NO_TIME = "primera", "ok", "reinicio", "sin_tiempo"
COUNTER_FIELDS = ["ronda", "dpid", "src", "dst", "bytes", "paquetes", "duracion_s", "t_llegada", "tasa_bps", "nota"]


def host_ip(node):
    return HOST_PREFIX + str(int(node))


def ip_node(ip):
    """'10.0.0.7' -> 7; None si no es la IP de un host de la red."""
    if not isinstance(ip, str) or not ip.startswith(HOST_PREFIX):
        return None
    tail = ip[len(HOST_PREFIX):]
    return int(tail) if tail.isdigit() else None


def pair_key(s, d):
    return "%d-%d" % (s, d)


class RateTracker(object):
    """La última muestra (bytes, hora de llegada) de cada regla (src, dst) del switch de origen."""

    def __init__(self):
        self.last = {}

    def update(self, src, dst, nbytes, t):
        """Devuelve (tasa en bit/s o None, nota)."""
        key = (src, dst)
        prev = self.last.get(key)
        self.last[key] = (nbytes, t)
        if prev is None:
            return None, NOTE_FIRST
        pb, pt = prev
        if nbytes < pb:
            return None, NOTE_RESET
        if t <= pt:
            return None, NOTE_NO_TIME
        return 8.0 * (nbytes - pb) / (t - pt), NOTE_OK


class Round(object):
    """Una ronda: el pedido a todos los switches registrados y las respuestas que llegan (puede haber varias partes)."""

    def __init__(self, number, t_request, dpids):
        self.number = number
        self.t_request = t_request
        self.expected = set(dpids)
        self.done = {}        # dpid -> hora de llegada de la última parte
        self.rates = {}       # (src, dst) -> bit/s
        self.notes = {}       # (src, dst) -> nota
        self.rows = []        # filas para counters.csv

    def complete(self):
        return self.expected.issubset(self.done)

    def add_entry(self, tracker, dpid, entry, t):
        """entry: dict con ipv4_src, ipv4_dst, byte_count, packet_count, duration_s. Se ignora lo que no sea una
        regla del host del switch (src == dpid) hacia otro host."""
        src, dst = ip_node(entry.get("ipv4_src")), ip_node(entry.get("ipv4_dst"))
        if src is None or dst is None or src != dpid or src == dst:
            return False
        rate, note = tracker.update(src, dst, int(entry["byte_count"]), t)
        self.notes[(src, dst)] = note
        if rate is not None:
            self.rates[(src, dst)] = rate
        self.rows.append([self.number, dpid, src, dst, int(entry["byte_count"]), int(entry.get("packet_count", 0)),
                          "%.3f" % float(entry.get("duration_s", 0.0)), "%.6f" % t,
                          "" if rate is None else "%.1f" % rate, note])
        return True

    def mark_done(self, dpid, t):
        self.done[dpid] = t

    def payload(self, t_written):
        counts = {}
        for n in self.notes.values():
            counts[n] = counts.get(n, 0) + 1
        return {"ronda": self.number, "t_pedido": round(self.t_request, 6), "t_escrito": round(t_written, 6),
                "switches_pedidos": len(self.expected), "switches_respondieron": len(set(self.done) & self.expected),
                "llegadas": {str(k): round(v, 6) for k, v in sorted(self.done.items())},
                "tasas_bps": {pair_key(s, d): round(r, 1) for (s, d), r in sorted(self.rates.items())},
                "sin_tasa": sorted(pair_key(s, d) for (s, d), n in self.notes.items() if n != NOTE_OK),
                "notas": counts}


def atomic_write_json(path, obj):
    """Escribe y renombra: quien lee (policy_runner, el análisis) nunca ve un archivo a medias."""
    tmp = path + ".tmp"
    with open(tmp, "w") as fh:
        json.dump(obj, fh, sort_keys=True)
    os.replace(tmp, path)


class Writer(object):
    """Los archivos de la medición en RUN_DIR/measure: demand.json (la última ronda, con intercambio atómico),
    rounds.jsonl (todas las rondas) y counters.csv (cada regla en cada ronda, para ver qué hace OVS)."""

    def __init__(self, run_dir):
        self.dir = os.path.join(run_dir, "measure")
        if not os.path.isdir(self.dir):
            os.makedirs(self.dir)
        self.counters = os.path.join(self.dir, "counters.csv")
        if not os.path.exists(self.counters):
            with open(self.counters, "w") as fh:
                csv.writer(fh).writerow(COUNTER_FIELDS)

    def write_round(self, rnd, t_written):
        p = rnd.payload(t_written)
        with open(self.counters, "a") as fh:
            csv.writer(fh).writerows(rnd.rows)
        with open(os.path.join(self.dir, "rounds.jsonl"), "a") as fh:
            fh.write(json.dumps(p, sort_keys=True) + "\n")
        atomic_write_json(os.path.join(self.dir, "demand.json"), p)
        return p

    def write_json(self, name, obj):
        atomic_write_json(os.path.join(self.dir, name), obj)


def summary_line(p):
    tot = sum(p["tasas_bps"].values()) / 1e6
    return "[MEASURE] ronda %d: %d de %d switches; %d pares con tasa (%.3f Mbit/s); sin tasa %d %s" % (
        p["ronda"], p["switches_respondieron"], p["switches_pedidos"], len(p["tasas_bps"]), tot, len(p["sin_tasa"]),
        json.dumps(p["notas"], sort_keys=True))
