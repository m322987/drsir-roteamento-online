"""Entorno de la formulación propia (propuesta v0.4, §4.1): asignar las demandas de una matriz una por una.

- Episodio: una matriz (sus 506 demandas, a la escala indicada). La carga parte de cero.
- Orden: de mayor a menor volumen (P3).
- Paso: la demanda actual (s, d, volumen). Acción: uno de los 20 caminos candidatos de k_paths.json.
- Transición: el volumen se suma a la carga de los enlaces dirigidos del camino (instalación por sentido,
  DD30). El estado siguiente depende de la acción.
- Recompensa: -(costo de la red después - costo antes), con el costo de cost.py (DD31, provisional).
  Con descuento cercano a 1 (P2), el retorno es casi el costo final de la red con signo cambiado.
- Observación (para una red que puntúa cada candidato con los mismos pesos, propuesta §4.2):
    glob  (G_DIM,): volumen de la demanda (Mbit/s, log), avance del episodio, utilización máxima y media
                    de la red, fracción de enlaces sobre 0,8.
    cand  (20, C_DIM): por candidato: saltos, utilización máxima y media del camino antes, utilización
                    máxima después de sumar la demanda, retardo estimado del camino después (ms), cambio
                    de costo si se elige (la señal "voraz"), y si es el camino 0.
  Solo NumPy y biblioteca estándar.
"""
import math
import random

import numpy as np

from . import cost as C
from .net import Network

G_DIM = 5
C_DIM = 7


class AssignEnv:
    def __init__(self, net, demands_by_matrix, scale=1.0, order="volume", seed=0, hop_penalty=0.0):
        """demands_by_matrix: {nombre: {(s, d): bit/s}} (a escala 1; se multiplica por scale).
        hop_penalty (flowsim 0.4, propuesta para P1): la recompensa resta además hop_penalty por cada salto de más
        respecto del camino 0 de esa demanda, sea cual sea su volumen. El costo de la red (summary) no cambia."""
        self.net = net
        self.mats = demands_by_matrix
        self.scale = scale
        self.order = order
        self.rng = random.Random(seed)
        self.caps = net.cap
        self.n_dlinks = len(net.dlinks)
        self.hop_penalty = hop_penalty

    # ---------------------------------------------------------------- episodio
    def reset(self, matrix=None):
        self.matrix = matrix or self.rng.choice(sorted(self.mats))
        dem = {sd: v * self.scale for sd, v in self.mats[self.matrix].items() if v > 0}
        if self.order == "volume":
            self.queue = sorted(dem.items(), key=lambda kv: (-kv[1], kv[0]))
        else:
            self.queue = list(dem.items())
            self.rng.shuffle(self.queue)
        self.i = 0
        self.load = {}
        self.routing = {}
        self.cost_now = 0.0
        return self._obs()

    def done(self):
        return self.i >= len(self.queue)

    def _delta(self, path, vol):
        d = 0.0
        for u, v in zip(path[:-1], path[1:]):
            c = self.caps[(u, v) if u < v else (v, u)]
            x = self.load.get((u, v), 0.0)
            d += C.link_cost(x + vol, c) - C.link_cost(x, c)
        return d

    def step(self, action):
        (s, d), vol = self.queue[self.i]
        path = self.net.path(s, d, action)
        delta = self._delta(path, vol)
        Network.add_path_load(self.load, path, vol)
        self.routing[(s, d)] = path
        self.cost_now += delta
        self.i += 1
        extra = (len(path) - len(self.net.kpaths[(s, d)][0])) if self.hop_penalty else 0
        r = -delta - self.hop_penalty * extra
        return (None if self.done() else self._obs()), r, self.done(), {"delta": delta}

    # ---------------------------------------------------------------- observación
    def _util(self, u, v):
        return self.load.get((u, v), 0.0) / self.caps[(u, v) if u < v else (v, u)]

    def _obs(self):
        (s, d), vol = self.queue[self.i]
        utils = [self._util(u, v) for (u, v) in self.net.dlinks]
        glob = np.array([math.log10(vol / 1e6 + 1e-3), self.i / len(self.queue), max(utils),
                         sum(utils) / len(utils), sum(1 for x in utils if x > 0.8) / len(utils)], dtype=np.float32)
        cand = np.zeros((len(self.net.kpaths[(s, d)]), C_DIM), dtype=np.float32)
        for a, p in enumerate(self.net.kpaths[(s, d)]):
            us = [self._util(u, v) for u, v in zip(p[:-1], p[1:])]
            after = [(self.load.get((u, v), 0.0) + vol) / self.caps[(u, v) if u < v else (v, u)]
                     for u, v in zip(p[:-1], p[1:])]
            dl = 0.0
            for u, v in zip(p[:-1], p[1:]):
                c = self.caps[(u, v) if u < v else (v, u)]
                dl += C.link_delay((self.load.get((u, v), 0.0) + vol) / c, c)
            cand[a] = [(len(p) - 1) / 10.0, max(us), sum(us) / len(us), max(after), dl * 1e3 / 10.0,
                       C.finite(self._delta(p, vol)), 1.0 if a == 0 else 0.0]
        return {"glob": glob, "cand": cand, "pair": (s, d), "vol": vol}

    # ---------------------------------------------------------------- métricas al final
    def summary(self):
        """Métricas de la asignación completa, todas las demandas a la vez (escenario B)."""
        utils = [self._util(u, v) for (u, v) in self.net.dlinks]
        shortest_hops = sum(len(self.net.kpaths[sd][0]) - 1 for sd in self.routing)
        hops = sum(len(p) - 1 for p in self.routing.values())
        return {"cost": self.cost_now, "max_util": max(utils), "links_over_0.8": sum(1 for x in utils if x > 0.8),
                "links_over_1": sum(1 for x in utils if x > 1.0),
                "loss_fluid_pct": 100 * sum(max(0.0, self.load.get(k, 0.0) - self.caps[k if k[0] < k[1] else (k[1], k[0])])
                                            for k in self.net.dlinks) / max(1.0, sum(v for _, v in self.queue)),
                "stretch_hops": hops / max(1, shortest_hops)}


# -------------------------------------------------------------------- políticas de referencia
def policy_shortest(obs):
    return 0


def policy_greedy(obs):
    """El camino que menos aumenta el costo de la red (empates: el de menor índice)."""
    return int(np.argmin(obs["cand"][:, 5]))


def make_policy_random(seed=0):
    rng = random.Random(seed)
    return lambda obs: rng.randrange(obs["cand"].shape[0])


def run_episode(env, policy, matrix):
    obs = env.reset(matrix)
    ret = 0.0
    while not env.done():
        obs, r, done, _ = env.step(policy(obs))
        ret += r
    out = env.summary()
    out["return"] = ret
    return out
