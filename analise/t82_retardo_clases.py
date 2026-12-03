"""T82: de dónde sale la diferencia del retardo de la Fig. 4 (media de Ryu sobre enlaces y fotos) entre la IPA y DRSIR.
Separa los enlaces de 1,55 Mbit/s del resto, en la ventana de 20 a 270 s desde el lanzamiento de los clientes.
Uso: python3 -I t82_retardo_clases.py <flowsim> <SDNapps_proac> <carpeta con las corridas> <A|B>"""
import glob, os, re, statistics as st, sys
FLOWSIM, SDN, BASE, SC = sys.argv[1:5]
sys.path.insert(0, FLOWSIM)
from flowsim.net import Network  # noqa: E402
net = Network(SDN)
slow = {tuple(sorted(l)) for l in net.dlinks if net.cap[tuple(sorted(l))] < 2e6}
def tc(run):
    return next(float(l.split("\t")[0]) for l in open(os.path.join(run, "logs/events.tsv")) if "client_01 launched" in l)
runs = {}
for run in glob.glob(os.path.join(BASE, "2026-*_f6b_*_%s1_r1_*" % SC)):
    m = re.search(r"_f6b_([a-z]+)_%s1_r1_(\d\d)$" % SC, run)
    runs.setdefault(m.group(2), {})[m.group(1)] = run
def classes(run):
    t0 = tc(run); s, o = [], []
    for f in glob.glob(os.path.join(run, "Metrics/*_net_metrics.csv")):
        if not (20 <= os.path.getmtime(f) - t0 <= 270):
            continue
        for l in list(open(f))[1:]:
            x = l.strip().split(",")
            (s if tuple(sorted((int(x[0]), int(x[1])))) in slow else o).append(float(x[4]))
    return st.mean(s), st.mean(o), st.mean(s + o), len(s), len(o)
print("enlaces de 1,55 Mbit/s:", sorted(slow))
print("hora | media 1,55 IPA / DR | media resto IPA / DR | media de todos IPA / DR (diferencia)")
for h in sorted(runs):
    a, b = classes(runs[h]["ipa"]), classes(runs[h]["dr"])
    print("%s | %.2f / %.2f | %.3f / %.3f | %.3f / %.3f (%+.3f)" % (h, a[0], b[0], a[1], b[1], a[2], b[2], a[2] - b[2]))
