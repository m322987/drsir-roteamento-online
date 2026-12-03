"""Pruebas del lazo del sistema propio sin Ryu ni Mininet (v2.8, fase 3): online_runner.py, own_install.py (rama
drsir-ajustes) y loop_check.py, con una medición y un controlador falsos que escriben y leen los mismos archivos.

Uso (en el entorno drsir-rl, desde ~/masters/drsir/tools):
  python3 -I test_online_loop.py <SDNapps_proac en drsir-ajustes, con own_install.py> <geant23_tm_from_iperf3.csv> \\
      <carpeta de flowsim> [<modelo (d) .npz>]

Lo esperado (escrito antes, 25 nov): todas dicen OK.
- --initial escribe el camino por capacidad para los 506 pares, y own_install lo instala apenas la red está lista
  (no antes: sin los 23 switches o sin enlaces no instala).
- Con una demanda fija de B (la matriz de las 09 a 2×), el primer ciclo cambia desde el camino por capacidad y los
  demás se mantienen (umbral de 1 %); own_install instala una sola vez cada archivo nuevo.
- online_runner deja lo que deja el agente de DRSIR: los ciclos pedidos, stretch/, "**k**time remaining" y
  episode_info.txt; y online/cycles.csv y decisions/.
- loop_check: la réplica fuera de línea es idéntica en todos los ciclos; lo instalado coincide en el 100 % de los
  pares; la primera instalación es el camino por capacidad; todo el lazo da 100 % frente al oráculo (aquí lo medido
  es la matriz por 1502/1460); 20 de 20 caminos reconstruidos desde tablas de flujos.
- Con la IPA en línea (el modelo de la noche), el lazo corre y registra los desvíos.
- Sin medición, tres ciclos seguidos sin ronda nueva terminan con error.
- v2.9 (DD98), con la 2.ª parte del parche del repositorio: wait_port_stats espera a los 23 switches, hasta 1 s; y
  el repaso, con un reloj falso: no antes de 10 s sin instalar; a los 10 s reinstala los 506 pares con los mismos
  caminos y sin registro en installed/; un archivo nuevo lo corta y la pasada siguiente lo instala;
  INSTALL_REFRESH=0 lo apaga.
- v2.10 (DD99), con la 3.ª parte del parche: con el retardo de un enlace sin medir, o un puerto sin enlace conocido,
  link_metrics salta la vuelta sin error; con todo medido, hace las mismas llamadas de DRSIR.
- v2.13 (T81): con SKIP_FIRST=1, una ronda sin tráfico no decide ni cuenta como primera; la primera ventana con
  tráfico (al 40 %) no decide; la siguiente, completa, decide lo mismo que la voraz con esa demanda, y own_install
  instala solo ese archivo después del inicial. loop_check replica la regla (1a, 4 de 4) y, sin la línea de
  run_info, la réplica ya no coincide. Sin el ajuste, la ventana incompleta sí decide.
"""
import csv
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time

sys.dont_write_bytecode = True
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
SDN, TM, FLOWSIM = sys.argv[1:4]
MODEL = sys.argv[4] if len(sys.argv) > 4 else None
sys.path.insert(0, FLOWSIM)
from flowsim import controller as K  # noqa: E402
from flowsim.net import Network  # noqa: E402
from flowsim.traffic import load_demands  # noqa: E402

MATRIX = "IntraTM-2005-01-02-09-00"
FRAME = 1502.0 / 1460.0
R = []


def check(name, cond, detail=""):
    R.append((name, bool(cond), detail))


def load_own_install():
    path = os.path.join(SDN, "own_install.py")
    if not os.path.exists(path):
        sys.exit("falta %s: aplica el parche del repositorio en la rama drsir-ajustes" % path)
    spec = importlib.util.spec_from_file_location("own_install", path)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


class FakeMonitor(object):
    """Lo que own_install usa de simple_monitor: la red y flow_install_monitor (que lee drl_paths.json)."""

    def __init__(self, run_dir, n_dp=23):
        self.run_dir = run_dir
        self.datapaths = {i: None for i in range(1, n_dp + 1)}
        self.awareness = type("A", (), {"link_to_port": {(1, 2): (2, 2)}})()
        self.installed_paths, self.paths, self.calls, self.fwd = {}, None, 0, 0

    def flow_install_monitor(self):
        self.calls += 1
        if self.paths is None:
            self.paths = json.load(open(os.path.join(self.run_dir, "drl_paths.json")))
        for s, row in self.paths.items():
            for d, p in row.items():
                self.installed_paths.setdefault(int(s), {})[int(d)] = p[0]

    def forwarding(self, dpid, ip_src, ip_dst, src_sw, dst_sw):
        """Como simple_monitor.forwarding: el camino sale de get_path (self.paths, o el archivo si es None)."""
        self.fwd += 1
        if self.paths is None:
            self.paths = json.load(open(os.path.join(self.run_dir, "drl_paths.json")))
        self.installed_paths.setdefault(src_sw, {})[dst_sw] = self.paths[str(src_sw)][str(dst_sw)][0]


def env(run_dir, **kw):
    e = dict(os.environ, DRSIR_RUN_DIR=run_dir, FLOWSIM_DIR=FLOWSIM, PYTHONDONTWRITEBYTECODE="1")
    e.update({k: str(v) for k, v in kw.items()})
    return e


def runner(run_dir, args, **kw):
    return subprocess.Popen([sys.executable, "-I", "-u", os.path.join(HERE, "online_runner.py")] + args, cwd=SDN,
                            env=env(run_dir, **kw), stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                            universal_newlines=True)


def new_run(tmp, name):
    run = os.path.join(tmp, name)
    for d in ("stretch", "measure", "logs"):
        os.makedirs(os.path.join(run, d))
    return run


def write_round(run, n, rates):
    t = time.time()
    p = {"ronda": n, "t_pedido": t - 0.03, "t_escrito": t, "llegadas": {}, "switches_pedidos": 23,
         "switches_respondieron": 23, "tasas_bps": {"%d-%d" % sd: v for sd, v in rates.items()}, "sin_tasa": [],
         "notas": {"ok": len(rates)}}
    with open(os.path.join(run, "measure", "rounds.jsonl"), "a") as fh:
        fh.write(json.dumps(p) + "\n")
    tmp = os.path.join(run, "measure", "demand.json.tmp")
    json.dump(p, open(tmp, "w"))
    os.replace(tmp, os.path.join(run, "measure", "demand.json"))


def feed(run, w, mon, rates, n_rounds, proc, gap=0.6):
    """La medición falsa (una ronda cada gap s) y el controlador falso (own_install.step cada 20 ms)."""
    for n in range(1, n_rounds + 1):
        write_round(run, n, rates)
        t_end = time.time() + gap
        while time.time() < t_end:
            w.step(mon)
            time.sleep(0.02)
        if proc.poll() is not None:
            break
    for _ in range(50):
        w.step(mon)
        if proc.poll() is not None:
            break
        time.sleep(0.05)


def feed_seq(run, w, mon, seq, proc, gap=0.6):
    """Como feed, con una demanda distinta en cada ronda (T81)."""
    for n, rates in enumerate(seq, 1):
        write_round(run, n, rates)
        t_end = time.time() + gap
        while time.time() < t_end:
            w.step(mon)
            time.sleep(0.02)
        if proc.poll() is not None:
            break
    for _ in range(50):
        w.step(mon)
        if proc.poll() is not None:
            break
        time.sleep(0.05)


def fake_flows(run, installed):
    """Tablas de flujos con el formato de ovs-ofctl dump-flows --no-names y un link_to_port coherente."""
    links = set()
    for p in installed.values():
        links.update(zip(p[:-1], p[1:]))
    nbr = {}
    for u, v in sorted(links):
        nbr.setdefault(u, []).append(v)
    port = {(u, v): 2 + nbr[u].index(v) for u, v in links}
    ltp = {"%d-%d" % (u, v): [port[(u, v)], port.get((v, u), 99)] for u, v in links}
    json.dump(ltp, open(os.path.join(run, "measure", "link_to_port.json"), "w"))
    os.makedirs(os.path.join(run, "flows"))
    lines = {}
    for (s, d), p in installed.items():
        for i, u in enumerate(p):
            out = 1 if i == len(p) - 1 else port[(u, p[i + 1])]
            lines.setdefault(u, []).append(" cookie=0x0, duration=1.0s, table=0, n_packets=1, n_bytes=1502, "
                                           "idle_timeout=270, priority=1,ip,nw_src=10.0.0.%d,nw_dst=10.0.0.%d "
                                           "actions=output:%d" % (s, d, out))
    for u, ls in lines.items():
        open(os.path.join(run, "flows", "s%d.txt" % u), "w").write("\n".join(ls) + "\n")


def main():
    oi = load_own_install()
    if hasattr(oi, "REFRESH"):
        oi.REFRESH = 0.0     # el repaso tiene su propia prueba, con un reloj falso
    net = Network(SDN)
    cap = K.capacity_routing(net)
    rates = {sd: v * 2.0 * FRAME for sd, v in load_demands(TM, MATRIX).items() if v > 0}
    tmp = tempfile.mkdtemp(prefix="lazo_")
    try:
        # --------------------------------------------------- la regla base, con una demanda fija de B
        run = new_run(tmp, "2026-11-25_0900_lazo_B")
        p = runner(run, ["--initial"])
        p.wait()
        dp = json.load(open(os.path.join(run, "drl_paths.json")))
        check("--initial: el camino por capacidad para los 506 pares",
              {(int(s), int(d)): v[0] for s in dp for d, v in dp[s].items()} == cap)
        mon = FakeMonitor(run, n_dp=22)
        w = oi.Watcher(run)
        check("own_install: con 22 switches todavía no instala", not w.step(mon) and mon.calls == 0)
        mon.datapaths[23] = None
        check("own_install: con la red lista instala el estado inicial", w.step(mon) and mon.calls == 1)
        check("own_install: sin archivo nuevo no vuelve a instalar", not w.step(mon) and mon.calls == 1)
        proc = runner(run, ["online"], ONLINE_CYCLES=4, ONLINE_WAIT=5, STABILITY=0.01, HOP_PENALTY=0.01)
        time.sleep(1.0)    # que arranque y lea la ronda vigente (ninguna)
        feed(run, w, mon, rates, 5, proc)
        log = proc.communicate(timeout=60)[0]
        check("online_runner termina bien", proc.returncode == 0, log[-800:])
        rows = list(csv.DictReader(open(os.path.join(run, "online", "cycles.csv"))))
        check("cycles.csv: 4 ciclos; el primero cambia y los demás se mantienen",
              len(rows) == 4 and rows[0]["cambia"] == "1" and all(r["cambia"] == "0" for r in rows[1:]), rows)
        check("own_install instaló dos archivos (el inicial y la decisión del ciclo 1)", mon.calls == 2, mon.calls)
        check("lo que deja el agente de DRSIR", all(os.path.exists(os.path.join(run, "stretch", "%d_stretch.csv" % k))
              for k in range(1, 5)) and "**1**time remaining drl and stretch" in log and
              "Iterations: 4" in open(os.path.join(run, "episode_info.txt")).read(), log[-500:])
        open(os.path.join(run, "run_info.txt"), "w").write(
            "matriz:       %s\npolítica:     online\nescenario:    B (flujos de 280 s)\nescala:       2\n"
            "estabilidad:  0.01\ncastigo por saltos: 0.01\n" % MATRIX)
        last = json.load(open(sorted(os.path.join(run, "installed", f) for f in os.listdir(os.path.join(run, "installed")))[-1]))
        fake_flows(run, {tuple(map(int, k.split("-"))): v for k, v in last["caminos"].items()})
        out = subprocess.run([sys.executable, "-I", os.path.join(HERE, "loop_check.py"), run, "--tm", TM, "--flowsim",
                              FLOWSIM, "--sdn", SDN], stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                             universal_newlines=True).stdout
        check("loop_check 1a: réplica idéntica en los 4 ciclos", "1a. Réplica fuera de línea: 4 de 4" in out, out)
        check("loop_check 1b: lo instalado = la réplica (100 %)", "100.00 % de los pares" in out, out)
        check("loop_check 1c: primera instalación = camino por capacidad", "1c. Primera instalación = camino por capacidad: SÍ" in out, out)
        check("loop_check 3: todo el lazo frente al oráculo", "parte 3 (≥ 95 %): SÍ" in out and "mín 100.0 %" in out, out)
        check("loop_check 4: 20 de 20 caminos desde las tablas", "20 de 20 iguales" in out, out)
        check("loop_check: demoras del lazo", "Demoras del lazo en los 1 cambios" in out, out)
        check("loop_check: cambios y frenados por el umbral", "Cambios: 1; frenados por el umbral" in out, out)
        w2 = os.path.join(tmp, "atomico.json")
        oi.write_json_atomic(w2, {"1": {"2": [[1, 2]]}}, indent=2)
        check("own_install.write_json_atomic (el agente de la versión con ajustes)", json.load(open(w2)) == {"1": {"2": [[1, 2]]}}
              and not os.path.exists(w2 + ".tmp"))
        if hasattr(oi, "wait_port_stats"):
            clock = [0.0]
            mon = FakeMonitor(run)
            mon.stats = {"port": {}}
            arrivals = {i: 0.01 * i for i in range(1, 24)}        # el switch i responde a los i·10 ms

            def sleep(dt):
                clock[0] += dt
                mon.stats["port"].update({i: [] for i, t in arrivals.items() if t <= clock[0]})
            n = oi.wait_port_stats(mon, sleep, timeout=1.0, now=lambda: clock[0])
            check("own_install.wait_port_stats: espera a los 23 switches (~0,23 s)", n == 23 and 0.2 <= clock[0] <= 0.3,
                  (n, clock[0]))
            clock[0] = 0.0
            mon.stats = {"port": {}}
            arrivals = {i: 0.01 * i for i in range(1, 23)}        # el switch 23 no responde
            n = oi.wait_port_stats(mon, sleep, timeout=1.0, now=lambda: clock[0])
            check("own_install.wait_port_stats: un switch que no responde no la frena más de 1 s", n == 22 and 1.0 <= clock[0] <= 1.05,
                  (n, clock[0]))
        else:
            check("own_install.wait_port_stats existe (parche del repositorio, 2.ª parte)", False, "falta en own_install.py")

        # --------------------------------------------------- el repaso (DD98)
        if hasattr(oi.Watcher, "refresh"):
            run = new_run(tmp, "2026-11-25_0905_repaso")
            runner(run, ["--initial"]).wait()
            oi.REFRESH = 10.0
            clock = [1000.0]
            mon, w = FakeMonitor(run), oi.Watcher(run)

            def now():
                return clock[0]

            def tick(dt):
                clock[0] += dt
            check("repaso: instala el estado inicial", w.step(mon, now=now, sleep=tick) and mon.calls == 1 and mon.fwd == 0)
            before = json.dumps(mon.installed_paths, sort_keys=True)
            clock[0] += 9.0
            check("repaso: a los 9 s sin instalar, todavía no repasa",
                  not w.step(mon, now=now, sleep=tick) and mon.fwd == 0 and w.n_refresh == 0)
            clock[0] += 1.0
            w.step(mon, now=now, sleep=tick)
            check("repaso: a los 10 s reinstala los 506 pares con los mismos caminos y sin registro nuevo",
                  w.n_refresh == 1 and mon.fwd == 506 and json.dumps(mon.installed_paths, sort_keys=True) == before
                  and len(os.listdir(os.path.join(run, "installed"))) == 1, (w.n_refresh, mon.fwd))
            new = json.load(open(os.path.join(run, "drl_paths.json")))
            new["1"]["2"] = [[1, 7, 2]]

            def tick_and_decide(dt):      # una decisión nueva a mitad del repaso siguiente
                clock[0] += dt
                if mon.fwd == 506 + 30:
                    oi.write_json_atomic(os.path.join(run, "drl_paths.json"), new)
            clock[0] += 10.0
            w.step(mon, now=now, sleep=tick_and_decide)
            check("repaso: un archivo nuevo lo corta al pasar al switch de origen siguiente",
                  w.n_cut == 1 and w.n_refresh == 1 and 506 + 30 <= mon.fwd <= 506 + 44, (w.n_cut, w.n_refresh, mon.fwd))
            check("repaso: la pasada siguiente instala el archivo nuevo, con su registro",
                  w.step(mon, now=now, sleep=tick) and mon.calls == 2 and mon.installed_paths[1][2] == [1, 7, 2]
                  and len(os.listdir(os.path.join(run, "installed"))) == 2, (mon.calls, mon.installed_paths[1][2]))
            oi.REFRESH = 0.0
            clock[0] += 100.0
            check("repaso: INSTALL_REFRESH=0 lo apaga", not w.step(mon, now=now, sleep=tick) and w.n_refresh == 1)
        else:
            check("own_install: el repaso existe (parche del repositorio, 2.ª parte)", False, "falta en own_install.py")

        # --------------------------------------------------- las métricas de enlaces con INSTALL_NOW (DD99)
        if hasattr(oi, "link_metrics"):
            oi._KPATH_LINKS = None
            links = [(1, 2), (2, 1), (2, 3), (3, 2)]

            class FakeManager(object):
                """Lo que link_metrics usa de manager.py; si falta un dato, lanza la misma excepción que el original."""

                def __init__(self, mon):
                    self.mon, self.calls, self.fail_port_loss, self.fail_free_bw = mon, [], False, False
                    self.link_free_bw, self.link_used_bw, self.link_loss = {}, {}, {}

                def get_port_loss(self):
                    if self.fail_port_loss:
                        raise KeyError(None)      # manager.py:103: un puerto cuyo enlace todavía no se conoce
                    self.link_loss = {l: 0.0 for l in links}

                def get_link_free_bw(self):
                    if self.fail_free_bw:
                        (lambda key2: key2[0])(None)   # manager.py: free_bandwidth[key2[0]] con key2 = None (TypeError)
                    self.link_free_bw = {l: 1.0 for l in links}

                def get_link_used_bw(self):
                    self.link_used_bw = {l: 0.5 for l in links}

                def write_values(self):           # manager.py:170: KeyError si falta el retardo o la pérdida
                    for l in self.link_free_bw:
                        (self.link_free_bw[l], self.mon.delay.link_delay[l], self.link_loss[l], self.link_used_bw[l])
                    self.calls.append("write_values")

                def get_k_paths_metrics_dic(self, sp, bwd, delay, loss):
                    for s_ in sp:
                        for d_ in sp[s_]:
                            for p_ in sp[s_][d_]:
                                for a_, b_ in zip(p_[:-1], p_[1:]):
                                    (bwd[(a_, b_)], delay[(a_, b_)], loss[(a_, b_)])
                    self.calls.append("k_paths")

            mon = type("FakeRound", (), {})()
            mon.count_monitor = 3
            mon.shortest_paths = {"1": {"3": [[1, 2, 3]]}, "3": {"1": [[3, 2, 1]]}}
            mon.delay = type("FakeDelay", (), {})()
            mon.delay.link_delay = {(1, 2): 1.0, (2, 1): 1.0}       # todavía sin el retardo de 2-3 ni de 3-2
            mon.manager = FakeManager(mon)
            mon.show_stat = lambda kind: mon.manager.calls.append("show_stat")
            check("métricas: con el retardo de un enlace sin medir, la vuelta se salta sin error",
                  oi.link_metrics(mon) is False and mon.manager.calls == [], mon.manager.calls)
            mon.manager.fail_port_loss = True
            check("métricas: un puerto sin enlace conocido (KeyError: None) también se salta",
                  oi.link_metrics(mon) is False and mon.manager.calls == [], mon.manager.calls)
            mon.manager.fail_port_loss = False
            mon.manager.fail_free_bw = True
            check("métricas: el None de un enlace sin conocer (TypeError) también se salta",
                  oi.link_metrics(mon) is False and mon.manager.calls == [], mon.manager.calls)
            mon.manager.fail_free_bw = False
            mon.delay.link_delay = {l: 1.0 for l in links}
            check("métricas: completas, las mismas llamadas de DRSIR",
                  oi.link_metrics(mon) is True and mon.manager.calls == ["write_values", "k_paths", "show_stat"],
                  mon.manager.calls)
        else:
            check("own_install.link_metrics existe (parche del repositorio, 3.ª parte)", False, "falta en own_install.py")

        # --------------------------------------------------- el método (d)
        if MODEL:
            run = new_run(tmp, "2026-11-25_0910_lazo_d")
            runner(run, ["--initial"]).wait()
            mon, w = FakeMonitor(run), oi.Watcher(run)
            w.step(mon)
            proc = runner(run, ["ipa", "--model", MODEL], ONLINE_CYCLES=3, ONLINE_WAIT=5)
            time.sleep(1.0)
            feed(run, w, mon, rates, 4, proc)
            log = proc.communicate(timeout=60)[0]
            rows = list(csv.DictReader(open(os.path.join(run, "online", "cycles.csv"))))
            check("IPA en línea: el lazo corre 3 ciclos y registra los desvíos", proc.returncode == 0 and len(rows) == 3 and
                  rows[0]["desvios"] != "" and "IPA en línea" in log, log[-600:])

        # --------------------------------------------------- el arranque (T81): la primera ventana con tráfico
        oi.REFRESH = 0.0
        partial = {sd: 0.4 * v for sd, v in rates.items()}
        full_dec, _ = K.Controller(net, K.BASE, hop_penalty=0.01, stability=0.01).decide(rates)
        for skip in (1, 0):
            run = new_run(tmp, "2026-11-27_09%d0_arranque_%d" % (2 + skip, skip))
            runner(run, ["--initial"]).wait()
            mon = FakeMonitor(run)
            w = oi.Watcher(run)
            w.step(mon)                                        # el estado inicial
            proc = runner(run, ["online"], ONLINE_CYCLES=4, ONLINE_WAIT=5, STABILITY=0.01, HOP_PENALTY=0.01,
                          SKIP_FIRST=skip)
            time.sleep(1.0)
            feed_seq(run, w, mon, [{}, partial, rates, rates, rates], proc)
            log = proc.communicate(timeout=60)[0]
            rows = list(csv.DictReader(open(os.path.join(run, "online", "cycles.csv"))))
            dec = [json.load(open(os.path.join(run, "online", "decisions", "%03d.json" % k))) for k in range(1, 5)]
            if skip:
                check("arranque (T81): la ronda sin tráfico no decide ni cuenta como primera",
                      proc.returncode == 0 and rows[0]["cambia"] == "0" and "ventana" not in dec[0], (rows[:1], log[-400:]))
                check("arranque (T81): la primera ventana con tráfico (al 40 %) no decide",
                      rows[1]["cambia"] == "0" and rows[1]["pares_distintos"] == "0" and "ventana" in dec[1]
                      and "primera ventana con tráfico, incompleta (T81)" in log, rows[1])
                got = {tuple(map(int, k.split("-"))): v for k, v in dec[2]["enrutamiento"].items()}
                check("arranque (T81): la ventana siguiente decide lo de la voraz con la demanda completa",
                      rows[2]["cambia"] == "1" and got == full_dec and all(r["cambia"] == "0" for r in rows[3:]), rows)
                check("arranque (T81): own_install instaló el inicial y la decisión del ciclo 3", mon.calls == 2, mon.calls)
                info = ("matriz:       %s\npolítica:     online\nescenario:    B (flujos de 280 s)\nescala:       2\n"
                        "estabilidad:  0.01\nprimera ventana: no se decide (SKIP_FIRST=1, T81)\ncastigo por saltos: 0.01\n" % MATRIX)
                open(os.path.join(run, "run_info.txt"), "w").write(info)
                lc = [sys.executable, "-I", os.path.join(HERE, "loop_check.py"), run, "--tm", TM, "--flowsim", FLOWSIM,
                      "--sdn", SDN]
                out = subprocess.run(lc, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, universal_newlines=True).stdout
                check("arranque (T81): loop_check replica la regla (1a, 4 de 4)",
                      "1a. Réplica fuera de línea: 4 de 4" in out and "no decide (T81)" in out, out)
                open(os.path.join(run, "run_info.txt"), "w").write(info.replace("primera ventana: no se decide (SKIP_FIRST=1, T81)\n", ""))
                out = subprocess.run(lc, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, universal_newlines=True).stdout
                check("arranque (T81): sin la línea de run_info, la réplica ya no coincide",
                      "1a. Réplica fuera de línea: 4 de 4" not in out, out)
            else:
                check("arranque sin el ajuste: la ventana incompleta sí decide",
                      proc.returncode == 0 and rows[1]["cambia"] == "1" and "ventana" not in dec[1]
                      and "primera ventana con tráfico: se decide" in log, (rows[:2], log[-400:]))

        # --------------------------------------------------- sin medición
        run = new_run(tmp, "2026-11-25_0920_sin_medicion")
        runner(run, ["--initial"]).wait()
        proc = runner(run, ["online"], ONLINE_CYCLES=5, ONLINE_WAIT=0.2)
        log = proc.communicate(timeout=60)[0]
        check("sin medición: tres ciclos sin ronda terminan con error", proc.returncode != 0 and "3 ciclos seguidos sin medición" in log, log[-400:])
    finally:
        shutil.rmtree(tmp)
    ok = sum(1 for _, c, _ in R if c)
    for name, c, d in R:
        print("%s  %s%s" % ("OK  " if c else "FALLA", name, "" if c else "  -> %s" % (d,)))
    print("%d de %d pruebas OK" % (ok, len(R)))
    sys.exit(0 if ok == len(R) else 1)


if __name__ == "__main__":
    main()
