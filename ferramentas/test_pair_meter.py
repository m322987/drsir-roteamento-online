"""Pruebas de la medición por par (v2.7, T55) sin Ryu ni Mininet: el núcleo y la aplicación con una Ryu falsa.

Uso: python3 -I test_pair_meter.py     (desde ~/masters/drsir/tools; solo biblioteca estándar)
"""
import csv
import importlib
import json
import os
import shutil
import sys
import tempfile
import types

sys.dont_write_bytecode = True   # la carpeta de herramientas queda limpia
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "ryu_apps"))
import pair_meter_core as core  # noqa: E402

RESULTS = []


def check(name, cond, detail=""):
    RESULTS.append((name, bool(cond), detail))


def test_rates():
    tr = core.RateTracker()
    check("primera muestra sin tasa", tr.update(1, 2, 1000, 10.0) == (None, core.NOTE_FIRST))
    r, n = tr.update(1, 2, 1000 + 125000, 20.0)   # 125 000 bytes en 10 s = 100 kbit/s
    check("tasa = 8·Δbytes/Δt con la hora de llegada", n == core.NOTE_OK and abs(r - 100000.0) < 1e-6, (r, n))
    check("bytes que bajan: reinicio, sin tasa", tr.update(1, 2, 500, 30.0) == (None, core.NOTE_RESET))
    r, n = tr.update(1, 2, 500 + 250000, 40.0)
    check("después de un reinicio se mide desde el reinicio", n == core.NOTE_OK and abs(r - 200000.0) < 1e-6, (r, n))
    check("misma hora: sin tasa", tr.update(1, 2, 300000, 40.0) == (None, core.NOTE_NO_TIME))
    check("cada par lleva su propia historia", tr.update(1, 3, 10, 40.0) == (None, core.NOTE_FIRST))
    r, n = tr.update(1, 2, 300000, 50.0)
    check("sin bytes nuevos: tasa 0 (medida, sin tráfico)", n == core.NOTE_OK and r == 0.0, (r, n))
    check("ip_node", core.ip_node("10.0.0.17") == 17 and core.ip_node("10.0.1.2") is None and core.ip_node(None) is None)


def test_round_and_writer(tmp):
    tr = core.RateTracker()
    w = core.Writer(tmp)
    rnd = core.Round(1, 100.0, [1, 2])
    e = lambda s, d, b: {"ipv4_src": core.host_ip(s), "ipv4_dst": core.host_ip(d), "byte_count": b,
                         "packet_count": b // 1502, "duration_s": 3.5}
    check("regla de otro origen: se ignora", not rnd.add_entry(tr, 1, e(2, 3, 10), 100.1))
    check("regla del host hacia sí mismo: se ignora", not rnd.add_entry(tr, 1, e(1, 1, 10), 100.1))
    check("regla del host del switch: se usa", rnd.add_entry(tr, 1, e(1, 2, 1000), 100.1))
    rnd.mark_done(1, 100.1)
    check("ronda incompleta sin el switch 2", not rnd.complete())
    rnd.add_entry(tr, 2, e(2, 1, 4000), 100.2)
    rnd.mark_done(2, 100.2)
    check("ronda completa", rnd.complete())
    p = w.write_round(rnd, 100.3)
    check("primera ronda: nadie tiene tasa", p["tasas_bps"] == {} and p["sin_tasa"] == ["1-2", "2-1"], p)
    rnd2 = core.Round(2, 110.0, [1, 2])
    rnd2.add_entry(tr, 1, e(1, 2, 1000 + 12500), 110.1)
    rnd2.mark_done(1, 110.1)
    rnd2.add_entry(tr, 2, e(2, 1, 100), 110.2)   # reinicio
    rnd2.mark_done(2, 110.2)
    p2 = w.write_round(rnd2, 110.3)
    check("segunda ronda: 1-2 a 10 kbit/s; 2-1 reiniciado, sin tasa",
          p2["tasas_bps"] == {"1-2": 10000.0} and p2["sin_tasa"] == ["2-1"] and p2["notas"] == {"ok": 1, "reinicio": 1}, p2)
    d = json.load(open(os.path.join(tmp, "measure", "demand.json")))
    check("demand.json es la última ronda", d["ronda"] == 2 and d == p2)
    lines = open(os.path.join(tmp, "measure", "rounds.jsonl")).read().splitlines()
    check("rounds.jsonl tiene las dos rondas", [json.loads(x)["ronda"] for x in lines] == [1, 2])
    rows = list(csv.DictReader(open(os.path.join(tmp, "measure", "counters.csv"))))
    check("counters.csv: 4 filas con la nota y la duración", len(rows) == 4 and rows[-1]["nota"] == "reinicio"
          and rows[0]["duracion_s"] == "3.500", rows[-1])
    check("sin archivos temporales", not [f for f in os.listdir(os.path.join(tmp, "measure")) if f.endswith(".tmp")])


# ---------------------------------------------------------------- la aplicación, con una Ryu falsa
def fake_ryu(services):
    mods = {}

    def mod(name):
        m = types.ModuleType(name)
        mods[name] = m
        return m

    for n in ("ryu", "ryu.base", "ryu.controller", "ryu.lib", "ryu.ofproto"):
        mod(n)
    am = mod("ryu.base.app_manager")

    class RyuApp(object):
        def __init__(self, *a, **k):
            pass
    am.RyuApp = RyuApp
    am.lookup_service_brick = lambda name: services.get(name)
    ev = mod("ryu.controller.ofp_event")
    ev.EventOFPStateChange, ev.EventOFPFlowStatsReply = object(), object()
    h = mod("ryu.controller.handler")
    h.MAIN_DISPATCHER, h.DEAD_DISPATCHER = "main", "dead"
    h.set_ev_cls = lambda *a, **k: (lambda f: f)
    hub = mod("ryu.lib.hub")
    hub.spawn = lambda f: None          # el lazo lo llama la prueba, una ronda por vez
    hub.sleep = lambda s: None
    mod("ryu.ofproto.ofproto_v1_3").OFP_VERSION = 4
    mod("ryu.ofproto.ether").ETH_TYPE_IP = 0x0800
    return mods


class FakeOfp(object):
    OFPTT_ALL, OFPP_ANY, OFPG_ANY, OFPMPF_REPLY_MORE = 0xff, 0xffffffff, 0xffffffff, 1


class FakeParser(object):
    @staticmethod
    def OFPMatch(**kw):
        return dict(kw)

    @staticmethod
    def OFPFlowStatsRequest(dp, **kw):
        return ("flow_stats", dp.id, kw)


class Stat(object):
    def __init__(self, src, dst, nbytes):
        self.match = {"eth_type": 0x0800, "ipv4_src": core.host_ip(src), "ipv4_dst": core.host_ip(dst)}
        self.byte_count, self.packet_count, self.duration_sec, self.duration_nsec = nbytes, nbytes // 1502, 4, 0


class FakeDP(object):
    """Al recibir el pedido responde enseguida (en dos partes si split), como lo haría OVS."""

    def __init__(self, dpid, app, table, split=False):
        self.id, self.app, self.table, self.split = dpid, app, table, split
        self.ofproto, self.ofproto_parser, self.sent = FakeOfp, FakeParser, []

    def send_msg(self, req):
        self.sent.append(req)
        body = [Stat(s, d, b) for (s, d), b in sorted(self.table.items()) if s == self.id]
        parts = [body[:1], body[1:]] if self.split and len(body) > 1 else [body]
        for i, part in enumerate(parts):
            msg = types.SimpleNamespace(datapath=self, body=part, flags=FakeOfp.OFPMPF_REPLY_MORE if i < len(parts) - 1 else 0)
            self.app._flow_stats_reply(types.SimpleNamespace(msg=msg))


def test_app(tmp):
    services = {"awareness": types.SimpleNamespace(link_to_port={(1, 2): (2, 3), (2, 1): (3, 2)})}
    saved = {k: sys.modules.get(k) for k in list(sys.modules) if k == "ryu" or k.startswith("ryu.")}
    sys.modules.update(fake_ryu(services))
    os.environ["DRSIR_RUN_DIR"] = tmp
    try:
        pm = importlib.import_module("pair_meter")
        pm = importlib.reload(pm)
        app = pm.PairMeter()
        table = {(1, 2): 0, (1, 3): 0, (2, 1): 0, (3, 1): 5000, (2, 3): 77}
        dps = {i: FakeDP(i, app, table, split=(i == 1)) for i in (1, 2, 3)}
        for dp in dps.values():
            app._state_change(types.SimpleNamespace(datapath=dp, state="main"))
        t = [1000.0]
        pm.time = types.SimpleNamespace(time=lambda: t[0])
        pm.hub.sleep = lambda s: t.__setitem__(0, t[0] + s)   # el reloj falso avanza con cada espera
        app._run_round()
        req = dps[1].sent[0]
        check("pedido filtrado por la IP del host del switch",
              req[0] == "flow_stats" and req[2]["match"] == {"eth_type": 0x0800, "ipv4_src": "10.0.0.1"}, req)
        for k in table:
            table[k] += 125000          # 100 kbit/s en 10 s
        table[(3, 1)] = 10              # el contador del par 3-1 bajó: se reinició
        t[0] = 1010.0
        app._run_round()
        d = json.load(open(os.path.join(tmp, "measure", "demand.json")))
        check("app: ronda 2 con las tasas de 1-2, 1-3 y 2-1; 2-3 (switch 2) también; 3-1 reiniciado",
              d["ronda"] == 2 and d["tasas_bps"] == {"1-2": 100000.0, "1-3": 100000.0, "2-1": 100000.0, "2-3": 100000.0}
              and d["sin_tasa"] == ["3-1"] and d["switches_respondieron"] == 3, d)
        check("app: respuesta en dos partes, el switch cuenta una vez y con todas sus reglas",
              d["llegadas"]["1"] == 1010.0 and len([r for r in open(os.path.join(tmp, "measure", "counters.csv"))]) == 1 + 10)
        lp = json.load(open(os.path.join(tmp, "measure", "link_to_port.json")))
        check("app: link_to_port.json", lp == {"1-2": [2, 3], "2-1": [3, 2]}, lp)
        dps[3].send_msg = lambda req: None   # el switch 3 no responde: la ronda se cierra por tiempo
        t[0] = 1020.0
        app._run_round()
        d = json.load(open(os.path.join(tmp, "measure", "demand.json")))
        check("app: un switch que no responde no frena la ronda", d["ronda"] == 3 and d["switches_respondieron"] == 2, d)
        app._flow_stats_reply(types.SimpleNamespace(msg=types.SimpleNamespace(datapath=dps[2], body=[Stat(2, 1, 1)], flags=0)))
        check("app: respuesta fuera de ronda se descarta", app.round is None)
    finally:
        for k in [k for k in sys.modules if k == "ryu" or k.startswith("ryu.")]:
            del sys.modules[k]
        sys.modules.update({k: v for k, v in saved.items() if v is not None})


def test_measure_check(tmp):
    """Una corrida falsa del escenario B: 3 pares a tasa fija; el switch cuenta la trama (1502/1460 de lo que manda
    iperf3); DRSIR reinstala cada regla en cada vuelta (la duración vuelve a empezar, los bytes siguen)."""
    import subprocess
    run = os.path.join(tmp, "2026-11-25_0900_prueba")
    m = "IntraTM-2005-01-02-09-00"
    os.makedirs(os.path.join(run, "logs"))
    os.makedirs(os.path.join(run, "mininet", "clientOutputs", m, "x"))
    open(os.path.join(run, "run_info.txt"), "w").write(
        "matriz:       %s\nescenario:    B (flujos de 280 s)\nescala:       1\nmedición:     por par\n" % m)
    t0 = 1000
    open(os.path.join(run, "logs", "events.tsv"), "w").write("%d.0\tmn\tclient_01 launched\n" % t0)
    rates = {(1, 2): 400e3, (1, 3): 100e3, (2, 1): 50e3}
    for (s_, d_), r in rates.items():
        j = {"start": {"timestamp": {"timesecs": t0}}, "intervals": [
            {"sum": {"start": float(i), "end": float(i + 1), "bits_per_second": r}} for i in range(280)]}
        json.dump(j, open(os.path.join(run, "mininet", "clientOutputs", m, "x", "clientOutput_%d_to_%d.json" % (s_, d_)), "w"))
    tm = os.path.join(tmp, "tm.csv")
    with open(tm, "w") as fh:
        fh.write("matrix,src,dst,iperf_rate_kbps\n")
        for (s_, d_), r in rates.items():
            fh.write("%s,%d,%d,%g\n" % (m, s_, d_, r / 1e3))
    tr, w = core.RateTracker(), core.Writer(run)
    for k in range(1, 8):
        t = t0 + 5 + 10 * k
        rnd = core.Round(k, t - 0.05, [1, 2])
        for dp in (1, 2):
            for (s_, d_), r in rates.items():
                if s_ == dp:
                    nb = int(r / 8 * (t - t0) * 1502 / 1460)
                    rnd.add_entry(tr, dp, {"ipv4_src": core.host_ip(s_), "ipv4_dst": core.host_ip(d_), "byte_count": nb,
                                           "packet_count": nb // 1502, "duration_s": 9.0}, t)
            rnd.mark_done(dp, t)
        w.write_round(rnd, t + 0.01)
    out = subprocess.run([sys.executable, "-I", os.path.join(HERE, "measure_check.py"), run, "--tm", tm],
                         stdout=subprocess.PIPE, stderr=subprocess.STDOUT, universal_newlines=True).stdout
    check("measure_check corre", "1. Rondas: 7" in out, out)
    check("measure_check: OVS reinstala y conserva los bytes", "la duración volvió a empezar en 18; en esos, bytes "
          "conservados 18 y reiniciados 0; bytes que bajan en total: 0" in out, out)
    check("measure_check: medido / enviado = 1502/1460", "mediana 1.0288" in out.split("3. ")[1].split("\n")[0], out)
    check("measure_check: B contra la matriz, parte 2 de la compuerta B", "mediana dentro de [0.95, 1.10]: SÍ" in out, out)
    check("measure_check deja su informe en la corrida", os.path.exists(os.path.join(run, "measure", "measure_check.txt")))
    check("measure_check: ninguna regla se pierde (DD98)",
          "que se pierden (faltan al final y no se ven desde hace 25 s o más): 0" in out, out)
    # la misma corrida, pero la regla 2-1 vence en la ronda 5 y no vuelve (lo que pasó en f3b sin el repaso)
    run2 = run + "_perdida"
    shutil.copytree(run, run2)
    cpath = os.path.join(run2, "measure", "counters.csv")
    rows = list(csv.DictReader(open(cpath)))
    with open(cpath, "w", newline="") as fh:
        wr = csv.DictWriter(fh, fieldnames=list(rows[0].keys()))
        wr.writeheader()
        wr.writerows(r for r in rows if not (r["src"] == "2" and r["dst"] == "1" and int(r["ronda"]) >= 5))
    out2 = subprocess.run([sys.executable, "-I", os.path.join(HERE, "measure_check.py"), run2, "--tm", tm],
                          stdout=subprocess.PIPE, stderr=subprocess.STDOUT, universal_newlines=True).stdout
    check("measure_check: una regla vencida que no vuelve se ve (DD98)",
          "desde hace 25 s o más): 1" in out2 and "2-1 (hace 30 s)" in out2, out2)


def main():
    test_rates()
    for f in (test_round_and_writer, test_app, test_measure_check):
        tmp = tempfile.mkdtemp(prefix="pm_")
        try:
            f(tmp)
        finally:
            shutil.rmtree(tmp)
    ok = sum(1 for _, c, _ in RESULTS if c)
    for name, c, detail in RESULTS:
        print("%s  %s%s" % ("OK  " if c else "FALLA", name, "" if c else "  -> %s" % (detail,)))
    print("%d de %d pruebas OK" % (ok, len(RESULTS)))
    sys.exit(0 if ok == len(RESULTS) else 1)


if __name__ == "__main__":
    main()
