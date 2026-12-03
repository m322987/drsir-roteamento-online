"""Medición por par en el controlador (T55, DD77): una aplicación de Ryu propia, fuera del repositorio de DRSIR.

La carga run_drsir.sh junto a simple_monitor.py solo con MEASURE=1 (v2.7). Sin ella, la corrida es la de siempre.
Como vive en las herramientas y no en el repositorio, las dos ramas (own-env-py3 y drsir-ajustes) quedan intactas y la
medición se puede encender en todas las corridas de una campaña, también en las de DRSIR (DD77), para que todos los
sistemas paguen el mismo costo de pedir estadísticas.

Cada MEASURE_PERIOD segundos (10 por defecto, como MONITOR_PERIOD) pide a cada switch las reglas con
eth_type = IPv4 e ipv4_src = 10.0.0.<dpid>, y con las respuestas calcula la tasa de cada par (pair_meter_core.py).
Escribe en DRSIR_RUN_DIR/measure:
- demand.json: la última ronda (intercambio atómico), lo que lee la política del sistema propio;
- rounds.jsonl: todas las rondas;
- counters.csv: cada regla en cada ronda (bytes, paquetes, duración, hora de llegada, tasa y nota), para ver qué
  hace OVS 3.3.9 con los contadores al reinstalar (DD77);
- link_to_port.json: los puertos de cada enlace según simple_awareness, una vez (para reconstruir caminos desde las
  tablas de flujos, compuerta B).
En ryu.log, una línea [MEASURE] por ronda. No toca ninguna regla ni ningún dato de DRSIR.
"""
import os
import sys
import time
import traceback

from ryu.base import app_manager
from ryu.base.app_manager import lookup_service_brick
from ryu.controller import ofp_event
from ryu.controller.handler import DEAD_DISPATCHER, MAIN_DISPATCHER, set_ev_cls
from ryu.lib import hub
from ryu.ofproto import ofproto_v1_3
from ryu.ofproto.ether import ETH_TYPE_IP

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import pair_meter_core as core  # noqa: E402

PERIOD = float(os.environ.get("MEASURE_PERIOD", "10"))
ROUND_TIMEOUT = float(os.environ.get("MEASURE_TIMEOUT", "3"))
RUN_DIR = os.environ.get("DRSIR_RUN_DIR", os.getcwd())


class PairMeter(app_manager.RyuApp):
    OFP_VERSIONS = [ofproto_v1_3.OFP_VERSION]

    def __init__(self, *args, **kwargs):
        super(PairMeter, self).__init__(*args, **kwargs)
        self.name = "pair_meter"
        self.datapaths = {}
        self.tracker = core.RateTracker()
        self.writer = core.Writer(RUN_DIR)
        self.round = None
        self.n_round = 0
        self.ports_saved_n = 0
        print("[MEASURE] medición por par encendida: período %.1f s, espera por ronda %.1f s, salida %s"
              % (PERIOD, ROUND_TIMEOUT, self.writer.dir))
        self.thread = hub.spawn(self._loop)

    @set_ev_cls(ofp_event.EventOFPStateChange, [MAIN_DISPATCHER, DEAD_DISPATCHER])
    def _state_change(self, ev):
        dp = ev.datapath
        if ev.state == MAIN_DISPATCHER:
            self.datapaths[dp.id] = dp
        elif ev.state == DEAD_DISPATCHER:
            self.datapaths.pop(dp.id, None)

    def _loop(self):
        while True:
            t0 = time.time()
            if self.datapaths:
                try:
                    self._run_round()
                except Exception:   # se ve en ryu.log (con "Traceback"); la medición sigue en la ronda siguiente
                    print("[MEASURE] ERROR en la ronda %d:\n%s" % (self.n_round, traceback.format_exc()))
                    self.round = None
            hub.sleep(max(0.05, PERIOD - (time.time() - t0)))

    def _run_round(self):
        self.n_round += 1
        dps = dict(self.datapaths)
        self.round = core.Round(self.n_round, time.time(), dps.keys())
        for dpid, dp in sorted(dps.items()):
            parser, ofp = dp.ofproto_parser, dp.ofproto
            match = parser.OFPMatch(eth_type=ETH_TYPE_IP, ipv4_src=core.host_ip(dpid))
            dp.send_msg(parser.OFPFlowStatsRequest(dp, flags=0, table_id=ofp.OFPTT_ALL, out_port=ofp.OFPP_ANY,
                                                   out_group=ofp.OFPG_ANY, cookie=0, cookie_mask=0, match=match))
        deadline = self.round.t_request + ROUND_TIMEOUT
        while not self.round.complete() and time.time() < deadline:
            hub.sleep(0.02)
        rnd, self.round = self.round, None
        p = self.writer.write_round(rnd, time.time())
        print(core.summary_line(p))
        self._save_ports()

    @set_ev_cls(ofp_event.EventOFPFlowStatsReply, MAIN_DISPATCHER)
    def _flow_stats_reply(self, ev):
        t = time.time()
        rnd = self.round
        if rnd is None:   # una respuesta que llegó después de cerrar su ronda: se descarta, la próxima la cubre
            return
        msg = ev.msg
        dpid = msg.datapath.id
        for st in msg.body:
            m = st.match
            rnd.add_entry(self.tracker, dpid, {
                "ipv4_src": _field(m, "ipv4_src"), "ipv4_dst": _field(m, "ipv4_dst"), "byte_count": st.byte_count,
                "packet_count": st.packet_count, "duration_s": st.duration_sec + st.duration_nsec / 1e9}, t)
        if not (msg.flags & msg.datapath.ofproto.OFPMPF_REPLY_MORE):
            rnd.mark_done(dpid, t)

    def _save_ports(self):
        """Los puertos de cada enlace dirigido, cada vez que simple_awareness conoce más enlaces."""
        aw = lookup_service_brick("awareness")
        ltp = dict(getattr(aw, "link_to_port", None) or {}) if aw is not None else {}
        if len(ltp) > self.ports_saved_n:
            self.writer.write_json("link_to_port.json", {"%d-%d" % k: list(v) for k, v in sorted(ltp.items())})
            self.ports_saved_n = len(ltp)


def _field(match, key):
    """Un campo del OFPMatch de OpenFlow 1.3 (None si la regla no lo tiene)."""
    try:
        return match[key]
    except (KeyError, TypeError):
        return None
