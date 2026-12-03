#!/usr/bin/env python3
"""GÉANT-23 en Mininet para las corridas de DRSIR en el entorno propio.

Adaptado de custom/Test/GeantTM_Original.py (Daniela Casas-Velasco, máquina
ovs-mininet, diciembre de 2019; copia en ~/masters/originals/mininet_vm_assets/).
La topología, las capacidades, el retardo y la secuencia del tráfico son los del
original. Cambios (ver README_tools.md):
  1. Python 3: long() -> int(), numToMac sobre bytes, tabuladores, print.
  2. Sin `bot` (los mensajes van a la salida y al registro de eventos).
  3. Sin `sudo mn -c` al arrancar: en una sola máquina mataría a ryu-manager.
     El lanzador limpia Mininet antes de arrancar el controlador.
  4. IP y MAC fijadas para los 23 hosts (el original, en modo TEST, solo para h1 y h2).
  5. Switches con OpenFlow 1.3 explícito (el que usa simple_monitor.py).
  6. Parámetros nuevos: --tm, --traffic-dir, --delay, --cli, --hold-until, --events.
  7. Crea las carpetas de salida de iperf3 (lo hacía foldersOutputs.py) en la
     carpeta actual, que el lanzador fija en <corrida>/mininet.
  8. Sin metrics.sh (volcado de tablas de flujos cada 10 s): no lo usa DRSIR.
Versión 2 (19 de noviembre, noche). Opciones nuevas; sin ellas, todo es como en la versión 1:
  9. --traffic-mode B: escenario B (DD28). Los servidores arrancan igual; los 23 scripts de
     clientes arrancan a la vez y la espera final es --b-duration + 5 s. La duración de cada
     flujo la fija prepare_traffic.py en los scripts (-t).
 10. --link-loss "a-b:pct,...": pérdida configurada en esos enlaces (TCLink loss=pct, que
     Mininet aplica en las dos interfaces del enlace, es decir, en los dos sentidos). Para
     validar la medición de la pérdida (DD32, T18).
 11. --ping-probe "a-b,...": al terminar el tráfico, 10 pings de h<a> a h<b> por par; el RTT
     medio va al registro de eventos. Para validar el retardo (DD32, T18).

Uso (como root, con el Python del sistema, que trae Mininet):
  sudo /usr/bin/python3 geant23_mininet.py --controllerIp=127.0.0.1 --controllerPort=6633 \
      --ac=yes --iperf=yes --tm=IntraTM-2005-01-02-00-00 --traffic-dir=<ruta a scriptsTraffic> \
      --cli=no --hold-until=<archivo> --events=<archivo>
"""
import argparse
import os
import socket
import struct
import subprocess
import time
from functools import partial

from mininet.cli import CLI
from mininet.link import TCLink
from mininet.log import info, setLogLevel
from mininet.net import Mininet
from mininet.node import OVSSwitch, RemoteController
from mininet.topo import Topo

# Enlaces entre switches: (a, b, capacidad en Mbit/s). Mismo orden y valores que
# GeantTM_Original.py:112-148 ("ORIGINAL CAPACITIES"); coinciden con bw_r.txt, columna 4.
GEANT_LINKS = [
    (10, 3, 100.0), (22, 20, 25.0), (15, 20, 25.0), (3, 14, 1.55), (7, 19, 25.0),
    (10, 11, 25.0), (5, 8, 25.0), (7, 17, 100.0), (3, 11, 25.0), (13, 19, 25.0),
    (8, 9, 25.0), (3, 21, 100.0), (14, 13, 1.55), (2, 13, 100.0), (6, 19, 1.55),
    (12, 22, 100.0), (16, 10, 100.0), (1, 7, 100.0), (3, 1, 100.0), (2, 4, 100.0),
    (17, 13, 100.0), (1, 16, 100.0), (9, 15, 25.0), (20, 17, 100.0), (2, 18, 25.0),
    (17, 10, 100.0), (6, 7, 1.55), (16, 5, 25.0), (4, 16, 100.0), (2, 23, 25.0),
    (7, 21, 100.0), (12, 10, 100.0), (7, 2, 100.0), (17, 23, 25.0), (21, 18, 25.0),
    (16, 9, 100.0), (2, 12, 100.0),
]
N_NODES = 23

EVENTS_PATH = None


def event(msg):
    """Mensaje a la salida y, si se pidió, al registro de eventos (época \t evento)."""
    print(msg, flush=True)
    if EVENTS_PATH:
        with open(EVENTS_PATH, "a") as fh:
            fh.write("%.3f\tmininet\t%s\n" % (time.time(), msg))


class GEANTopo(Topo):
    "GEANT topology for traffic matrix"

    def build(self, delay="1ms", link_loss=None):
        switches = [self.addSwitch("s%d" % i) for i in range(1, N_NODES + 1)]
        hosts = [self.addHost("h%d" % i) for i in range(1, N_NODES + 1)]
        # Enlace de cada switch con su host (sin bw ni delay, como en el original)
        for s, h in zip(switches, hosts):
            self.addLink(s, h)
        link_loss = link_loss or {}
        for a, b, bw in GEANT_LINKS:
            loss = link_loss.get(tuple(sorted((a, b))))
            if loss:
                self.addLink("s%d" % a, "s%d" % b, bw=bw, delay=delay, loss=loss)
            else:
                self.addLink("s%d" % a, "s%d" % b, bw=bw, delay=delay)


def numToMac(num):
    """Convert a numeric value into the MAC string form."""
    packed = struct.pack("!Q", int(num))
    return ":".join("%02x" % b for b in packed[2:])


def ipToLong(ip):
    """Convert an IP string into the long numeric value."""
    return struct.unpack("!L", socket.inet_aton(ip))[0]


def numToIp(num):
    """Convert a numeric value into the IP string form."""
    return socket.inet_ntoa(struct.pack("!L", int(num)))


def ping_access_table(hosts_):
    """Como el original: llena la tabla de hosts del controlador con un ping por host."""
    t0 = time.time()
    event("*** Initial ping to fill access table in controller")
    print(hosts_[0].cmd("ping -c1 {0}".format(hosts_[1].IP())))
    for src in hosts_:
        if hosts_[0] != src:
            print(src.cmd("ping -c1 %s" % hosts_[0].IP()))
    event("Time ping for access table: {0:.2f}".format(time.time() - t0))


def make_output_dirs(tm):
    """Equivalente a clientOutputs/ y serverOutputs/foldersOutputs.py, para una matriz."""
    for kind, prefix in (("clientOutputs", "client"), ("serverOutputs", "server")):
        for i in range(1, N_NODES + 1):
            os.makedirs(os.path.join(kind, tm, "%s_%02d" % (prefix, i)), exist_ok=True)


def trafficGen_iperf(hosts_, traffic_dir, tm, mode="A", b_duration=280):
    """Escenario A: misma secuencia que GeantTM_Original.py:300-362, para una matriz.
    Escenario B: los servidores igual; todos los clientes a la vez y espera hasta que terminan (v2.5).
    v2.4 (V54): dentro de un script los flujos arrancan cada 0,402 s (V42), así que el último termina ~8,4 s
    después del primero. Con + 5 s, si el agente ya había terminado, la red se cerraba antes y cortaba los
    últimos flujos de cada script (151 de 465 con B_DURATION = 280, corridas p3 del 21 nov)."""
    make_output_dirs(tm)
    event("*** %s ***" % tm)
    start = time.time()
    event("*** 1. Launching servers ***")
    for cont, server in enumerate(hosts_, start=1):
        if cont != 10:  # "in TMs nobody talks to 10" (comentario del original)
            script = os.path.join(traffic_dir, tm, "Servers", "server_%02d.sh" % cont)
            server.cmd("sudo bash %s &" % script)
        time.sleep(3)
    time.sleep(6)
    event("*** 2. Launching clients ***" + ("" if mode == "A" else " (escenario B: todos a la vez)"))
    t_cli = time.time()
    for cont, client in enumerate(hosts_, start=1):
        script = os.path.join(traffic_dir, tm, "Clients", "client_%02d.sh" % cont)
        client.cmd("sudo bash %s &" % script)
        event("client_%02d launched" % cont)
        if mode == "A":
            time.sleep(6)
    event("Wait while %s ends" % tm)
    if mode == "A":
        time.sleep(30)
    else:
        # v2.5 (V54): espera a que terminen todos los clientes de iperf3, con un tope de 90 s más. Un margen fijo
        # no alcanza: sin cargador, los flujos de un script se separan hasta 10 s y el control tarda más (p4_sc_B).
        time.sleep(b_duration)
        cap = time.time() + 90
        while time.time() < cap and subprocess.run(["pgrep", "-f", "iperf3 -c"], capture_output=True).returncode == 0:
            time.sleep(1)
        time.sleep(2)
        event("clientes de iperf3 terminados, %.1f s después de lanzarlos" % (time.time() - t_cli))
    event("{0} ended in: {1:.2f}s".format(tm, time.time() - start))


def parse_pairs(text, with_value):
    """'a-b:v,c-d:w' -> {(min, max): v}; 'a-b,c-d' -> [(a, b), ...]."""
    out = {} if with_value else []
    for item in filter(None, (x.strip() for x in (text or "").split(","))):
        pair, _, val = item.partition(":")
        a, b = (int(x) for x in pair.split("-"))
        if with_value:
            out[tuple(sorted((a, b)))] = float(val)
        else:
            out.append((a, b))
    return out


def ping_probe(net, pairs):
    """10 pings por par al terminar el tráfico; el RTT medio va al registro de eventos."""
    for a, b in pairs:
        out = net.get("h%d" % a).cmd("ping -c 10 -i 0.2 %s" % net.get("h%d" % b).IP())
        rtt = [line for line in out.splitlines() if "min/avg/max" in line]
        event("ping_probe h%d->h%d: %s" % (a, b, rtt[0].split("=")[1].strip() if rtt else "sin respuesta"))


def launch(args):
    link_loss = parse_pairs(args.link_loss, True)
    unknown = [k for k in link_loss if k not in {tuple(sorted((a, b))) for a, b, _ in GEANT_LINKS}]
    if unknown:
        raise SystemExit("--link-loss: enlaces que no existen en GÉANT-23: %s" % unknown)
    if link_loss:
        event("*** Pérdida configurada (por sentido): %s ***" % ", ".join("%d-%d %.3g %%" % (k[0], k[1], v) for k, v in sorted(link_loss.items())))
    topo = GEANTopo(delay=args.delay, link_loss=link_loss)
    c0 = RemoteController("c0", ip=args.controllerIp, port=args.controllerPort)
    net = Mininet(topo=topo, controller=c0, link=TCLink,
                  switch=partial(OVSSwitch, protocols="OpenFlow13"))

    initialIp = ipToLong("10.0.0.0")
    for h in range(1, N_NODES + 1):
        host = net.get("h%s" % h)
        host.setIP("%s/16" % numToIp(h + initialIp))
        host.setMAC(numToMac(h))

    event("*** Firing up Mininet ***")
    net.start()
    time.sleep(20)
    event("*** Network up (after 20 s) ***")
    if args.ac == "yes":
        ping_access_table(net.hosts)
    if args.ping == "yes":
        net.pingAll()
    if args.iperf == "yes":
        t0 = time.time()
        event("*** Generating traffic from TMs ***")
        trafficGen_iperf(net.hosts, args.traffic_dir, args.tm, args.traffic_mode, args.b_duration)
        event("--- Total time generating traffic: {0:.2f}s ---".format(time.time() - t0))
    if args.ping_probe:
        ping_probe(net, parse_pairs(args.ping_probe, False))
    if args.hold_until:
        event("*** Holding network until %s exists ***" % args.hold_until)
        deadline = time.time() + 3600
        while not os.path.exists(args.hold_until) and time.time() < deadline:
            time.sleep(1)
    if args.cli == "yes":
        CLI(net)
    event("*** Stopping Mininet ***")
    net.stop()


def main():
    global EVENTS_PATH
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("--controllerIp", default="127.0.0.1")
    p.add_argument("--controllerPort", type=int, default=6633)
    p.add_argument("--ac", default="no", choices=["yes", "no"])
    p.add_argument("--ping", default="no", choices=["yes", "no"])
    p.add_argument("--iperf", default="no", choices=["yes", "no"])
    p.add_argument("--tm", default=None, help="carpeta de la matriz; por defecto, la primera en orden (como el original)")
    p.add_argument("--traffic-dir", dest="traffic_dir", default=None, help="ruta absoluta a scriptsTraffic")
    p.add_argument("--delay", default="1ms")
    p.add_argument("--cli", default="yes", choices=["yes", "no"])
    p.add_argument("--hold-until", dest="hold_until", default=None)
    p.add_argument("--events", default=None)
    p.add_argument("--traffic-mode", dest="traffic_mode", default="A", choices=["A", "B"])
    p.add_argument("--b-duration", dest="b_duration", type=int, default=280)
    p.add_argument("--link-loss", dest="link_loss", default="", help="'a-b:pct,...' pérdida en %% por sentido")
    p.add_argument("--ping-probe", dest="ping_probe", default="", help="'a-b,...' pares de hosts para medir el RTT")
    args = p.parse_args()
    EVENTS_PATH = args.events
    if args.iperf == "yes":
        if not args.traffic_dir or not os.path.isdir(args.traffic_dir):
            p.error("--iperf=yes necesita --traffic-dir con la ruta absoluta a scriptsTraffic")
        if args.tm is None:
            args.tm = sorted(d for d in os.listdir(args.traffic_dir) if d.startswith("IntraTM-"))[0]
        if not os.path.isdir(os.path.join(args.traffic_dir, args.tm)):
            p.error("no existe la matriz %s en %s" % (args.tm, args.traffic_dir))
    setLogLevel("info")
    launch(args)


if __name__ == "__main__":
    main()
