"""Pruebas de PopArt y del agente de flowsim 0.6 (necesitan PyTorch: corren en el equipo de Manuel, en CPU).

Uso: python tools/test_popart.py <SDNapps_proac> <geant23_tm_from_iperf3.csv>

Lo esperado (escrito antes de correrlas, 24 nov): todas dicen OK, en menos de un minuto.
 1. Con μ = 0 y σ = 1 (el inicio), un agente con PopArt da exactamente la misma Q que uno sin PopArt, con la misma
    semilla, en las dos formas de Q (diferencia 0).
 2. POP conserva la salida: después de actualizar μ y σ con lotes de objetivos de media ~500 y desviación ~100, la
    Q de la red en línea y la de la objetivo no cambian (error < 1e-5 × (|μ| + σ), lo que permite float32); la
    primera vez μ y σ son los del lote; la segunda, μ es el promedio de los dos lotes (paso 1/2); y cuando 1/t ya
    es menor que β, μ se mueve exactamente un paso β. En las dos formas de Q.
 3. learn() con PopArt corre sin errores con transiciones reales del entorno y recompensas × 1000: pérdidas finitas,
    σ se adapta (> 10) y la pérdida normalizada media de los últimos 50 pasos es < 5.
 4. Sin PopArt, learn() calcula exactamente la pérdida de la versión 0.5 (la misma muestra, calculada a mano).
 5. model_best.npz con μ y σ distintos de 0 y 1: NumpyScorer da la misma Q que PyTorch (error < 1e-5 × máx(1, |Q|,
    |μ| + σ)) y la misma acción en todas las observaciones (salvo empates numéricos de esa misma escala).
 6. snapshot / restore devuelven exactamente la Q y μ, σ del momento de la copia, después de seguir aprendiendo.
 7. save / load conservan la Q y μ, σ; cargar un modelo con PopArt en un agente sin PopArt da un error claro.
 8. (flowsim 0.7) Con la observación 2 y los 5 mejores candidatos (dimensiones 9 + 8), el agente actúa, aprende con
    pérdidas finitas y NumpyScorer reproduce su Q (error relativo < 1e-5) y su acción.
"""
import copy
import math
import os
import sys
import tempfile

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import numpy as np  # noqa: E402
import torch  # noqa: E402
import torch.nn as nn  # noqa: E402
from flowsim.dqn import Agent  # noqa: E402
from flowsim.net import Network  # noqa: E402
from flowsim.online import C2_DIM, G2_DIM, NumpyScorer, OnlineAssignEnv, policy_greedy_hop  # noqa: E402
from flowsim.traffic import load_demands  # noqa: E402

SDN, TM = sys.argv[1:3]
net = Network(SDN)
HOP = 0.01
M = load_demands(TM, "IntraTM-2005-01-02-09-00")
results = []


def check(name, ok, detail=""):
    results.append(bool(ok))
    print("%-4s %s %s" % ("OK" if ok else "FALLA", name, detail), flush=True)


def observations(scale=2.0, n=200):
    env = OnlineAssignEnv(net, scale=scale, hop_penalty=HOP)
    obs, out, pol = env.reset_pair(M, M), [], policy_greedy_hop(HOP)
    while obs is not None and len(out) < n:
        out.append(obs)
        obs, _, _, _ = env.step(pol(obs))
    return out


def transitions(scale, mult):
    """Transiciones reales (la voraz con 30 % de acciones al azar) con la recompensa multiplicada por mult."""
    rng = np.random.default_rng(0)
    env = OnlineAssignEnv(net, scale=scale, hop_penalty=HOP)
    pol, out = policy_greedy_hop(HOP), []
    for _ in range(2):
        obs = env.reset_pair(M, M)
        while obs is not None:
            a = pol(obs) if rng.random() > 0.3 else int(rng.integers(obs["cand"].shape[0]))
            nobs, r, done, _ = env.step(a)
            out.append((obs, a, r * mult, nobs, done))
            obs = nobs
    return out


def qmat(agent, obs_list, net_name="q"):
    nt = getattr(agent, net_name)
    with torch.no_grad():
        return np.stack([agent._q(nt, torch.as_tensor(o["glob"]).unsqueeze(0), torch.as_tensor(o["cand"]).unsqueeze(0))[0].numpy()
                         for o in obs_list])


def rel(a, b, scale=1.0):
    """Error relativo con la escala de float32: |a - b| / máx(1, |b|, scale), con scale = |μ| + σ."""
    return float(np.max(np.abs(a - b) / np.maximum(max(1.0, scale), np.abs(b))))


OBS = observations()

# 1. inicio: igual que sin PopArt
d1 = 0.0
for qf in ("afterstate", "direct"):
    a0 = Agent(seed=1, q_form=qf, hop_penalty=HOP)
    a1 = Agent(seed=1, q_form=qf, hop_penalty=HOP, popart=True)
    d1 = max(d1, float(np.max(np.abs(qmat(a0, OBS) - qmat(a1, OBS)))))
check("1. con μ = 0 y σ = 1, igual que sin PopArt", d1 == 0.0, "(diferencia máxima %.1e)" % d1)

# 2. POP conserva la salida
ok2, det2 = True, []
for qf in ("afterstate", "direct"):
    ag = Agent(seed=2, q_form=qf, hop_penalty=HOP, popart=True, popart_beta=0.01)
    before_q, before_t = qmat(ag, OBS, "q"), qmat(ag, OBS, "tgt")
    g = torch.Generator().manual_seed(0)
    y1 = 500.0 + 100.0 * torch.randn(256, generator=g)
    ag._popart_update(y1)
    sc = abs(ag.pa_mu) + ag.pa_sigma
    e1 = max(rel(qmat(ag, OBS, "q"), before_q, sc), rel(qmat(ag, OBS, "tgt"), before_t, sc))
    first = abs(ag.pa_mu - float(y1.mean())) < 1e-6 and abs(ag.pa_sigma - float(y1.std(unbiased=False))) < 1e-2
    mid_q, mid_t, mu1 = qmat(ag, OBS, "q"), qmat(ag, OBS, "tgt"), ag.pa_mu
    y2 = 400.0 + 80.0 * torch.randn(256, generator=g)
    ag._popart_update(y2)                    # t = 2: paso 1/2 (promedio de los dos lotes)
    sc = abs(ag.pa_mu) + ag.pa_sigma
    e2 = max(rel(qmat(ag, OBS, "q"), mid_q, sc), rel(qmat(ag, OBS, "tgt"), mid_t, sc))
    half = abs(ag.pa_mu - (0.5 * mu1 + 0.5 * float(y2.mean()))) < 1e-9 * max(1.0, abs(mu1))
    for _ in range(148):                     # hasta t = 150: 1/t < β = 0,01 a partir de t = 101
        ag._popart_update(450.0 + 90.0 * torch.randn(256, generator=g))
    pre_q, pre_t, mu_old = qmat(ag, OBS, "q"), qmat(ag, OBS, "tgt"), ag.pa_mu
    y3 = 300.0 + 50.0 * torch.randn(256, generator=g)
    ag._popart_update(y3)                    # t = 151: paso β
    sc = abs(ag.pa_mu) + ag.pa_sigma
    e3 = max(rel(qmat(ag, OBS, "q"), pre_q, sc), rel(qmat(ag, OBS, "tgt"), pre_t, sc))
    beta_step = abs(ag.pa_mu - (0.99 * mu_old + 0.01 * float(y3.mean()))) < 1e-9 * max(1.0, abs(mu_old))
    ok2 = ok2 and max(e1, e2, e3) < 1e-5 and first and half and beta_step
    det2.append("%s: errores %.1e, %.1e, %.1e; μ %.2f σ %.2f; primer lote %s, paso 1/2 %s, paso β %s" % (
        qf, e1, e2, e3, ag.pa_mu, ag.pa_sigma, first, half, beta_step))
check("2. POP conserva la salida de las dos redes", ok2, "(" + "; ".join(det2) + ")")

# 3. learn() con PopArt y recompensas grandes
TR = transitions(2.0, 1000.0)
ag = Agent(seed=3, q_form="afterstate", hop_penalty=HOP, popart=True, batch=64, sync_every=100)
for o, a, r, no, dn in TR:
    ag.remember(o, a, r, no, dn)
losses = []
for _ in range(400):
    lv = ag.learn()
    if lv is not None:
        losses.append(lv)
fin = all(math.isfinite(x) for x in losses)
tail = float(np.mean(losses[-50:]))
check("3. learn() con PopArt y recompensas × 1000", fin and ag.pa_sigma > 10 and tail < 5,
      "(%d transiciones; %d pasos; μ %.1f, σ %.1f; pérdida media de los últimos 50 %.3f)" % (
          len(TR), len(losses), ag.pa_mu, ag.pa_sigma, tail))

# 4. sin PopArt, la pérdida de la 0.5
TR1 = transitions(1.0, 1.0)
ag4 = Agent(seed=4, q_form="afterstate", hop_penalty=HOP, batch=64)
for o, a, r, no, dn in TR1:
    ag4.remember(o, a, r, no, dn)
for _ in range(20):
    ag4.learn()
twin = copy.deepcopy(ag4)
got = ag4.learn()
bt = twin.mem.sample(twin.batch)
gg = torch.as_tensor(np.stack([x[0] for x in bt]))
cc = torch.as_tensor(np.stack([x[1] for x in bt]))
aa = torch.as_tensor([x[2] for x in bt])
rr = torch.as_tensor([x[3] for x in bt], dtype=torch.float32)
q = twin._q(twin.q, gg, cc).gather(1, aa.unsqueeze(1)).squeeze(1)
with torch.no_grad():
    target = rr.clone()
    nd = [i for i, x in enumerate(bt) if not x[6]]
    ng = torch.as_tensor(np.stack([bt[i][4] for i in nd]))
    nc = torch.as_tensor(np.stack([bt[i][5] for i in nd]))
    na = twin._q(twin.q, ng, nc).argmax(dim=1, keepdim=True)
    target[nd] = rr[nd] + twin.gamma * twin._q(twin.tgt, ng, nc).gather(1, na).squeeze(1)
want = float(nn.functional.smooth_l1_loss(q, target).item())
check("4. sin PopArt, la pérdida de la 0.5", abs(got - want) <= 1e-6 * max(1.0, abs(want)),
      "(learn() %.8f; a mano %.8f)" % (got, want))

# 5. .npz con μ, σ y NumpyScorer
with tempfile.TemporaryDirectory() as d:
    p = os.path.join(d, "m.npz")
    ag.export_npz(p)
    ns = NumpyScorer(p)
    qt = qmat(ag, OBS)
    qn = np.stack([ns.q(o) for o in OBS])
    sc = abs(ag.pa_mu) + ag.pa_sigma
    e5 = rel(qn, qt, sc)
    diff = sum(1 for i in range(len(OBS)) if int(np.argmax(qt[i])) != int(np.argmax(qn[i]))
               and np.sort(qt[i])[-1] - np.sort(qt[i])[-2] >= 1e-5 * max(1.0, sc, abs(qt[i]).max()))
check("5. NumpyScorer con μ y σ de PopArt", e5 < 1e-5 and diff == 0 and abs(ns.mu - ag.pa_mu) < 1e-9,
      "(%d observaciones; error relativo %.1e; acciones distintas fuera de empate %d; μ %.2f σ %.2f)" % (
          len(OBS), e5, diff, ns.mu, ns.sigma))

# 6. snapshot / restore
snap, q_snap, st_snap = ag.snapshot(), qmat(ag, OBS), ag._pa_state()
for _ in range(50):
    ag.learn()
moved = float(np.max(np.abs(qmat(ag, OBS) - q_snap)))
ag.restore(snap)
e6 = float(np.max(np.abs(qmat(ag, OBS) - q_snap)))
check("6. snapshot / restore", moved > 0 and e6 == 0.0 and ag._pa_state() == st_snap,
      "(después de aprender, la Q cambió %.2e; después de restaurar, diferencia %.1e)" % (moved, e6))

# 7. save / load
with tempfile.TemporaryDirectory() as d:
    p = os.path.join(d, "m.pt")
    ag.save(p)
    b = Agent(seed=9, q_form="afterstate", hop_penalty=HOP, popart=True)
    b.load(p)
    e7 = float(np.max(np.abs(qmat(b, OBS) - qmat(ag, OBS))))
    try:
        Agent(seed=9, q_form="afterstate", hop_penalty=HOP).load(p)
        refused = False
    except ValueError:
        refused = True
check("7. save / load", e7 == 0.0 and b._pa_state() == ag._pa_state() and refused,
      "(diferencia %.1e; sin PopArt se rechaza: %s)" % (e7, refused))

# 8. observación 2 (flowsim 0.7)
env8 = OnlineAssignEnv(net, scale=2.0, hop_penalty=HOP, reward_norm=True, obs_version=2, topk=5, control_frac=0.9)
ag8 = Agent(seed=8, q_form="afterstate", hop_penalty=0.0, g_dim=G2_DIM, c_dim=C2_DIM, batch=32)
o8, obs8 = env8.reset_pair(M, M), []
while o8 is not None:
    obs8.append(o8)
    a8 = ag8.act(o8)
    n8, r8, d8, _ = env8.step(a8)
    ag8.remember(o8, a8, r8, n8, d8)
    o8 = n8
l8 = [x for x in (ag8.learn() for _ in range(60)) if x is not None]
with tempfile.TemporaryDirectory() as d:
    p8 = os.path.join(d, "m8.npz")
    ag8.export_npz(p8)
    ns8 = NumpyScorer(p8)
    e8 = max(rel(ns8.q(o), ag8.q_values(o)) for o in obs8)
    same8 = all(int(np.argmax(ns8.q(o))) == int(np.argmax(ag8.q_values(o))) for o in obs8)
check("8. observación 2 con 5 candidatos", len(l8) > 0 and all(math.isfinite(x) for x in l8) and e8 < 1e-5 and same8,
      "(%d decisiones; %d pasos de aprendizaje; error relativo de Q %.1e; misma acción: %s)" % (len(obs8), len(l8), e8, same8))

print("\nPyTorch %s; %d de %d pruebas OK" % (torch.__version__, sum(results), len(results)))
sys.exit(0 if all(results) else 1)
