"""Red GÉANT-23: capacidades, caminos candidatos, instalación y carga por enlace.

Lo que se modela (y de dónde sale):
- Capacidad por enlace y por sentido: bw_r.txt, columna 4, en Mbit/s [Código, DRSIR].
- 20 caminos candidatos por par: k_paths.json [Código, DRSIR].
- Instalación (DD30): "orig" reproduce el controlador de DRSIR (cada par instala también el sentido
  contrario por el mismo camino y gana la última instalación; con los switches registrados en orden
  ascendente, s->d usa drl_paths[s][d] si s > d y el inverso de drl_paths[d][s] si s < d).
  "dir" instala cada sentido con su propia decisión (versión con ajustes, sistema propio).
"""
import json
import os

NUM_NODES = 23
K_PATHS = 20


class Network:
    def __init__(self, sdn_dir):
        self.cap = {}  # (u, v) con u < v -> bit/s por sentido
        with open(os.path.join(sdn_dir, "bw_r.txt")) as fh:
            for line in fh:
                p = line.strip().split(",")
                if len(p) >= 4:
                    self.cap[tuple(sorted((int(p[0]), int(p[1]))))] = float(p[3]) * 1e6
        kp = json.load(open(os.path.join(sdn_dir, "RoutingGeant/DRL/dRSIR/%dnodos/k_paths.json" % NUM_NODES)))
        self.kpaths = {(int(s), int(d)): [list(map(int, p)) for p in kp[s][d]] for s in kp for d in kp[s]}
        self.pairs = sorted(self.kpaths)
        self.links = sorted(self.cap)
        self.dlinks = [(u, v) for u, v in self.links] + [(v, u) for u, v in self.links]

    def path(self, s, d, action):
        return self.kpaths[(s, d)][action]

    def effective_paths(self, decision, install="orig", reg_order=None):
        """decision: {(s, d): camino elegido}. Devuelve {(s, d): camino por el que de verdad va s->d}."""
        if install == "dir":
            return dict(decision)
        pos = {n: i for i, n in enumerate(reg_order or range(1, NUM_NODES + 1))}
        out = {}
        for (s, d), p in decision.items():
            out[(s, d)] = p if pos[s] > pos[d] else list(reversed(decision[(d, s)]))
        return out

    @staticmethod
    def add_path_load(load, path, bps):
        """Suma bps a cada enlace dirigido (u, v) del camino."""
        for u, v in zip(path[:-1], path[1:]):
            load[(u, v)] = load.get((u, v), 0.0) + bps

    def link_load(self, active, eff):
        """active: {(s, d): bps}; eff: caminos efectivos. Devuelve la carga por enlace dirigido (bit/s)."""
        load = {}
        for sd, bps in active.items():
            if bps:
                self.add_path_load(load, eff[sd], bps)
        return load

    def utilization(self, dload):
        """Utilización por enlace dirigido (carga / capacidad de ese sentido)."""
        return {(u, v): x / self.cap[tuple(sorted((u, v)))] for (u, v), x in dload.items()}

    @staticmethod
    def both_directions(dload):
        """Suma de los dos sentidos por enlace no dirigido: lo que DRSIR llama used_bw (tx+rx, V40)."""
        out = {}
        for (u, v), x in dload.items():
            k = (u, v) if u < v else (v, u)
            out[k] = out.get(k, 0.0) + x
        return out
