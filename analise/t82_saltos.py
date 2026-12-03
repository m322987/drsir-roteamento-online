"""T82: la longitud de los caminos en vigor, en saltos, ponderada por la tasa medida (rondas de 20 a 270 s).
stretch = sum(tasa * saltos) / sum(tasa * saltos del camino más corto). Uso: t82_saltos.py <flowsim> <SDN> <corridas>"""
import glob, json, os, re, sys
FLOWSIM, SDN, BASE = sys.argv[1:4]
sys.path.insert(0, FLOWSIM); sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from flowsim.net import Network  # noqa: E402
import importlib.util
spec = importlib.util.spec_from_file_location("ar", os.path.join(os.path.dirname(os.path.abspath(__file__)), "t82_a_rondas.py"))
net = Network(SDN)
sp = {sd: len(net.kpaths[sd][0]) - 1 for sd in net.pairs}
def tc(run):
    return next(float(l.split("\t")[0]) for l in open(os.path.join(run, "logs/events.tsv")) if "client_01 launched" in l)
def timeline(run, pol):
    if pol == "ipa":
        return [(json.load(open(f))["t_fin"], {tuple(map(int, k.split("-"))): v for k, v in json.load(open(f))["caminos"].items()})
                for f in sorted(glob.glob(os.path.join(run, "installed/*.json")))]
    vs = []
    for f in sorted(glob.glob(os.path.join(run, "history/drl_paths/*.json"))):
        m = re.match(r"\d+_([0-9.]+)\.json$", os.path.basename(f)); d = json.load(open(f))
        vs.append((float(m.group(1)), {(int(s), int(t)): list(d[s][t][0]) for s in d for t in d[s] if s != t}))
    out = []
    for f in sorted(glob.glob(os.path.join(run, "Metrics/*_net_metrics.csv")), key=os.path.getmtime):
        older = [v for v in vs if v[0] <= os.path.getmtime(f) - 1.0]
        if older:
            out.append((os.path.getmtime(f), net.effective_paths(older[-1][1], install="orig")))
    return out
def stretch(run, pol):
    t0, tl = tc(run), timeline(run, pol)
    R = [json.loads(x) for x in open(os.path.join(run, "measure/rounds.jsonl"))]
    num = den = 0.0
    for prev, r in zip(R, R[1:]):
        if not (20 <= r["t_pedido"] - t0 <= 270):
            continue
        rt = None
        for t, routing in tl:
            if t <= prev["t_pedido"]:
                rt = routing
        if rt is None:
            continue
        for k, b in r["tasas_bps"].items():
            sd = tuple(map(int, k.split("-")))
            if b > 0 and sd in rt:
                num += b * (len(rt[sd]) - 1); den += b * sp[sd]
    return num / den if den else float("nan")
for sc in ("B", "A"):
    runs = {}
    for run in glob.glob(os.path.join(BASE, "2026-*_f6b_*_%s1_r1_*" % sc)):
        m = re.search(r"_f6b_([a-z]+)_%s1_r1_(\d\d)$" % sc, run); runs.setdefault(m.group(2), {})[m.group(1)] = run
    print("== %s: hora | stretch en saltos, ponderado por la tasa: IPA / DRSIR original" % sc)
    print("   " + "  ".join("%s %.3f/%.3f" % (h, stretch(runs[h]["ipa"], "ipa"), stretch(runs[h]["dr"], "dr")) for h in sorted(runs)))
