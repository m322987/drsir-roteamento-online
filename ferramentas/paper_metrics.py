"""Las cuatro métricas de la Fig. 4 del artículo para una corrida de DRSIR (solo lectura).
Uso: python3 -I paper_metrics.py <corrida> [<corrida> ...]
Como no se sabe cómo promedió el artículo cada hora, se dan dos variantes:
  'tráfico' = fotos/ciclos dentro de la ventana con tráfico; 'todas' = toda la corrida.
- stretch: media de mul_st (stretch/<ciclo>_stretch.csv, sobre el camino que eligió el agente).
- retardo (ms), pérdida (%), throughput (kbit/s = used_bw/1000, tx+rx): media sobre enlaces y fotos de Metrics/.
ART: valores de DRSIR leídos a ojo de la Fig. 4 (23 nodos); son aproximados."""
import csv
import glob
import os
import re
import statistics as st
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common as C  # noqa: E402

ART = {  # hora: (stretch, retardo ms, pérdida %, throughput kbit/s), a ojo
    "00": (1.19, 4.1, 0.0135, 600), "01": (1.13, 4.3, 0.019, 530), "03": (1.205, 3.3, 0.011, 640),
    "05": (1.14, 3.9, 0.0205, 860), "07": (1.15, 3.9, 0.0185, 1070), "08": (1.165, 4.7, 0.012, 1100),
    "09": (1.185, 4.1, 0.0165, 1060), "10": (1.16, 5.3, 0.0145, 1120), "11": (1.175, 4.4, 0.0225, 990),
    "12": (1.20, 4.0, 0.017, 1050), "13": (1.165, 3.4, 0.0155, 1100), "15": (1.185, 4.2, 0.0075, 940),
    "17": (1.17, 3.2, 0.009, 820), "19": (1.19, 5.0, 0.0115, 880), "21": (1.175, 3.6, 0.0135, 650),
    "23": (1.19, 3.3, 0.012, 670)}


def one(run):
    t_on, t_end = C.traffic_window(run)
    hour = re.search(r"-(\d\d)-00$", C.matrix_of(run)).group(1)
    inwin = lambda t: (t > t_on) and (t - 11 < t_end + 2)  # el mismo criterio que analyze_run.py
    st_all, st_tr = [], []
    for fn in glob.glob(os.path.join(run, "stretch/*_stretch.csv")):
        v = [float(r["mul_st"]) for r in csv.DictReader(open(fn))]
        st_all += v
        if inwin(os.path.getmtime(fn)):
            st_tr += v
    ph = {"todas": [], "tráfico": []}
    for fn in glob.glob(os.path.join(run, "Metrics/*_net_metrics.csv")):
        rs = list(csv.DictReader(open(fn)))
        x = (st.mean(float(r["delay"]) for r in rs), st.mean(float(r["pkloss"]) for r in rs),
             st.mean(float(r["used_bw"]) for r in rs) / 1e3)
        ph["todas"].append(x)
        if inwin(os.path.getmtime(fn)):
            ph["tráfico"].append(x)
    res = {}
    m = lambda xs: st.mean(xs) if xs else float("nan")  # v2.4: una corrida sin fotos no rompe el lote
    for k, s in (("todas", st_all), ("tráfico", st_tr)):
        p = ph[k]
        res[k] = (m(s), m([a[0] for a in p]), m([a[1] for a in p]), m([a[2] for a in p]), len(p))
    return hour, res


if __name__ == "__main__":
    print("hora variante  stretch  retardo(ms)  pérdida(%)  throughput(kbit/s)  fotos | artículo (a ojo): stretch retardo pérdida throughput")
    for run in sys.argv[1:]:
        h, res = one(run)
        a = ART.get(h, (float("nan"),) * 4)
        for k in ("tráfico", "todas"):
            s, d, l, b, n = res[k]
            print("%s  %-8s  %6.3f   %6.2f      %7.4f     %8.1f        %3d | %5.3f %5.1f %7.4f %6d" % (
                h, k, s, d, l, b, n, a[0], a[1], a[2], a[3]))
