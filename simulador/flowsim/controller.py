"""El sistema propio en el lazo del controlador (flowsim 0.8; fase 3: T56 y T74).

Lo decidido: DD75 (decidir en cada ciclo con la demanda por par que mide el controlador), DD77 (la medición; un par
sin tasa cuenta como sin demanda medida), DD80 (umbral de estabilidad), DD88 (lo no medido y el primer ciclo, por el
camino por capacidad), DD91 (instalar apenas se decide, en la rama drsir-ajustes) y DD94 (el método (d) encima de la
regla base, con la misma observación 2 con que se entrenó).

La decisión usa el mismo código que la evaluación del simulador: OnlineAssignEnv con lo medido igual a lo verdadero
(en el controlador no hay otra cosa) y la regla base (policy_greedy_hop) o el AdvScorer del método (d). Por eso la
parte 1 de la compuerta B (lo instalado frente a la voraz recalculada fuera de línea con la demanda medida
registrada, con el mismo código, el mismo orden y el mismo desempate) puede dar 100 %.

Estabilidad (DD80): se calcula la J estimada (costo de la red con la demanda medida más el castigo por saltos de
más) del enrutamiento instalado y del nuevo; si la mejora relativa es menor que el umbral, se mantiene el instalado.
Solo NumPy y biblioteca estándar.
"""
import numpy as np

from . import cost as C
from .adv import AdvScorer
from .net import Network
from .online import HIST_N, OnlineAssignEnv, capacity_index, policy_greedy_hop

BASE, ADV = "base", "d"


def capacity_routing(net):
    """{(s, d): camino por capacidad} para los 506 pares (DD88)."""
    idx = capacity_index(net)
    return {sd: list(net.kpaths[sd][idx[sd]]) for sd in net.pairs}


def routing_J(net, routing, measured, hop_penalty):
    """J estimada de un enrutamiento con la demanda medida: costo de la red (cost.network_cost, el mismo de la
    evaluación) más el castigo por cada salto de más de los pares medidos."""
    load, extra = {}, 0
    for sd, v in measured.items():
        if v > 0:
            p = routing[sd]
            Network.add_path_load(load, p, v)
            extra += len(p) - len(net.kpaths[sd][0])
    return C.network_cost(load, net.cap) + hop_penalty * extra


def model_settings(path):
    """Las opciones del entorno con que se entrenó un modelo del método (d), guardadas en su .npz."""
    z = np.load(path, allow_pickle=False)
    if "kind" not in z.files or str(z["kind"]) != "adv":
        raise ValueError("%s no es un modelo del método (d)" % path)
    return {"topk": int(z["topk"]), "obs_version": int(z["obs_version"]), "control_frac": float(z["control_frac"]),
            "hop_penalty": float(z["hop_penalty"]), "delta": float(z["delta"])}


class Controller:
    """Una decisión por ronda de medición: la regla base o (d), el umbral de estabilidad y la historia del par."""

    def __init__(self, net, policy=BASE, model=None, hop_penalty=0.01, stability=0.01):
        if policy not in (BASE, ADV):
            raise ValueError("policy debe ser %r o %r" % (BASE, ADV))
        self.net, self.policy, self.stability = net, policy, float(stability)
        if policy == ADV:
            if model is None:
                raise ValueError("el método (d) necesita su modelo (.npz)")
            st = model_settings(model)
            if abs(st["hop_penalty"] - hop_penalty) > 1e-12:
                raise ValueError("el castigo por saltos del modelo (%g) no es el del controlador (%g)" % (
                    st["hop_penalty"], hop_penalty))
            self.env = OnlineAssignEnv(net, scale=1.0, hop_penalty=hop_penalty, order="volume", background="capacity",
                                       control_frac=st["control_frac"], reward_norm=True,
                                       obs_version=st["obs_version"], topk=st["topk"])
            self.act = AdvScorer(model).act
            self.settings = st
        else:
            self.env = OnlineAssignEnv(net, scale=1.0, hop_penalty=hop_penalty, order="volume", background="capacity")
            self.act = policy_greedy_hop(hop_penalty)
            self.settings = {"hop_penalty": hop_penalty}
        self.hop_penalty = float(hop_penalty)
        self.capacity = capacity_routing(net)
        self.installed = dict(self.capacity)    # el primer ciclo va por el camino por capacidad (DD88)
        self.hist = []                          # las ventanas medidas anteriores, de la más reciente a la más vieja

    def history(self):
        """La historia de la observación 2: HIST_N ventanas; al empezar la corrida, ventanas vacías (sin tráfico
        antes), como en pair_A del simulador al principio del lanzador."""
        return (self.hist + [{}] * HIST_N)[:HIST_N]

    def decide(self, measured):
        """El enrutamiento que elige la política con la demanda medida {(s, d): bit/s}, sin el umbral de
        estabilidad: los pares medidos por su decisión y los demás por el camino por capacidad."""
        routing = dict(self.capacity)
        env = self.env
        obs = env.reset_pair(measured, measured, self.history() if self.policy == ADV else None)
        n_deviate = 0
        while obs is not None and not env.done():
            a = self.act(obs)
            n_deviate += int(a != 0) if self.policy == ADV else 0
            obs, _, _, _ = env.step(a)
        routing.update({sd: list(p) for sd, p in env.routing.items()})
        return routing, {"n_medidos": sum(1 for v in measured.values() if v > 0), "n_desvios": n_deviate,
                         "n_agente": env.n_ctrl if measured else 0}

    def cycle(self, measured):
        """Una ronda: decide, aplica el umbral y guarda la ventana en la historia. Devuelve (enrutamiento vigente,
        información de la ronda)."""
        new, info = self.decide(measured)
        j_inst = routing_J(self.net, self.installed, measured, self.hop_penalty)
        j_new = routing_J(self.net, new, measured, self.hop_penalty)
        gain = (j_inst - j_new) / j_inst if j_inst > 0 else 0.0
        changed_pairs = sum(1 for sd in new if new[sd] != self.installed[sd])
        change = changed_pairs > 0 and gain >= self.stability
        if change:
            self.installed = new
        self.hist = ([{sd: v for sd, v in measured.items() if v > 0}] + self.hist)[:HIST_N]
        info.update({"J_instalado": j_inst, "J_nuevo": j_new, "mejora": gain, "cambia": change,
                     "pares_distintos": changed_pairs})
        return self.installed, info


def to_drl_paths(routing):
    """El formato de drl_paths.json que lee el controlador: drl[s][d] = [camino]."""
    out = {}
    for (s, d), p in sorted(routing.items()):
        out.setdefault(str(s), {})[str(d)] = [list(map(int, p))]
    return out


def from_rates(payload):
    """{(s, d): bit/s} de demand.json (pair_meter.py): solo los pares con tasa > 0."""
    out = {}
    for k, v in payload.get("tasas_bps", {}).items():
        if v > 0:
            s, d = map(int, k.split("-"))
            out[(s, d)] = float(v)
    return out
