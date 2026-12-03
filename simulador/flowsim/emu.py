"""Lectura de una corrida de emulación (carpeta de run_drsir.sh) para comparar con el simulador.
Solo lee. Los tiempos se pasan a segundos desde el lanzamiento del primer cliente (client_01)."""
import csv
import glob
import json
import os
import re


class Run:
    def __init__(self, run_dir):
        self.dir = run_dir.rstrip("/")
        info = open(os.path.join(self.dir, "run_info.txt")).read()
        g = lambda pat, d: (re.search(pat, info).group(1).strip() if re.search(pat, info) else d)
        self.matrix = g(r"matriz:\s+(\S+)", None)
        self.policy = g(r"política:\s+(\S+)", "drsir")
        self.scenario = g(r"escenario:\s+(\S+)", "A")
        self.scale = float(g(r"escala:\s+(\S+)", "1"))
        self.install = g(r"ajustes:.*INSTALL=(\S+)", "orig")
        m = re.search(r"flujos de (\d+) s", info)
        self.b_duration = float(m.group(1)) if m else 180.0
        self.events = []
        for line in open(os.path.join(self.dir, "logs/events.tsv")):
            t, src, msg = line.rstrip("\n").split("\t", 2)
            self.events.append((float(t), src, msg))
        self.t0 = self._ev(r"client_01 launched")
        self.t_end = self._ev(r"ended in:")
        self.launch = {}
        for t, _, msg in self.events:
            m = re.match(r"client_(\d+) launched", msg)
            if m:
                self.launch[int(m.group(1))] = t - self.t0
        regs = []
        rl = os.path.join(self.dir, "logs/ryu.log")
        if os.path.exists(rl):
            for x in re.findall(r"Datapath registered: (\d+)", open(rl, errors="replace").read()):
                if int(x) not in regs:
                    regs.append(int(x))
        self.reg_order = regs if len(regs) == 23 else list(range(1, 24))

    def _ev(self, pat):
        for t, _, msg in self.events:
            if re.search(pat, msg):
                return t
        return None

    def decisions(self):
        """[(t, {(s, d): camino})] de history/drl_paths/NNN_<epoch>.json, en segundos desde client_01."""
        out = []
        for fn in sorted(glob.glob(os.path.join(self.dir, "history/drl_paths/*.json"))):
            ts = float(os.path.basename(fn).split("_", 1)[1][:-5])
            dp = json.load(open(fn))
            out.append((ts - self.t0, {(int(s), int(d)): list(map(int, dp[s][d][0])) for s in dp for d in dp[s]}))
        return out

    def photos(self):
        """[(t, n, {(u, v): used_bw bit/s}, filas)] de Metrics/, ordenadas por tiempo (mtime del archivo)."""
        out = []
        for fn in glob.glob(os.path.join(self.dir, "Metrics/*_net_metrics.csv")):
            rows = list(csv.DictReader(open(fn)))
            used = {tuple(sorted((int(r["node1"]), int(r["node2"])))): float(r["used_bw"]) for r in rows}
            out.append((os.path.getmtime(fn) - self.t0, int(os.path.basename(fn).split("_")[0]), used, rows))
        out.sort()
        return out

    def with_traffic(self, t):
        """El mismo criterio que analyze_run.py para "foto con tráfico"."""
        return t > 0 and (t - 11 < (self.t_end - self.t0) + 2)
