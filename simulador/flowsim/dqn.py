"""DQN del sistema propio (propuesta v0.4, §4.2). Necesita PyTorch (entorno nuevo con GPU, P10/T9).

- Una misma red pequeña puntúa cada candidato: Q(s, a) = f([glob, cand_a]). Así no depende del orden
  de los caminos y sirve para cualquier número de candidatos.
- Double DQN: la red en línea elige la acción siguiente y la red objetivo la evalúa.
- La red objetivo se sincroniza cada `sync_every` pasos (copia de los pesos).
- Memoria de experiencias uniforme y circular (replay.py, 0.3). Exploración epsilon-greedy con decaimiento lineal.
- El agente NO se reinicia: se entrena a lo largo de muchas matrices y se guarda (state_dict).
- flowsim 0.5, q_form="afterstate": Q(s, a) = r(s, a) + gamma * g(s, a). La recompensa inmediata de cada candidato
  se conoce exacta (cand[:, 5] es el cambio de costo; cand[:, 0] da los saltos), así que la red solo aprende g, el
  valor de lo que queda después de elegir (el "afterstate"; Sutton y Barto, 2018, §6.8). Con g plano, la política
  es la voraz; lo aprendido solo la corrige donde mirar hacia adelante paga. q_form="direct" es la red de la 0.4.
- flowsim 0.6, popart=True (configuración (c) de DD79; van Hasselt et al., 2016): la red da un valor normalizado n
  y el valor que se usa es σ·n + μ (g con afterstate, Q con la red directa). μ y σ siguen la media y la desviación
  de los objetivos de ese valor (ART: promedio simple hasta 1/t = β y después móvil con paso β); cada vez que
  cambian, la última capa de la red en línea y la de la objetivo se corrigen para que su salida no cambie (POP), y
  la pérdida se calcula sobre lo normalizado. Con popart=False todo es como en la 0.5. Un solo par (μ, σ) para
  todo el entrenamiento: no normaliza por escala de carga dentro de un episodio (eso sería un rasgo aparte).
"""
import math
import random

import numpy as np
import torch
import torch.nn as nn

from .env import C_DIM, G_DIM
from .replay import Replay


class Scorer(nn.Module):
    def __init__(self, hidden=64, in_dim=G_DIM + C_DIM):
        """in_dim: dimensión de la entrada (glob + cand); flowsim 0.7 la pasa para la observación 2."""
        super().__init__()
        self.net = nn.Sequential(nn.Linear(in_dim, hidden), nn.ReLU(),
                                 nn.Linear(hidden, hidden), nn.ReLU(), nn.Linear(hidden, 1))

    def forward(self, glob, cand):
        """glob: (B, G_DIM); cand: (B, K, C_DIM) -> Q: (B, K)."""
        b, k, _ = cand.shape
        x = torch.cat([glob.unsqueeze(1).expand(b, k, glob.shape[-1]), cand], dim=-1)
        return self.net(x).squeeze(-1)


class Agent:
    def __init__(self, device="cpu", lr=1e-3, gamma=0.99, buffer=200_000, batch=256, sync_every=2_000,
                 eps_start=1.0, eps_end=0.05, eps_steps=200_000, hidden=64, seed=0, q_form="direct",
                 hop_penalty=0.0, popart=False, popart_beta=3e-4, g_dim=G_DIM, c_dim=C_DIM):
        if q_form not in ("direct", "afterstate"):
            raise ValueError("q_form debe ser direct o afterstate")
        if not 0.0 < popart_beta < 1.0:
            raise ValueError("popart_beta debe estar entre 0 y 1")
        self.q_form, self.hop = q_form, float(hop_penalty)
        self.popart, self.pa_beta = bool(popart), float(popart_beta)
        self.pa_mu, self.pa_nu, self.pa_sigma, self.pa_n = 0.0, 1.0, 1.0, 0  # con σ = 1 y μ = 0, igual que sin PopArt
        torch.manual_seed(seed)
        random.seed(seed)
        np.random.seed(seed)
        self.dev = torch.device(device)
        self.g_dim, self.c_dim = int(g_dim), int(c_dim)
        self.q = Scorer(hidden, self.g_dim + self.c_dim).to(self.dev)
        self.tgt = Scorer(hidden, self.g_dim + self.c_dim).to(self.dev)
        self.tgt.load_state_dict(self.q.state_dict())
        self.opt = torch.optim.Adam(self.q.parameters(), lr=lr)
        self.gamma, self.batch, self.sync_every = gamma, batch, sync_every
        self.eps_start, self.eps_end, self.eps_steps = eps_start, eps_end, eps_steps
        self.mem = Replay(buffer, seed=seed)
        self.steps = 0

    def _rvec(self, c):
        """Recompensa inmediata exacta de cada candidato, la misma que da env.step: -cambio de costo - castigo por
        saltos de más respecto del candidato 0. c: (B, K, C_DIM) -> (B, K)."""
        extra = (c[..., 0] - c[..., :1, 0]) * 10.0
        return -c[..., 5] - self.hop * extra

    def _q(self, net, g, c):
        out = net(g, c)
        if self.popart:
            out = self.pa_sigma * out + self.pa_mu
        if self.q_form == "afterstate":
            return self._rvec(c) + self.gamma * out
        return out

    def eps(self):
        f = min(1.0, self.steps / float(self.eps_steps))
        return self.eps_start + f * (self.eps_end - self.eps_start)

    @torch.no_grad()
    def act(self, obs, greedy=False):
        k = obs["cand"].shape[0]
        if not greedy and random.random() < self.eps():
            return random.randrange(k)
        g = torch.as_tensor(obs["glob"], device=self.dev).unsqueeze(0)
        c = torch.as_tensor(obs["cand"], device=self.dev).unsqueeze(0)
        return int(self._q(self.q, g, c).argmax(dim=1).item())

    def remember(self, obs, a, r, nobs, done):
        self.mem.append((obs["glob"], obs["cand"], a, r,
                         None if done else nobs["glob"], None if done else nobs["cand"], done))

    def learn(self):
        self.steps += 1
        if len(self.mem) < self.batch:
            return None
        bt = self.mem.sample(self.batch)
        g = torch.as_tensor(np.stack([x[0] for x in bt]), device=self.dev)
        c = torch.as_tensor(np.stack([x[1] for x in bt]), device=self.dev)
        a = torch.as_tensor([x[2] for x in bt], device=self.dev)
        r = torch.as_tensor([x[3] for x in bt], dtype=torch.float32, device=self.dev)
        with torch.no_grad():
            target = r.clone()
            nd = [i for i, x in enumerate(bt) if not x[6]]
            if nd:
                ng = torch.as_tensor(np.stack([bt[i][4] for i in nd]), device=self.dev)
                nc = torch.as_tensor(np.stack([bt[i][5] for i in nd]), device=self.dev)
                na = self._q(self.q, ng, nc).argmax(dim=1, keepdim=True)     # Double DQN: elige la en línea
                nq = self._q(self.tgt, ng, nc).gather(1, na).squeeze(1)       # evalúa la objetivo
                target[nd] = r[nd] + self.gamma * nq
        if self.popart:
            with torch.no_grad():
                if self.q_form == "afterstate":   # objetivo del valor que da la red: g = (y - r̂(a)) / γ
                    ra = self._rvec(c).gather(1, a.unsqueeze(1)).squeeze(1)
                    yv = (target - ra) / self.gamma
                else:
                    yv = target
                self._popart_update(yv)
                ny = (yv - self.pa_mu) / self.pa_sigma
            # la pasada hacia adelante va DESPUÉS de corregir la última capa (POP): así el gradiente es el de los
            # pesos nuevos y no se modifica en el lugar un tensor que el grafo necesita
            pred = self.q(g, c).gather(1, a.unsqueeze(1)).squeeze(1)
            loss = nn.functional.smooth_l1_loss(pred, ny)
        else:
            q = self._q(self.q, g, c).gather(1, a.unsqueeze(1)).squeeze(1)
            loss = nn.functional.smooth_l1_loss(q, target)
        self.opt.zero_grad()
        loss.backward()
        nn.utils.clip_grad_norm_(self.q.parameters(), 10.0)
        self.opt.step()
        if self.steps % self.sync_every == 0:
            self.tgt.load_state_dict(self.q.state_dict())               # sincronización: copia de los pesos
        return float(loss.item())

    @torch.no_grad()
    def _popart_update(self, yv):
        """ART: actualiza μ y σ con los objetivos yv del lote. POP: corrige la última capa de las dos redes para que
        σ·n + μ no cambie: W' = W·σ/σ', b' = (σ·b + μ - μ')/σ'."""
        mu0, s0 = self.pa_mu, self.pa_sigma
        self.pa_n += 1
        b = max(self.pa_beta, 1.0 / self.pa_n)   # la primera vez, μ y ν son exactamente los del lote
        self.pa_mu = (1.0 - b) * self.pa_mu + b * float(yv.mean())
        self.pa_nu = (1.0 - b) * self.pa_nu + b * float((yv * yv).mean())
        self.pa_sigma = min(max(math.sqrt(max(self.pa_nu - self.pa_mu ** 2, 0.0)), 1e-4), 1e6)
        for net in (self.q, self.tgt):
            last = net.net[4]
            last.weight.mul_(s0 / self.pa_sigma)
            last.bias.mul_(s0).add_(mu0 - self.pa_mu).div_(self.pa_sigma)

    def _pa_state(self):
        return [self.pa_mu, self.pa_nu, self.pa_sigma, self.pa_n]

    def _pa_set(self, st_):
        self.pa_mu, self.pa_nu, self.pa_sigma, self.pa_n = float(st_[0]), float(st_[1]), float(st_[2]), int(st_[3])

    def save(self, path):
        torch.save({"q": self.q.state_dict(), "steps": self.steps, "q_form": self.q_form, "hop_penalty": self.hop,
                    "popart": self.popart, "popart_state": self._pa_state()}, path)

    def export_npz(self, path):
        """flowsim 0.6: los pesos de la red en línea en un .npz, con la forma de Q, gamma, el castigo y μ, σ de PopArt
        (0 y 1 sin PopArt), para el evaluador en NumPy (online.NumpyScorer) que usa el controlador sin PyTorch."""
        arrays = {k.replace(".", "_"): v.detach().cpu().numpy() for k, v in self.q.state_dict().items()}
        mu, sigma = (self.pa_mu, self.pa_sigma) if self.popart else (0.0, 1.0)
        np.savez(path, q_form=np.array(self.q_form), gamma=np.array(self.gamma), hop_penalty=np.array(self.hop),
                 popart_mu=np.array(mu), popart_sigma=np.array(sigma), **arrays)

    @torch.no_grad()
    def q_values(self, obs):
        """Q de cada candidato con la red en línea (para comparar con el evaluador en NumPy)."""
        g = torch.as_tensor(obs["glob"], device=self.dev).unsqueeze(0)
        c = torch.as_tensor(obs["cand"], device=self.dev).unsqueeze(0)
        return self._q(self.q, g, c)[0].cpu().numpy()

    def snapshot(self):
        """Copia de los pesos (y de μ, σ de PopArt) en memoria, para guardar el mejor punto según la validación."""
        return {"q": {k: v.detach().clone() for k, v in self.q.state_dict().items()}, "popart_state": self._pa_state()}

    def restore(self, snap):
        if "q" not in snap:  # copia de la 0.5 (solo los pesos)
            snap = {"q": snap, "popart_state": [0.0, 1.0, 1.0, 0]}
        self.q.load_state_dict(snap["q"])
        self.tgt.load_state_dict(snap["q"])
        self._pa_set(snap["popart_state"])

    def load(self, path):
        d = torch.load(path, map_location=self.dev)
        if bool(d.get("popart", False)) != self.popart:
            raise ValueError("el modelo %s se entrenó con popart=%s y este agente tiene popart=%s" % (
                path, d.get("popart", False), self.popart))
        self.q.load_state_dict(d["q"])
        self.tgt.load_state_dict(d["q"])
        self.steps = d.get("steps", 0)
        self._pa_set(d.get("popart_state", [0.0, 1.0, 1.0, 0]))
