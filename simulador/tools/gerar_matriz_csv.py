"""Gera data/geant23_tm_from_iperf3.csv a partir do conjunto público de matrizes da GÉANT (TOTEM; Uhlig et al., 2006).

As 20 matrizes usadas nos experimentos são as de 2 de janeiro de 2005. O nome de cada uma segue a convenção do
artigo do DRSIR (IntraTM-2005-01-02-HH-00) e corresponde ao arquivo público do mesmo dia na hora (HH + 12) mod 24
(flowsim.traffic.public_name). Cada linha é um par origem-destino com demanda positiva:
  tm_value_kbps    valor da matriz pública, arredondado a 0,1 kbit/s;
  iperf_rate_kbps  taxa do cliente iperf3 = tm_value_kbps / 100 (a escala do DRSIR);
  duration_s 30 e window 256k, os parâmetros dos clientes iperf3 do cenário A.

Uso: python3 -I tools/gerar_matriz_csv.py <pasta do conjunto público, com os IntraTM-*.xml> [saída]
     (saída padrão: data/geant23_tm_from_iperf3.csv)
Para conferir com uma tabela já existente: python3 -I tools/check_totem.py <pasta do conjunto> <tabela>
"""
import csv
import glob
import os
import sys

AQUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(AQUI, ".."))
from flowsim.traffic import public_name  # noqa: E402

HORAS = [0, 1, 3, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18, 19, 21, 23]


def ler_xml(caminho):
    """Valores da matriz pública em kbit/s, por par (origem, destino), só os positivos e sem a diagonal."""
    import xml.etree.ElementTree as ET
    dem = {}
    for src in ET.parse(caminho).getroot().iter():
        if src.tag.split("}")[-1] != "src":
            continue
        s = int(src.get("id"))
        for dst in src:
            if dst.tag.split("}")[-1] != "dst":
                continue
            d = int(dst.get("id"))
            v = float((dst.text or "0").strip() or 0)
            if s != d and v > 0:
                dem[(s, d)] = v
    return dem


def main():
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    raiz = sys.argv[1]
    saida = sys.argv[2] if len(sys.argv) > 2 else os.path.join(AQUI, "..", "data", "geant23_tm_from_iperf3.csv")
    arquivos = {os.path.basename(f)[:-4]: f for f in glob.glob(os.path.join(raiz, "**", "IntraTM-*.xml"), recursive=True)}
    os.makedirs(os.path.dirname(os.path.abspath(saida)), exist_ok=True)
    n = 0
    with open(saida, "w", newline="") as out:
        w = csv.writer(out)  # o mesmo formato da tabela usada nos experimentos (csv padrão, fim de linha \r\n)
        w.writerow(["matrix", "hour", "src", "dst", "iperf_rate_kbps", "tm_value_kbps", "duration_s", "window"])
        for h in HORAS:
            nome = "IntraTM-2005-01-02-%02d-00" % h
            pub = public_name(nome)
            if pub not in arquivos:
                sys.exit("falta o arquivo público %s.xml (matriz %s)" % (pub, nome))
            for (s, d), v in sorted(ler_xml(arquivos[pub]).items()):
                tm = round(v, 1)
                if tm <= 0:
                    continue
                w.writerow([nome, h, s, d, round(tm / 100.0, 3), tm, 30, "256k"])
                n += 1
    print("%d linhas em %s (%d matrizes)" % (n, saida, len(HORAS)))


if __name__ == "__main__":
    main()
