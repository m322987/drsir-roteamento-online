#!/usr/bin/env python3
"""Topologia GÉANT-23 para o Mininet: 23 switches, um host por switch e 37 enlaces com as capacidades de
geant23_enlaces.csv (as mesmas de bw_r.txt no repositório do DRSIR).

A ordem das linhas do CSV define a numeração das portas no Open vSwitch: mantenha a ordem.
Primeiro liga-se cada host ao seu switch (sem limite de banda) e depois os 37 enlaces, na ordem do CSV,
com TCLink(bw=capacidade, delay=ATRASO).

Uso, com o controlador já rodando em 127.0.0.1:6653:
  sudo mn --custom geant23_topo.py --topo geant23 --link tc \
          --switch ovsk,protocols=OpenFlow13 --controller remote,ip=127.0.0.1,port=6653
Atraso por enlace: variável de ambiente ATRASO (padrão 1ms).
"""
import csv
import os

from mininet.topo import Topo

AQUI = os.path.dirname(os.path.abspath(__file__))
N_NOS = 23


def ler_enlaces(caminho=os.path.join(AQUI, "geant23_enlaces.csv")):
    with open(caminho) as f:
        linhas = sorted(csv.DictReader(f), key=lambda r: int(r["ordem"]))
    return [(int(r["no_a"]), int(r["no_b"]), float(r["capacidade_mbps"])) for r in linhas]


class Geant23(Topo):
    def build(self, atraso=None):
        atraso = atraso or os.environ.get("ATRASO", "1ms")
        switches = [self.addSwitch("s%d" % i, protocols="OpenFlow13") for i in range(1, N_NOS + 1)]
        hosts = [self.addHost("h%d" % i, ip="10.0.0.%d/16" % i, mac="00:00:00:00:00:%02x" % i)
                 for i in range(1, N_NOS + 1)]
        for s, h in zip(switches, hosts):
            self.addLink(s, h)
        for a, b, bw in ler_enlaces():
            self.addLink("s%d" % a, "s%d" % b, bw=bw, delay=atraso)


topos = {"geant23": Geant23}
