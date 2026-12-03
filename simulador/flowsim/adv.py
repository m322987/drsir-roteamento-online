"""Método (d) de flowsim 0.7 (DD93): la ventaja de cada candidato sobre una política de completar, aprendida por
iteración de políticas aproximada con objetivos de Monte Carlo (rollouts exactos en el simulador). Solo NumPy.

Por qué (T63 a T68): con la información que tiene el controlador, la regla base (la voraz en línea con lo no medido
por capacidad, DD88) ya está casi en el óptimo; la DQN con objetivos que se apoyan en su propia estimación aprendió a
cancelar el costo medido y eligió caminos catastróficos (T64). Aquí la red no se apoya en sí misma: cada etiqueta
es el resultado exacto, con el tráfico que llega de verdad, de elegir un candidato y seguir con la política de
completar. Por el teorema de mejora de la política (Sutton y Barto, 2018, §4.2; Bertsekas, rollout), elegir el
candidato de mayor ventaja no es peor que la política de completar; δ y la validación cubren el error de la red.

- Estados: los de las demandas que decide el agente (control_frac) en episodios de entrenamiento (los mismos pares
  y cargas que train_online.py), con la observación 2 y los K mejores candidatos (topk; la fila 0 es la base).
- Etiqueta de cada candidato a: A(s, a) = G(s, a) - G(s, 0), con G la suma de las recompensas verdaderas
  normalizadas por Z desde s, eligiendo a y siguiendo con la política de completar (ronda 1: la base; ronda 2: la
  política de la ronda 1). La red aprende el residuo sobre lo inmediato medido, R = A + (c5[a] - c5[0]), con c5 el
  costo inmediato normalizado de la observación: con la red en cero, la ventaja estimada es -(c5[a] - c5[0]) <= 0 y
  la política es exactamente la de completar.
- Red: MLP (G2_DIM + C2_DIM) -> 64 -> 64 -> 1 con ReLU, la misma para cada candidato; la última capa empieza en
  cero. Pérdida de Huber sobre R × LABEL_SCALE, Adam, minilotes de estados con sus K candidatos.
- Política: ganancia d[a] = -(c5[a] - c5[0]) + (salida[a] - salida[0]) / LABEL_SCALE (en fracciones de Z); elige
  argmax d si supera δ, y si no, la fila 0. δ se elige con la validación (train_adv.py).
"""
import glob as _glob
import math
import os
import random

import numpy as np

from .online import (C2_DIM, FMT, G2_DIM, PAIR_TYPES, OnlineAssignEnv, augment_pair, consecutive_pairs, pair_A,
                     pair_pico, totem_times)
from .traffic import load_totem_xml

LABEL_SCALE = 100.0
KIND = "adv"
IN_DIM = G2_DIM + C2_DIM


# ------------------------------------------------------------------------------------------------ pares de entrenamiento
class TrainPairs:
    """Los pares de entrenamiento (T53): matrices y pares de 15 min que no tocan el día de prueba ni el de validación,
    con los cuatro tipos, la escala al azar y el mismo ruido por par en lo medido, lo que llega y la historia."""

    def __init__(self, totem_dir, mix, scale_range, noise, a_delay, with_hist=True, test_day="2005-01-02",
                 val_day="2005-01-09"):
        files = sorted(_glob.glob(os.path.join(totem_dir, "**", "IntraTM-*.xml"), recursive=True))
        self.times = totem_times(files)
        held = {test_day, val_day}
        self.train_t = [t for t in sorted(self.times) if t.strftime("%Y-%m-%d") not in held]
        self.cp = consecutive_pairs(self.times, test_day, val_day)["train"]
        if not self.train_t or not self.cp:
            raise ValueError("no hay matrices de entrenamiento en %s" % totem_dir)
        if len(mix) != len(PAIR_TYPES) or min(mix) < 0 or sum(mix) <= 0:
            raise ValueError("mix necesita %d pesos no negativos" % len(PAIR_TYPES))
        self.mix, self.lo, self.hi = list(mix), float(scale_range[0]), float(scale_range[1])
        self.noise, self.a_delay, self.with_hist = float(noise), float(a_delay), bool(with_hist)

    def load(self, t):
        return load_totem_xml(self.times[t])

    def sample(self, rng):
        """(tipo, nombre de la matriz, escala, medido, verdadero, historia). Reintenta si un par A sale vacío."""
        while True:
            typ = rng.choices(PAIR_TYPES, weights=self.mix)[0]
            hist = None
            if typ == "15min":
                p, t = rng.choice(self.cp)
                m, tr = self.load(p), self.load(t)
            else:
                t = rng.choice(self.train_t)
                base = self.load(t)
                if typ == "misma":
                    m, tr = base, base
                elif typ == "pico":
                    m, tr = pair_pico(base, rng)
                else:
                    pa = pair_A(base, rng, delay=self.a_delay, with_hist=self.with_hist)
                    if pa is None:
                        continue
                    m, tr = pa[0], pa[1]
                    hist = pa[3] if self.with_hist else None
            if hist is None:
                m, tr = augment_pair(m, tr, rng, self.noise)
            else:
                m, tr, hist = augment_pair(m, tr, rng, self.noise, hist)
            return typ, t.strftime(FMT), rng.uniform(self.lo, self.hi), m, tr, hist


# ------------------------------------------------------------------------------------------------ red y optimizador
class MLP:
    """Red densa con ReLU en las capas ocultas. sizes = [entrada, oculta, ..., 1]. La última capa empieza en cero."""

    def __init__(self, sizes, seed=0, dtype=np.float32):
        rng = np.random.default_rng(seed)
        self.sizes, self.dtype = [int(x) for x in sizes], dtype
        self.W, self.b = [], []
        n = len(self.sizes) - 1
        for i, (a, b) in enumerate(zip(self.sizes[:-1], self.sizes[1:])):
            std = math.sqrt(2.0 / a) if i < n - 1 else 0.0          # He; la última, en cero
            self.W.append((rng.standard_normal((b, a)) * std).astype(dtype))
            self.b.append(np.zeros(b, dtype=dtype))

    def params(self):
        return self.W + self.b

    def forward(self, X, keep=False):
        """X: (N, entrada) -> (N,). Con keep, también lo necesario para backward."""
        a = X.astype(self.dtype, copy=False)
        acts, pre = [a], []
        for i in range(len(self.W)):
            z = a @ self.W[i].T + self.b[i]
            pre.append(z)
            a = np.maximum(z, 0) if i < len(self.W) - 1 else z
            acts.append(a)
        out = a[:, 0]
        return (out, (acts, pre)) if keep else out

    def backward(self, cache, dout):
        """dout: (N,) = dL/dsalida -> (gradientes de W, gradientes de b), en el orden de params()."""
        acts, pre = cache
        g = dout.astype(self.dtype, copy=False)[:, None]
        gW, gb = [None] * len(self.W), [None] * len(self.W)
        for i in range(len(self.W) - 1, -1, -1):
            if i < len(self.W) - 1:
                g = g * (pre[i] > 0)
            gW[i] = g.T @ acts[i]
            gb[i] = g.sum(axis=0)
            if i > 0:
                g = g @ self.W[i]
        return gW + gb

    def to_arrays(self):
        out = {"n_layers": np.array(len(self.W)), "sizes": np.array(self.sizes)}
        for i, (w, b) in enumerate(zip(self.W, self.b)):
            out["W%d" % i], out["b%d" % i] = w, b
        return out

    @classmethod
    def from_arrays(cls, z):
        m = cls.__new__(cls)
        n = int(z["n_layers"])
        m.sizes, m.dtype = [int(x) for x in z["sizes"]], np.float32
        m.W = [np.array(z["W%d" % i], dtype=np.float32) for i in range(n)]
        m.b = [np.array(z["b%d" % i], dtype=np.float32) for i in range(n)]
        return m


class Adam:
    """Adam (Kingma y Ba, 2015) sobre una lista de arreglos que se actualizan en el lugar; recorte por norma global."""

    def __init__(self, params, lr=1e-3, b1=0.9, b2=0.999, eps=1e-8, clip=10.0):
        self.p, self.lr, self.b1, self.b2, self.eps, self.clip = params, lr, b1, b2, eps, clip
        self.m = [np.zeros_like(x) for x in params]
        self.v = [np.zeros_like(x) for x in params]
        self.t = 0

    def step(self, grads):
        norm = math.sqrt(sum(float((g.astype(np.float64) ** 2).sum()) for g in grads))
        k = min(1.0, self.clip / (norm + 1e-12))
        self.t += 1
        c1, c2 = 1 - self.b1 ** self.t, 1 - self.b2 ** self.t
        for p, g, m, v in zip(self.p, grads, self.m, self.v):
            g = g * k
            m *= self.b1
            m += (1 - self.b1) * g
            v *= self.b2
            v += (1 - self.b2) * g * g
            p -= (self.lr * (m / c1) / (np.sqrt(v / c2) + self.eps)).astype(p.dtype)
        return norm


def huber(e):
    """(pérdida media, dL/de) de Huber con umbral 1."""
    a = np.abs(e)
    loss = np.where(a <= 1.0, 0.5 * e * e, a - 0.5)
    return float(loss.mean()), np.clip(e, -1.0, 1.0) / e.size


def rows(glob, cand):
    """Entradas de la red: (S, G2) y (S, K, C2) -> (S*K, G2 + C2)."""
    S, K, _ = cand.shape
    return np.concatenate([np.repeat(glob[:, None, :], K, axis=1), cand], axis=2).reshape(S * K, -1)


# ------------------------------------------------------------------------------------------------ evaluador
def save_model(path, mlp, delta, meta):
    np.savez(path, kind=np.array(KIND), label_scale=np.array(LABEL_SCALE), delta=np.array(float(delta)),
             **{k: np.array(v) for k, v in meta.items()}, **mlp.to_arrays())


class AdvScorer:
    """La política del método (d) sobre la observación 2 (la usan la evaluación y el controlador)."""

    def __init__(self, path, delta=None):
        z = np.load(path, allow_pickle=False)
        if str(z["kind"]) != KIND:
            raise ValueError("%s no es un modelo del método (d)" % path)
        self.mlp = MLP.from_arrays(z)
        self.ls = float(z["label_scale"])
        self.delta = float(z["delta"]) if delta is None else float(delta)

    def gains(self, obs):
        """Ganancia estimada de cada fila frente a la fila 0, en fracciones de Z (la fila 0 da 0)."""
        c5 = obs["cand"][:, 5].astype(np.float64)
        x = np.concatenate([np.repeat(obs["glob"][None, :], obs["cand"].shape[0], axis=0), obs["cand"]], axis=1)
        out = self.mlp.forward(x).astype(np.float64)
        return -(c5 - c5[0]) + (out - out[0]) / self.ls

    def act(self, obs):
        d = self.gains(obs)
        a = int(np.argmax(d))
        return a if d[a] > self.delta else 0


def load_scorer(path):
    """El evaluador que corresponde al .npz: AdvScorer (método d) o NumpyScorer (DQN)."""
    from .online import NumpyScorer
    z = np.load(path, allow_pickle=False)
    kind = str(z["kind"]) if "kind" in z.files else "dqn"
    return AdvScorer(path) if kind == KIND else NumpyScorer(path)


# ------------------------------------------------------------------------------------------------ etiquetas
def label_episode(env, obs, rng, n_states, eps, completion=None):
    """Recorre un episodio desde su primera observación y etiqueta hasta n_states estados del agente, elegidos al
    azar. completion: la política de completar (None = la base). La política que recorre es la de completar, con
    probabilidad eps de una fila al azar entre las K (para variar los estados). Devuelve listas de (glob, cand, R, A, i)."""
    out = []
    n_ctrl = env.n_ctrl
    picks = set(rng.sample(range(n_ctrl), min(n_states, n_ctrl)))
    while obs is not None and env.i < n_ctrl:
        k = obs["cand"].shape[0]
        if env.i in picks and k > 1:
            G = np.empty(k)
            for a in range(k):
                c = env.clone()
                r = c.take(a)
                G[a] = r + (c.rollout_base() if completion is None else c.rollout_policy(completion))
            A = G - G[0]
            c5 = obs["cand"][:, 5].astype(np.float64)
            out.append((obs["glob"].copy(), obs["cand"].copy(), A + (c5 - c5[0]), A, env.i))
        if rng.random() < eps:
            a = rng.randrange(k)
        else:
            a = 0 if completion is None else completion(obs)
        obs, _, _, _ = env.step(a)
    return out


def generate_shard(args):
    """Un proceso del generador: (id, configuración, episodios, semilla, archivo de salida) -> resumen. Escribe un .npz
    con glob (S, G2), cand (S, K, C2), R y A (S, K) y meta (S, 5): episodio, tipo, escala, índice de la decisión,
    decisiones del agente en el episodio."""
    wid, cfg, n_episodes, seed, out_path = args
    from .net import Network
    net = Network(cfg["sdn"])
    pairs = TrainPairs(cfg["totem"], cfg["mix"], cfg["scale_range"], cfg["noise"], cfg["a_delay"], True)
    completion = None if cfg["policy"] == "base" else AdvScorer(cfg["policy"]).act
    rng = random.Random(seed)
    G, Cc, R, A, M = [], [], [], [], []
    for ep in range(n_episodes):
        while True:
            typ, _, sc, m, tr, hist = pairs.sample(rng)
            env = OnlineAssignEnv(net, scale=sc, hop_penalty=cfg["hop_penalty"], background=cfg["background"],
                                  control_frac=cfg["control_frac"], reward_norm=True, obs_version=2, topk=cfg["topk"])
            obs = env.reset_pair(m, tr, hist)
            if obs is not None:
                break
        for g, c, r, a, i in label_episode(env, obs, rng, cfg["states_per_episode"], cfg["eps"], completion):
            G.append(g)
            Cc.append(c)
            R.append(r)
            A.append(a)
            M.append((ep, PAIR_TYPES.index(typ), sc, i, env.n_ctrl))
    np.savez(out_path, glob=np.array(G, dtype=np.float32).reshape(-1, G2_DIM),
             cand=np.array(Cc, dtype=np.float32).reshape(-1, cfg["topk"], C2_DIM),
             R=np.array(R, dtype=np.float32).reshape(-1, cfg["topk"]), A=np.array(A, dtype=np.float64).reshape(-1, cfg["topk"]),
             meta=np.array(M, dtype=np.float64).reshape(-1, 5), worker=np.array(wid), seed=np.array(seed))
    return {"worker": wid, "episodes": n_episodes, "states": len(G)}


def load_shards(dirs):
    """Une los .npz de uno o más directorios del generador. Devuelve (glob, cand, R, A, meta, grupo), con grupo un
    identificador de episodio único entre procesos y rondas (para separar entrenamiento y validación por episodio)."""
    parts = []
    for d in dirs:
        for f in sorted(_glob.glob(os.path.join(d, "shard_*.npz"))):
            parts.append(np.load(f))
    if not parts:
        raise ValueError("no hay datos en %s" % ", ".join(dirs))
    cat = lambda k: np.concatenate([p[k] for p in parts], axis=0)  # noqa: E731
    group = np.concatenate([p["meta"][:, 0].astype(np.int64) + (j << 32) for j, p in enumerate(parts)])
    return cat("glob"), cat("cand"), cat("R"), cat("A"), cat("meta"), group


def train(glob, cand, R, group, hidden=64, epochs=60, lr=1e-3, batch=256, val_frac=0.1, patience=6, seed=0, log=None):
    """Entrena la red sobre R × LABEL_SCALE. Separa por episodio (val_frac de los episodios para validar la pérdida) y
    se queda con los pesos de menor pérdida de validación. Devuelve (red, historia [(época, pérdida ent., pérdida val.)])."""
    rng = np.random.default_rng(seed)
    ug = np.unique(group)
    is_val = np.isin(group, rng.choice(ug, size=max(1, int(round(val_frac * len(ug)))), replace=False))
    tr_idx, va_idx = np.nonzero(~is_val)[0], np.nonzero(is_val)[0]
    Y = (R * LABEL_SCALE).astype(np.float32)
    mlp = MLP([IN_DIM, hidden, hidden, 1], seed=seed)
    opt = Adam(mlp.params(), lr=lr)

    def val_loss():
        if len(va_idx) == 0:
            return float("nan")
        tot, n = 0.0, 0
        for j in range(0, len(va_idx), 4096):
            ii = va_idx[j:j + 4096]
            pred = mlp.forward(rows(glob[ii], cand[ii]))
            loss, _ = huber(pred - Y[ii].reshape(-1))
            tot += loss * len(ii)
            n += len(ii)
        return tot / n

    best = (val_loss(), [w.copy() for w in mlp.params()], 0)
    hist = [(0, float("nan"), best[0])]
    for ep in range(1, epochs + 1):
        perm = rng.permutation(tr_idx)
        tl, nb = 0.0, 0
        for j in range(0, len(perm), batch):
            ii = perm[j:j + batch]
            pred, cache = mlp.forward(rows(glob[ii], cand[ii]), keep=True)
            loss, dl = huber(pred - Y[ii].reshape(-1))
            opt.step(mlp.backward(cache, dl))
            tl += loss
            nb += 1
        vl = val_loss()
        hist.append((ep, tl / max(1, nb), vl))
        if log:
            log("época %d: pérdida de entrenamiento %.6f, de validación %.6f" % (ep, tl / max(1, nb), vl))
        if vl < best[0] - 1e-9:
            best = (vl, [w.copy() for w in mlp.params()], ep)
        elif ep - best[2] >= patience:
            break
    for p, w in zip(mlp.params(), best[1]):
        p[...] = w
    return mlp, hist, best[2]
