"""Demandas y semántica del tráfico (DD28).

- Las demandas son las tasas de iperf3 de cada par (tabla geant23_tm_from_iperf3.csv, columna
  iperf_rate_kbps = valor de la matriz / 100, DD29), multiplicadas por una escala.
- Escenario A (lanzador de Daniela, [Código] GeantTM_Original.py y geant23_mininet.py): los 23 scripts de
  clientes arrancan uno tras otro, separados por CLIENT_GAP s, en el orden de los hosts (1 a 23); cada
  script lanza los flujos de su host uno tras otro, en orden de destino, separados por INTRA_GAP s
  ([Salida] noche 1, 7256 flujos: el k-ésimo arranca a 0,03 + 0,402·k s del script), y cada flujo dura
  FLOW_DUR s. Medido en T14: 6 hosts a la vez.
- Escenario B: todos los flujos a la vez, durante b_duration s.
El tiempo se cuenta en segundos desde el lanzamiento del primer cliente.
"""
import csv

CLIENT_GAP = 6.0
INTRA_GAP = 0.402
FLOW_DUR = 30.0


def load_demands(tm_csv, matrix, scale=1.0):
    dem = {}
    with open(tm_csv) as fh:
        for r in csv.DictReader(fh):
            if r["matrix"] == matrix:
                dem[(int(r["src"]), int(r["dst"]))] = float(r["iperf_rate_kbps"]) * 1e3 * scale
    return dem


class Schedule:
    """Cuándo está activo cada flujo. launch: {host: segundo de arranque de su script}."""

    def __init__(self, demands, scenario="A", launch=None, flow_dur=FLOW_DUR, b_duration=180.0, start_delay=0.03,
                 intra_gap=INTRA_GAP):
        self.dem = demands
        self.scenario = scenario
        if scenario == "A":
            self.launch = launch or {h: CLIENT_GAP * (h - 1) for h in range(1, 24)}
            self.dur = flow_dur
        elif scenario == "B":
            self.launch = launch or {h: 0.0 for h in range(1, 24)}
            self.dur = b_duration
        else:
            raise ValueError("escenario %r" % scenario)
        self.start_delay = start_delay
        self.k = {}
        for h in range(1, 24):
            for i, sd in enumerate(sorted(x for x in demands if x[0] == h)):
                self.k[sd] = i
        self.intra_gap = intra_gap

    def window(self, sd):
        t0 = self.launch[sd[0]] + self.start_delay + self.intra_gap * self.k[sd]
        return t0, t0 + self.dur

    def active_mean(self, a, b):
        """Tasa media de cada flujo en el intervalo [a, b) (fracción del intervalo en que está activo)."""
        out = {}
        span = b - a
        if span <= 0:
            return out
        for sd, bps in self.dem.items():
            t0, t1 = self.window(sd)
            ov = min(b, t1) - max(a, t0)
            if ov > 0:
                out[sd] = bps * ov / span
        return out

    def end(self):
        return max(self.window(sd)[1] for sd in self.dem)


def public_name(daniela_name):
    """Nombre del archivo público que corresponde a una matriz de Daniela (flowsim 0.3.1) [Salida, 21 nov]:
    misma fecha, hora + 12 (mod 24). Ej.: IntraTM-2005-01-02-09-00 -> IntraTM-2005-01-02-21-00."""
    base, hh, mm = daniela_name.rsplit("-", 2)
    return "%s-%02d-%s" % (base, (int(hh) + 12) % 24, mm)


def load_totem_xml(path, scale=1.0):
    """Matriz del conjunto público de GÉANT (TOTEM, Uhlig et al. 2006), en kbps, como demandas de iperf3
    a la escala de Daniela (valor / 100, DD29). Lector tolerante: busca <src id=..> con <dst id=..>valor</dst>.
    [Inf] La numeración de nodos es la de las matrices de Daniela (1 a 23); se comprueba comparando las
    matrices del 2 de enero de 2005 con la tabla geant23_tm_from_iperf3.csv antes de usar el conjunto."""
    import xml.etree.ElementTree as ET
    dem = {}
    root = ET.parse(path).getroot()
    for src in root.iter():
        if src.tag.split("}")[-1] != "src":
            continue
        s = int(src.get("id"))
        for dst in src:
            if dst.tag.split("}")[-1] != "dst":
                continue
            d = int(dst.get("id"))
            v = float((dst.text or "0").strip() or 0)
            if s != d and v > 0:
                dem[(s, d)] = v / 100.0 * 1e3 * scale
    return dem
