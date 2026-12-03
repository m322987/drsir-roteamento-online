"""Pruebas del método (d) (flowsim 0.7, adv.py). Solo NumPy.

Uso: python3 -I tools/test_adv.py <SDNapps_proac> <geant23_tm_from_iperf3.csv> <carpeta TOTEM>

Lo esperado (escrito antes de correrlas, 24 nov): todas OK.
 1. El gradiente de la red (float64) coincide con diferencias finitas centradas (error relativo máximo < 1e-6).
 2. Entrenar con datos sintéticos baja la pérdida de validación a menos del 10 % de la inicial.
 3. Con la red en cero, AdvScorer elige siempre la fila 0 y el resultado es exactamente la voraz en línea (mismas
    rutas y costo) en misma, 15min, A y pico, a 2×.
 4. Las etiquetas coinciden con una evaluación independiente: recorrer el episodio desde cero con step(), elegir el
    candidato y seguir con la base hasta el final (error < 1e-9 de Z); la ventaja de la fila 0 es exactamente 0.
 5. El generador es determinista: la misma semilla da los mismos datos; otra semilla, otros.
 6. AdvScorer: la ganancia de la fila 0 es 0, y con un δ enorme la política es la fila 0.
"""
import os
import random
import sys
import tempfile

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from flowsim.adv import (IN_DIM, MLP, AdvScorer, generate_shard, huber, label_episode, load_shards,  # noqa: E402
                         save_model, train)
from flowsim.net import Network  # noqa: E402
from flowsim.online import C2_DIM, G2_DIM, OnlineAssignEnv, pair_A, pair_pico, policy_greedy_hop, run_pair  # noqa: E402
from flowsim.traffic import load_demands  # noqa: E402

SDN, TM, TOT = sys.argv[1:4]
net = Network(SDN)
HOP = 0.01
M09 = load_demands(TM, "IntraTM-2005-01-02-09-00")
M13 = load_demands(TM, "IntraTM-2005-01-02-13-00")
KW = dict(reward_norm=True, obs_version=2, topk=5, control_frac=0.9)
results = []


def check(name, ok, detail=""):
    results.append(bool(ok))
    print("%-4s %s %s" % ("OK" if ok else "FALLA", name, detail), flush=True)


# 1. gradiente
rng = np.random.default_rng(1)
m = MLP([6, 5, 4, 1], seed=3, dtype=np.float64)
m.W[-1] = rng.standard_normal(m.W[-1].shape)
m.b[-1] = rng.standard_normal(m.b[-1].shape)
X = rng.standard_normal((7, 6))
Y = rng.standard_normal(7) * 2.0


def loss_of():
    return huber(m.forward(X) - Y)[0]


out, cache = m.forward(X, keep=True)
_, dl = huber(out - Y)
grads = m.backward(cache, dl)
worst = 0.0
for p, g in zip(m.params(), grads):
    for idx in np.ndindex(p.shape):
        old = p[idx]
        p[idx] = old + 1e-6
        lp = loss_of()
        p[idx] = old - 1e-6
        lm = loss_of()
        p[idx] = old
        num = (lp - lm) / 2e-6
        worst = max(worst, abs(num - g[idx]) / max(1e-6, abs(num) + abs(g[idx])))
check("1. gradiente frente a diferencias finitas", worst < 1e-6, "(error relativo máximo %.1e)" % worst)

# 2. entrenamiento con datos sintéticos
S, K = 3000, 5
g_ = rng.standard_normal((S, G2_DIM)).astype(np.float32)
c_ = rng.standard_normal((S, K, C2_DIM)).astype(np.float32)
target = (np.tanh(c_[:, :, 0] - 0.5 * c_[:, :, 3]) * 0.3 + 0.1 * g_[:, None, 1]) / 100.0
grp = np.arange(S)
mlp, hist, be = train(g_, c_, target.astype(np.float32), grp, epochs=40, seed=0)
check("2. entrenamiento con datos sintéticos", hist[-1][2] < 0.1 * hist[0][2] and np.isfinite(hist[-1][2]),
      "(pérdida de validación %.5f -> %.5f; mejor época %d)" % (hist[0][2], min(h[2] for h in hist), be))

# 3. red en cero = voraz en línea
with tempfile.TemporaryDirectory() as d:
    p0 = os.path.join(d, "z.npz")
    save_model(p0, MLP([IN_DIM, 64, 64, 1], seed=0), 0.0, {"topk": 5})
    sc0 = AdvScorer(p0)
    ok3, det3 = True, []
    for lab, (mm, tt, hh) in (("misma", (M09, M09, None)), ("15min", (M13, M09, None)),
                              ("A", pair_A(M13, random.Random(5), delay=2.0, with_hist=True)[0:2] + (pair_A(
                                  M13, random.Random(5), delay=2.0, with_hist=True)[3],)),
                              ("pico", pair_pico(M09, random.Random(4)) + (None,))):
        ea = OnlineAssignEnv(net, scale=2.0, hop_penalty=HOP)
        eb = OnlineAssignEnv(net, scale=2.0, hop_penalty=HOP, **KW)
        ra = run_pair(ea, policy_greedy_hop(HOP), mm, tt)
        rb = run_pair(eb, sc0.act, mm, tt, hh)
        same = ea.routing == eb.routing and ra["cost"] == rb["cost"]
        ok3 &= same
        det3.append("%s %s" % (lab, "igual" if same else "DISTINTO"))
check("3. red en cero = voraz en línea", ok3, "(" + ", ".join(det3) + ")")

# 4. etiquetas frente a una evaluación independiente con step()
pa = pair_A(M13, random.Random(7), delay=2.0, with_hist=True)
ok4, n4, worst4, zero0 = True, 0, 0.0, True
for lab, (mm, tt, hh, sc_) in (("A", (pa[0], pa[1], pa[3], 2.0)), ("15min", (M13, M09, None, 2.5))):
    env = OnlineAssignEnv(net, scale=sc_, hop_penalty=HOP, **KW)
    obs = env.reset_pair(mm, tt, hh)
    n_states = env.n_ctrl if lab == "A" else 4
    labs = label_episode(env, obs, random.Random(3), n_states, eps=0.0)
    for _, _, _, A, i in labs:
        zero0 &= A[0] == 0.0
        for a in range(len(A)):
            e = OnlineAssignEnv(net, scale=sc_, hop_penalty=HOP, **KW)
            o = e.reset_pair(mm, tt, hh)
            for _ in range(i):
                o, _, _, _ = e.step(0)
            g = 0.0
            o, r, done, _ = e.step(a)
            g += r
            while not done:
                o, r, done, _ = e.step(0)
                g += r
            if a == 0:
                g0 = g
            else:
                worst4 = max(worst4, abs((g - g0) - A[a]))
            n4 += 1
check("4. etiquetas frente a una evaluación con step()", n4 > 0 and worst4 < 1e-9 and zero0,
      "(%d candidatos; diferencia máxima %.1e de Z; fila 0 en exactamente 0: %s)" % (n4, worst4, zero0))

# 5. generador determinista
cfg = {"sdn": SDN, "totem": TOT, "policy": "base", "mix": [1, 1, 1, 1], "scale_range": [0.8, 3.0], "noise": 0.3,
       "a_delay": 2.0, "hop_penalty": HOP, "background": "capacity", "control_frac": 0.9, "topk": 5,
       "states_per_episode": 3, "eps": 0.1}
with tempfile.TemporaryDirectory() as d:
    for name, seed in (("a", 11), ("b", 11), ("c", 12)):
        os.makedirs(os.path.join(d, name))
        generate_shard((0, cfg, 3, seed, os.path.join(d, name, "shard_00.npz")))
    A_, B_, C_ = (load_shards([os.path.join(d, x)]) for x in "abc")
    same = all(np.array_equal(x, y) for x, y in zip(A_[:5], B_[:5]))
    other = not (A_[0].shape == C_[0].shape and np.array_equal(A_[0], C_[0]))
check("5. generador determinista", same and other and len(A_[0]) > 0 and bool((A_[3][:, 0] == 0).all()),
      "(misma semilla, mismos datos: %s; otra semilla, otros: %s; %d estados; filas 0 en 0: %s)" % (
          same, other, len(A_[0]), bool((A_[3][:, 0] == 0).all())))

# 6. AdvScorer: fila 0 en 0 y δ enorme
with tempfile.TemporaryDirectory() as d:
    p1 = os.path.join(d, "r.npz")
    mm_ = MLP([IN_DIM, 64, 64, 1], seed=5)
    mm_.W[-1] = np.random.default_rng(2).standard_normal(mm_.W[-1].shape).astype(np.float32)
    save_model(p1, mm_, 1e9, {"topk": 5})
    s1 = AdvScorer(p1)
    env = OnlineAssignEnv(net, scale=2.0, hop_penalty=HOP, **KW)
    o = env.reset_pair(M09, M09)
    g0, acts = [], []
    while o is not None:
        g0.append(s1.gains(o)[0])
        acts.append(s1.act(o))
        o, _, _, _ = env.step(acts[-1])
check("6. AdvScorer: fila 0 en 0 y δ enorme", max(abs(x) for x in g0) == 0.0 and set(acts) == {0},
      "(%d decisiones; ganancia de la fila 0: %g; acciones: %s)" % (len(acts), max(abs(x) for x in g0), sorted(set(acts))))

print("\n%d de %d pruebas OK" % (sum(results), len(results)))
sys.exit(0 if all(results) else 1)
