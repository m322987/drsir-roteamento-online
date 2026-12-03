"""Entorno en línea con dos cuentas, pares de matrices y un evaluador en NumPy (flowsim 0.6.1, 24 nov 2026).

Lo decidido (Decisiones v16): DD75 (el sistema decide en cada ciclo con la demanda que mide el controlador),
DD79 (ventana del último ciclo; tipos de pares), DD81 (dos cuentas) y DD88, que reemplaza a DD85: los pares sin
demanda medida van por el camino más corto por capacidad (T65: con el más corto, el tráfico nuevo sin medir satura
enlaces en los peores intervalos de A).

flowsim 0.6.1 (DD89):
- control_frac < 1: el agente decide solo las demandas grandes, las primeras en el orden por volumen hasta cubrir
  esa fracción del volumen medido; las chicas las decide la regla base (la voraz en línea), dentro del entorno, y su
  costo entra en la recompensa del último paso del agente. Con la voraz como agente, el resultado es exactamente
  el de la voraz decidiendo todo.
- reward_norm: la recompensa y el cambio de costo de cada candidato (cand[:, 5], que pasa a incluir el castigo por
  saltos) se dividen por Z, la J de la regla base con lo medido, que se conoce al empezar el ciclo. Z es constante
  en el episodio, así que la mejor política no cambia; solo quedan comparables los valores de episodios con cargas
  muy distintas. Con reward_norm, el agente usa castigo 0 en su r̂ (ya está en cand[:, 5]).
- Tipo de par "pico": lo medido es la matriz y lo que llega es la misma matriz con el 10 % de los pares, al azar,
  multiplicados por un factor entre 2 y 4 (crecidas que el controlador todavía no midió).

flowsim 0.7 (DD91 a DD93; T63 a T68):
- obs_version=2: rasgos acotados para la red (logaritmo de la utilización después y del retardo; costo inmediato
  normalizado con el castigo incluido; brecha al mejor candidato; la mirada hacia adelante: la utilización que
  tendrían los enlaces del candidato con las demandas medidas que faltan asignar, puestas en su camino por
  capacidad, en el máximo y en la media) y, por par, la historia de las HIST_N ventanas
  anteriores (edad: cuántas ventanas seguidas lleva activo; tendencia: log del cociente con la ventana anterior),
  más la fracción del volumen que es nueva y el volumen medido total. Necesita reward_norm.
- topk=K: el agente elige entre los K mejores candidatos según la regla base, ordenados por ella: la acción 0 es
  siempre exactamente la de la voraz en línea (orden estable, empate al menor índice). obs["cand_idx"] dice qué
  camino es cada fila. Lo catastrófico (T64) queda fuera por construcción.
- pair_A(..., delay, with_hist): la demora entre medir e instalar es configurable (DD91: 2 s para el controlador
  propio; 11 s es la vuelta de DRSIR, V13) y el par trae la historia de las ventanas anteriores.
- clone(): copia barata del estado del episodio (para los rollouts del método (d), adv.py).
- Las demandas chicas (control_frac < 1) las decide _base_action_fast, que calcula lo mismo que policy_greedy_hop
  sobre la observación completa, en las mismas operaciones de float32, sin armar los demás rasgos.

Dos cuentas (DD81):
- La cuenta MEDIDA es lo único que ve el agente: el orden de las demandas, sus volúmenes, la carga de los enlaces
  y el cambio de costo de cada candidato (cand[:, 5]) salen de la demanda medida. Es `self.load`, la misma que usa
  AssignEnv, así que la observación se arma con el mismo código.
- La cuenta VERDADERA queda oculta: con ella se calcula la recompensa. Los pares con demanda verdadera y sin
  demanda medida entran desde el inicio como carga de fondo, por el camino por capacidad (DD88; background).
- La recompensa del paso es -Δcosto verdadero - castigo por saltos de más. Con la Q con afterstate de dqn.py, la
  decisión usa r̂ = -cand[:, 5] - castigo (lo medido) y el aprendizaje usa la recompensa verdadera: con g = 0 la
  política es la voraz en línea.
- Si lo medido es igual a lo verdadero, el entorno es exactamente AssignEnv (test_online.py lo comprueba).

Tipos de pares (DD79, C5): "misma" (B en régimen: lo medido es lo que llega), "15min" (matrices consecutivas de
TOTEM: el cambio real de GÉANT) y "A" (el lanzador de A con los hosts en orden al azar: lo medido es la tasa
media de la última ventana y lo que llega es el tráfico mientras esos caminos están instalados, de t + 11 a
t + 21 s). Ningún rasgo de la observación depende del tiempo ni del orden del lanzador.
Solo NumPy y biblioteca estándar.
"""
import copy
import datetime as dt
import math
import os

import numpy as np

from . import cost as C
from .env import C_DIM, G_DIM, AssignEnv
from .net import Network
from .traffic import CLIENT_GAP, Schedule

WINDOW = 10.0          # DD79: ventana de medición, el último ciclo
INSTALL_DELAY = 11.0   # la decisión tomada en t se instala hacia t + 11 s (vuelta del controlador, V13)
CYCLE = 10.0
N_CYCLES = 28
PAIR_TYPES = ("misma", "15min", "A", "pico")
PICO_FRAC, PICO_LO, PICO_HI = 0.1, 2.0, 4.0
HIST_N = 2             # DD92: ventanas de historia además de la última
A_DELAY_OURS = 2.0     # DD91: demora del controlador propio entre medir e instalar (se mide en la fase 3)
G2_DIM, C2_DIM = G_DIM + 4, 10  # dimensiones de la observación 2
STEP = dt.timedelta(minutes=15)
FMT = "IntraTM-%Y-%m-%d-%H-%M"


class OnlineAssignEnv(AssignEnv):
    """Asignación de las demandas medidas, una por una, con la recompensa calculada con la demanda verdadera."""

    def __init__(self, net, scale=1.0, hop_penalty=0.0, order="volume", seed=0, background="capacity",
                 control_frac=1.0, reward_norm=False, obs_version=1, topk=None):
        """background: por dónde van los pares que llegan sin demanda medida: "capacity" (DD88, el camino más corto
        por capacidad) o "shortest" (la regla anterior, DD85). control_frac, reward_norm, obs_version y topk: ver
        el encabezado."""
        super().__init__(net, {}, scale=scale, order=order, seed=seed, hop_penalty=hop_penalty)
        if obs_version not in (1, 2):
            raise ValueError("obs_version debe ser 1 o 2")
        if (obs_version == 2 or topk is not None) and not reward_norm:
            raise ValueError("obs_version 2 y topk usan el costo inmediato normalizado: hace falta reward_norm=True")
        if topk is not None and not 1 <= int(topk) <= min(len(p) for p in net.kpaths.values()):
            raise ValueError("topk fuera de rango")
        self.obs_version, self.topk = int(obs_version), (None if topk is None else int(topk))
        self._cmap = None
        self._la_idx = capacity_index(net) if self.obs_version == 2 else None   # caminos de la mirada hacia adelante
        self._proj = {}
        if background not in ("shortest", "capacity"):
            raise ValueError("background debe ser shortest o capacity")
        if not 0.0 < control_frac <= 1.0:
            raise ValueError("control_frac debe estar en (0, 1]")
        if control_frac < 1.0 and order != "volume":
            raise ValueError("control_frac < 1 necesita order='volume' (las demandas grandes primero)")
        self.background = background
        self.bg_idx = capacity_index(net) if background == "capacity" else None
        self.control_frac, self.reward_norm = float(control_frac), bool(reward_norm)
        self._base = policy_greedy_hop(hop_penalty)   # la regla base para las demandas chicas
        self.rscale, self.n_ctrl = 1.0, 0

    def _delta_on(self, load, path, vol):
        d = 0.0
        for u, v in zip(path[:-1], path[1:]):
            c = self.caps[(u, v) if u < v else (v, u)]
            x = load.get((u, v), 0.0)
            d += C.link_cost(x + vol, c) - C.link_cost(x, c)
        return d

    def reset_pair(self, measured, true, hist=None):
        """measured, true: {(s, d): bit/s} a escala 1 (se multiplican por scale). hist: las ventanas anteriores,
        de la más reciente a la más vieja, a escala 1 (None: tráfico estable, como si cada par llevara activo toda
        la historia). Devuelve la primera observación, o None si no hay ninguna demanda medida."""
        s = self.scale
        dem_m = {sd: v * s for sd, v in measured.items() if v > 0}
        self.true = {sd: v * s for sd, v in true.items() if v > 0}
        if self.order == "volume":
            self.queue = sorted(dem_m.items(), key=lambda kv: (-kv[1], kv[0]))
        else:
            self.queue = list(dem_m.items())
            self.rng.shuffle(self.queue)
        self.i = 0
        self.load = {}         # cuenta medida (la que ve el agente; la usan _obs y _delta de AssignEnv)
        self.load_true = {}    # cuenta verdadera (oculta)
        self.routing = {}
        self.cost_now = 0.0    # costo estimado con lo medido
        self.cost_true = 0.0
        for sd, v in sorted(self.true.items()):
            if sd not in dem_m:  # DD81 y DD85: carga de fondo, por el camino más corto (o por capacidad)
                p = self.net.kpaths[sd][self.bg_idx[sd] if self.bg_idx else 0]
                self.cost_true += self._delta_on(self.load_true, p, v)
                Network.add_path_load(self.load_true, p, v)
        self.n_background = sum(1 for sd in self.true if sd not in dem_m)
        self._history(dem_m, hist)
        self._cmap = None
        self._proj = {}
        if self._la_idx is not None:   # carga proyectada de las demandas medidas que faltan, por su camino por capacidad
            for (s_, d_), v in self.queue:
                Network.add_path_load(self._proj, self.net.kpaths[(s_, d_)][self._la_idx[(s_, d_)]], v)
        if not self.queue:
            return None
        if self.control_frac < 1.0:   # las primeras demandas (las grandes) hasta cubrir control_frac del volumen
            vols = [v for _, v in self.queue]
            tot, acc, n = sum(vols), 0.0, 0
            for v in vols:
                acc += v
                n += 1
                if acc >= self.control_frac * tot * (1 - 1e-12):
                    break
            self.n_ctrl = n
        else:
            self.n_ctrl = len(self.queue)
        self.rscale = 1.0 / max(self._base_measured_J(), 1e-9) if self.reward_norm else 1.0
        return self._obs()

    def _history(self, dem_m, hist):
        """Edad y tendencia de cada par medido (DD92). Edad 1: apareció en la última ventana; 1 + HIST_N: estaba en
        todas las anteriores. Tendencia: log(tasa ahora / tasa en la ventana anterior), en [-3, 3]; +3 si es nuevo."""
        s = self.scale
        self.age, self.trend = {}, {}
        tot, new = 0.0, 0.0
        for sd, v in dem_m.items():
            if hist is None:
                age, tr = 1 + HIST_N, 0.0
            else:
                age = 1
                for h in hist[:HIST_N]:
                    if h.get(sd, 0.0) > 0:
                        age += 1
                    else:
                        break
                prev = hist[0].get(sd, 0.0) if hist else 0.0
                tr = 3.0 if prev <= 0 else max(-3.0, min(3.0, math.log((v / s) / prev)))
            self.age[sd], self.trend[sd] = age, tr
            tot += v
            new += v if age == 1 else 0.0
        self.frac_new = new / tot if tot > 0 else 0.0
        self.log_vol = math.log10(tot / 1e6 + 1e-3)

    def _base_measured_J(self):
        """Z: la J de la regla base (la voraz en línea) con lo medido, en una cuenta aparte. Solo normaliza: los
        empates se resuelven en doble precisión y pueden diferir de la voraz del entorno sin importar."""
        load, total = {}, 0.0
        for (s, d), v in self.queue:
            paths = self.net.kpaths[(s, d)]
            h0 = len(paths[0])
            best = None
            for p in paths:
                x = C.finite(self._delta_on(load, p, v)) + self.hop_penalty * (len(p) - h0)
                if best is None or x < best[0]:
                    best = (x, p)
            total += best[0]
            Network.add_path_load(load, best[1], v)
        return total

    def _obs(self):
        obs = super()._obs()
        if self.obs_version == 1 and self.topk is None:   # 0.6.1, sin cambios
            if self.reward_norm:
                (s, d), _ = self.queue[self.i]
                paths = self.net.kpaths[(s, d)]
                extra = np.array([len(p) - len(paths[0]) for p in paths], dtype=np.float32)
                c = obs["cand"]
                c[:, 5] = (c[:, 5] + np.float32(self.hop_penalty) * extra) * np.float32(self.rscale)
            return obs
        c = obs["cand"]
        # el puntaje de la regla base, con las mismas operaciones que policy_greedy_hop (float32): ordenado en forma
        # estable, la fila 0 es exactamente la elección de la voraz en línea
        score = c[:, 5] + self.hop_penalty * (c[:, 0] - c[0, 0]) * 10.0
        order = np.argsort(score, kind="stable")[:self.topk or len(score)]
        c5n = score[order] * np.float32(self.rscale)     # monótono en el orden: r̂ = -c5n
        sel = c[order]
        if self.obs_version == 1:
            sel = sel.copy()
            sel[:, 5] = c5n
            obs["cand"] = sel
        else:
            cand = np.empty((len(order), C2_DIM), dtype=np.float32)
            cand[:, 0:3] = sel[:, 0:3]                    # saltos/10, utilización máxima y media antes
            cand[:, 3] = np.log1p(sel[:, 3])              # utilización máxima después
            cand[:, 4] = np.log1p(sel[:, 4])              # retardo después (ms/10)
            cand[:, 5] = c5n                              # costo inmediato normalizado, con el castigo
            cand[:, 6] = sel[:, 6]                        # es el camino 0
            cand[:, 7] = np.log1p(1e3 * (c5n - c5n[0]))   # brecha al mejor candidato
            cand[:, 8:10] = self._lookahead(order)        # la mirada hacia adelante
            obs["cand"] = cand
            sd = self.queue[self.i][0]
            obs["glob"] = np.concatenate([obs["glob"], np.array(
                [self.age[sd] / (1.0 + HIST_N), self.trend[sd] / 3.0, self.frac_new, self.log_vol], dtype=np.float32)])
        self._cmap = order
        obs["cand_idx"] = order
        return obs

    def _lookahead(self, order):
        """(K, 2): para cada candidato, log1p de la utilización máxima y de la media de sus enlaces si se le suma la
        demanda actual y las que faltan (sin la actual) por su camino por capacidad."""
        (s, d), vol = self.queue[self.i]
        own = self.net.kpaths[(s, d)][self._la_idx[(s, d)]]
        own_l = set(zip(own[:-1], own[1:]))
        out = np.zeros((len(order), 2), dtype=np.float32)
        for j, a in enumerate(order):
            p = self.net.kpaths[(s, d)][int(a)]
            mx, sm = 0.0, 0.0
            for u, v in zip(p[:-1], p[1:]):
                c = self.caps[(u, v) if u < v else (v, u)]
                r = max(0.0, self._proj.get((u, v), 0.0) - (vol if (u, v) in own_l else 0.0))
                mx = max(mx, (self.load.get((u, v), 0.0) + vol + r) / c)
                sm += r / c
            out[j] = (math.log1p(mx), math.log1p(sm / (len(p) - 1)))
        return out

    def _base_action_fast(self):
        """La elección de policy_greedy_hop(hop_penalty) sobre AssignEnv._obs, con las mismas operaciones de float32,
        sin armar los demás rasgos (test_online.py comprueba que es idéntica paso a paso)."""
        (s, d), vol = self.queue[self.i]
        paths = self.net.kpaths[(s, d)]
        c5 = np.array([C.finite(self._delta(p, vol)) for p in paths], dtype=np.float32)
        c0 = np.array([(len(p) - 1) / 10.0 for p in paths], dtype=np.float32)
        return int(np.argmin(c5 + self.hop_penalty * (c0 - c0[0]) * 10.0))

    def clone(self):
        """Copia del estado del episodio que se puede avanzar sin tocar el original (comparte lo que no cambia: la
        red, la cola, lo verdadero y la historia)."""
        new = copy.copy(self)
        new.load, new.load_true, new.routing = dict(self.load), dict(self.load_true), dict(self.routing)
        new._proj = dict(self._proj)
        return new

    # ---------------------------------------------------------------- rollouts (adv.py)
    def take(self, action):
        """Aplica la acción (índice de la última observación) y devuelve su recompensa normalizada, sin armar la
        observación siguiente ni completar las demandas chicas."""
        dtc, _, extra = self._apply(int(self._cmap[action]) if self._cmap is not None else action)
        return (-dtc - self.hop_penalty * extra) * self.rscale

    def rollout_base(self):
        """Completa el episodio con la regla base, sin armar observaciones, y devuelve la suma de las recompensas
        normalizadas desde aquí. Las demandas que decidiría el agente también las decide la base."""
        g = 0.0
        while not self.done():
            dtc, _, extra = self._apply(self._base_action_fast())
            g += -dtc - self.hop_penalty * extra
        return g * self.rscale

    def rollout_policy(self, act):
        """Completa el episodio con la política act (sobre la observación) en las demandas del agente y con la base
        en las chicas; devuelve la suma de las recompensas normalizadas desde aquí."""
        g = 0.0
        while not self.done() and self.i < self.n_ctrl:
            g += self.take(act(self._obs()))
        return g + self.rollout_base()

    def step(self, action):
        """action: el índice del candidato en la observación (con topk, la fila; obs["cand_idx"] dice el camino)."""
        dtc, dm, extra = self._apply(int(self._cmap[action]) if self._cmap is not None else action)
        r = -dtc - self.hop_penalty * extra
        info = {"delta": dtc, "delta_measured": dm, "auto": 0}
        if self.i == self.n_ctrl and not self.done():
            # las demandas chicas las decide la regla base (la misma elección que policy_greedy_hop sobre la
            # observación completa); su costo entra en la recompensa de este último paso del agente
            while not self.done():
                dt_, dm_, ex_ = self._apply(self._base_action_fast())
                r += -dt_ - self.hop_penalty * ex_
                info["auto"] += 1
        r *= self.rscale
        return (None if self.done() else self._obs()), r, self.done(), info

    def _apply(self, action):
        """Instala la demanda actual por el candidato action en las dos cuentas. Devuelve (Δ verdadero, Δ medido,
        saltos de más)."""
        (s, d), vol_m = self.queue[self.i]
        path = self.net.path(s, d, action)
        dm = self._delta_on(self.load, path, vol_m)
        Network.add_path_load(self.load, path, vol_m)
        if self._la_idx is not None:   # sale de lo que falta asignar
            Network.add_path_load(self._proj, self.net.kpaths[(s, d)][self._la_idx[(s, d)]], -vol_m)
        vt = self.true.get((s, d), 0.0)
        dtc = 0.0
        if vt > 0:
            dtc = self._delta_on(self.load_true, path, vt)
            Network.add_path_load(self.load_true, path, vt)
        self.routing[(s, d)] = path
        self.cost_now += dm
        self.cost_true += dtc
        self.i += 1
        return dtc, dm, len(path) - len(self.net.kpaths[(s, d)][0])

    def summary(self):
        """Métricas con la cuenta VERDADERA (todas las demandas a la vez). cost_measured: lo que estimó el agente."""
        caps = self.caps
        utils = [self.load_true.get(k, 0.0) / caps[k if k[0] < k[1] else (k[1], k[0])] for k in self.net.dlinks]
        tot = sum(self.true.values())
        over = sum(max(0.0, self.load_true.get(k, 0.0) - caps[k if k[0] < k[1] else (k[1], k[0])]) for k in self.net.dlinks)
        sh = sum(len(self.net.kpaths[sd][0]) - 1 for sd in self.routing)
        hops = sum(len(p) - 1 for p in self.routing.values())
        return {"cost": self.cost_true, "cost_measured": self.cost_now, "max_util": max(utils),
                "links_over_0.8": sum(1 for x in utils if x > 0.8), "links_over_1": sum(1 for x in utils if x > 1.0),
                "loss_fluid_pct": 100.0 * over / max(1.0, tot), "stretch_hops": hops / max(1, sh),
                "extra_hops": hops - sh, "n_decided": len(self.routing), "n_background": self.n_background,
                "n_controlled": self.n_ctrl}


def run_pair(env, policy, measured, true, hist=None):
    """Un episodio completo; devuelve el resumen (con la recompensa total) o None si no hubo decisiones."""
    obs = env.reset_pair(measured, true, hist)
    if obs is None:
        return None
    ret = 0.0
    while not env.done():
        obs, r, _, _ = env.step(policy(obs))
        ret += r
    out = env.summary()
    out["return"] = ret
    out["J"] = out["cost"] + env.hop_penalty * out["extra_hops"]
    return out


def policy_greedy_hop(lam):
    """La voraz del objetivo, sobre lo que ve el agente: menor cambio de costo + lam * saltos de más. En el entorno
    en línea es la voraz en línea; con lo medido = lo verdadero, la voraz-oráculo. Empate: el menor índice."""
    def pol(obs):
        c = obs["cand"]
        return int(np.argmin(c[:, 5] + lam * (c[:, 0] - c[0, 0]) * 10.0))
    return pol


def capacity_index(net):
    """{par: índice del camino más corto por capacidad} (DD78): de los 20 candidatos, el de menor suma de
    1/capacidad (empate: el menor índice), como en fase2_paso2.py."""
    idx = {}
    for sd, paths in net.kpaths.items():
        w = [sum(1.0 / net.cap[(u, v) if u < v else (v, u)] for u, v in zip(p[:-1], p[1:])) for p in paths]
        idx[sd] = int(np.argmin(w))
    return idx


def policy_capacity(net):
    """El camino más corto por capacidad, fijo por par. Es una ruta estática: para evaluarla como en emulación, se
    corre con lo medido = lo verdadero (eval_set con oracle=True), así todos los pares que llegan van por él."""
    idx = capacity_index(net)
    return lambda obs: idx[obs["pair"]]


def export_greedy_npz(path, gamma, hop, g_dim=G_DIM, c_dim=C_DIM):
    """Un .npz con la red en cero y Q con afterstate: con g = 0, NumpyScorer actúa como la voraz en línea (con topk,
    elige la fila 0). Lo escribe el agente de reemplazo de train_online.py, para probar compare_online.py y el
    controlador sin PyTorch."""
    hid = 64
    z = lambda *s: np.zeros(s, dtype=np.float32)  # noqa: E731
    np.savez(path, q_form=np.array("afterstate"), gamma=np.array(gamma), hop_penalty=np.array(hop),
             popart_mu=np.array(0.0), popart_sigma=np.array(1.0),
             net_0_weight=z(hid, g_dim + c_dim), net_0_bias=z(hid), net_2_weight=z(hid, hid), net_2_bias=z(hid),
             net_4_weight=z(1, hid), net_4_bias=z(1))


# -------------------------------------------------------------------- pares
def augment_pair(measured, true, rng, noise, hist=None):
    """El mismo factor de ruido por par en las dos matrices: el cambio entre lo medido y lo que llega es el de los
    datos, y el ruido solo varía las demandas entre episodios (como el --noise de flowsim 0.5). Con hist, las
    ventanas anteriores reciben el mismo factor (sin usar más números al azar: los pares que solo están en la
    historia no cuentan para los rasgos). Devuelve (medido, verdadero) o, con hist, (medido, verdadero, hist)."""
    if noise <= 0:
        f = {}
    else:
        f = {sd: math.exp(rng.gauss(-noise * noise / 2, noise)) for sd in sorted(set(measured) | set(true))}
    m2 = {sd: v * f.get(sd, 1.0) for sd, v in measured.items()}
    t2 = {sd: v * f.get(sd, 1.0) for sd, v in true.items()}
    if hist is None:
        return m2, t2
    return m2, t2, [{sd: v * f.get(sd, 1.0) for sd, v in h.items()} for h in hist]


def pair_A(matrix, rng, window=WINDOW, delay=INSTALL_DELAY, cycle=CYCLE, n_cycles=N_CYCLES, with_hist=False):
    """Un par de tipo A: el lanzador de Daniela (un host cada 6 s, flujos de 30 s, 0,402 s entre flujos) con los
    hosts en un orden al azar, y un ciclo al azar con tráfico medido y por llegar. delay: segundos entre medir e
    instalar (DD91). Devuelve (medido, verdadero, t) o None si la matriz no tiene ningún ciclo así; con with_hist,
    (medido, verdadero, t, historia) con las HIST_N ventanas anteriores (los mismos números al azar que sin ella)."""
    hosts = list(range(1, 24))
    rng.shuffle(hosts)
    sch = Schedule(matrix, "A", launch={h: CLIENT_GAP * i for i, h in enumerate(hosts)})
    ks = list(range(1, n_cycles + 1))
    rng.shuffle(ks)
    for k in ks:
        t = cycle * k
        meas = sch.active_mean(max(0.0, t - window), t)
        tru = sch.active_mean(t + delay, t + delay + cycle)
        if meas and tru:
            if not with_hist:
                return meas, tru, t
            hist = [sch.active_mean(max(0.0, t - window * (j + 2)), max(0.0, t - window * (j + 1))) for j in range(HIST_N)]
            return meas, tru, t, hist
    return None


def pair_pico(matrix, rng, frac=PICO_FRAC, lo=PICO_LO, hi=PICO_HI):
    """Par de tipo "pico": lo medido es la matriz; lo que llega es la misma matriz con una fracción frac de los pares
    con demanda (al azar, sin mirar el volumen) multiplicados por un factor uniforme entre lo y hi."""
    pairs = sorted(sd for sd, v in matrix.items() if v > 0)
    true = dict(matrix)
    for sd in rng.sample(pairs, max(1, int(round(frac * len(pairs))))):
        true[sd] = matrix[sd] * rng.uniform(lo, hi)
    return dict(matrix), true


def totem_times(files):
    """{datetime: archivo} de los IntraTM-*.xml del conjunto público."""
    return {dt.datetime.strptime(os.path.basename(f)[:-4], FMT): f for f in files}


def consecutive_pairs(times, test_day="2005-01-02", val_day="2005-01-09"):
    """Los pares de 15 minutos de T53, con las mismas reglas: (anterior, objetivo) con 15 min de diferencia y los dos
    archivos presentes; entrenamiento = no tocan ni el día de prueba ni el de validación; validación = los dos
    dentro del día de validación. Devuelve {"train": [(t_ant, t_obj)], "val": [...]}."""
    held = {test_day[5:], val_day[5:]}
    out = {"train": [], "val": []}
    for t in sorted(times):
        p = t - STEP
        if p not in times:
            continue
        dt_, dp = t.strftime("%m-%d"), p.strftime("%m-%d")
        if dt_ not in held and dp not in held:
            out["train"].append((p, t))
        elif dt_ == val_day[5:] and dp == val_day[5:]:
            out["val"].append((p, t))
    return out


# -------------------------------------------------------------------- evaluador en NumPy (para el controlador)
class NumpyScorer:
    """El paso hacia adelante de dqn.Scorer en NumPy, para usar la DQN en el controlador sin PyTorch (fase 3).
    Lee el .npz que escribe dqn.Agent.export_npz."""

    def __init__(self, path):
        z = np.load(path, allow_pickle=False)
        self.W = [z["net_%d_weight" % i] for i in (0, 2, 4)]
        self.b = [z["net_%d_bias" % i] for i in (0, 2, 4)]
        self.q_form = str(z["q_form"])
        self.gamma = float(z["gamma"])
        self.hop = float(z["hop_penalty"])
        # PopArt (configuración (c)): el valor es σ·salida + μ; los .npz sin estos campos son sin PopArt
        self.mu = float(z["popart_mu"]) if "popart_mu" in z.files else 0.0
        self.sigma = float(z["popart_sigma"]) if "popart_sigma" in z.files else 1.0

    def raw(self, glob, cand):
        """glob: (G_DIM,); cand: (K, C_DIM) -> salida de la red por candidato (K,), sin desnormalizar."""
        x = np.concatenate([np.repeat(glob[None, :], cand.shape[0], axis=0), cand], axis=1).astype(np.float32)
        h = np.maximum(x @ self.W[0].T + self.b[0], 0.0)
        h = np.maximum(h @ self.W[1].T + self.b[1], 0.0)
        return (h @ self.W[2].T + self.b[2])[:, 0]

    def q(self, obs):
        out = self.sigma * self.raw(obs["glob"], obs["cand"]) + self.mu
        if self.q_form == "afterstate":
            c = obs["cand"]
            rhat = -c[:, 5] - self.hop * (c[:, 0] - c[0, 0]) * 10.0
            return rhat + self.gamma * out
        return out

    def act(self, obs):
        return int(np.argmax(self.q(obs)))
