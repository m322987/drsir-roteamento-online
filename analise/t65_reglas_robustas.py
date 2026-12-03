"""T65 (24 nov), paso 1: por qué falla la voraz en línea en los peores intervalos y qué reglas simples, con la misma
información, la hacen robusta. Día de validación (9 de enero), a 1×, 2×, 2,5× y 3×.

Uso: python3 -I t65_reglas_robustas.py <flowsim> <SDNapps_proac> <carpeta TOTEM>

Reglas (todas deciden solo con lo medido; se evalúan con lo que llega):
- V: la voraz en línea (DD85: lo no medido va por el camino más corto).
- V+cap: igual, pero lo no medido va por el camino más corto por capacidad.
- V+ρ: la voraz decide como si lo medido fuera (1 + ρ) veces mayor (deja margen para que crezca), ρ = 0,25 y 0,5.
- V+previa: antes de decidir, la cuenta de la voraz se carga con una demanda previa de los pares NO medidos (la media
  de 530 matrices de los días de entrenamiento, a la misma escala) por el camino por donde irían; así la voraz deja
  espacio en esos enlaces. Con lo no medido por el más corto (DD85) y por capacidad.
- Techo: la voraz-oráculo (conoce lo que llega).
"""
import glob
import os
import statistics as st
import sys
import time

import numpy as np

sys.argv = sys.argv[:4]
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from t63_lib import HOPS, NL, PI, cap, f, net, total  # noqa: E402
from flowsim.online import capacity_index, totem_times  # noqa: E402
from flowsim.online_eval import VAL_SEED, build_sets  # noqa: E402
from flowsim.traffic import load_totem_xml  # noqa: E402

TOT = sys.argv[3]
LAM = 0.01
SCALES = [1.0, 2.0, 2.5, 3.0]
CAPI = capacity_index(net)
tpk = f.__globals__["tpk"]


def deltas(x, sd, v):
    li = PI[sd]
    c, t = cap[li], tpk[li]
    return (f(x[li] + v, c, t) - f(x[li], c, t)).sum(axis=1)


def decide(meas, sc, rho=0.0, prior=None, bg="shortest"):
    """Elección por par de la voraz en línea con margen rho y, si hay, la previa de los no medidos precargada."""
    x = np.zeros(NL + 1)
    if prior is not None:
        for sd, v in prior.items():
            if meas.get(sd, 0) <= 0 and v > 0:
                x[PI[sd][CAPI[sd] if bg == "capacity" else 0]] += v * sc
        x[NL] = 0.0
    ch = {}
    for sd, v in sorted(((sd, v * sc * (1 + rho)) for sd, v in meas.items() if v > 0), key=lambda kv: (-kv[1], kv[0])):
        k = int(np.argmin(deltas(x, sd, v) + LAM * (HOPS[sd] - HOPS[sd][0])))
        ch[sd] = k
        x[PI[sd][k]] += v
        x[NL] = 0.0
    return ch


def evaluate(ch, true, sc, bg="shortest"):
    x = np.zeros(NL + 1)
    for sd, v in true.items():
        if v > 0:
            k = ch[sd] if sd in ch else (CAPI[sd] if bg == "capacity" else 0)
            x[PI[sd][k]] += v * sc
    x[NL] = 0.0
    u = x[:NL] / cap[:NL]
    return total(x), int((u > 1).sum()), float(u.max()), x


t0 = time.time()
times = totem_times(sorted(glob.glob(os.path.join(TOT, "**", "IntraTM-*.xml"), recursive=True)))
train = [t for t in sorted(times) if t.strftime("%Y-%m-%d") not in ("2005-01-02", "2005-01-09")]
prior = {}
sample = train[::20]
for t in sample:
    for sd, v in load_totem_xml(times[t]).items():
        prior[sd] = prior.get(sd, 0.0) + v / len(sample)
val = build_sets(times, lambda t: load_totem_xml(times[t]), "2005-01-09", VAL_SEED, 2)
print("previa: media de %d matrices de entrenamiento (%d pares) [%.0f s]" % (len(sample), len(prior), time.time() - t0), flush=True)

RULES = [("V", dict(), "shortest"), ("V+cap", dict(), "capacity"),
         ("V+ρ0.25", dict(rho=0.25), "shortest"), ("V+ρ0.5", dict(rho=0.5), "shortest"),
         ("V+previa", dict(prior=prior), "shortest"), ("V+previa+cap", dict(prior=prior, bg="capacity"), "capacity")]
res = {}
diag = []
for sc in SCALES:
    for typ in ("misma", "15min", "A"):
        for iid, m, t in val[typ]:
            for name, kw, bg in RULES:
                res[(name, typ, sc, iid)] = evaluate(decide(m, sc, **kw), t, sc, bg)[:3]
            ch_or = decide(t, sc)
            res[("techo", typ, sc, iid)] = evaluate(ch_or, t, sc)[:3]
            if typ != "misma":
                g = res[("V", typ, sc, iid)][0]
                o = res[("techo", typ, sc, iid)][0]
                vol_t = sum(v for v in t.values() if v > 0)
                vol_un = sum(v for sd, v in t.items() if v > 0 and m.get(sd, 0) <= 0)
                diag.append((g / o, typ, sc, iid, sum(1 for v in m.values() if v > 0), sum(1 for sd, v in t.items() if v > 0 and m.get(sd, 0) <= 0),
                             vol_un / vol_t, res[("V", typ, sc, iid)][2], res[("techo", typ, sc, iid)][2]))
    print("escala %g lista [%.0f s]" % (sc, time.time() - t0), flush=True)

print("\n1. Los 8 peores intervalos de la voraz en línea frente al techo (15 min y A, todas las cargas):")
print("   cociente V/techo | tipo carga intervalo | pares medidos, pares que llegan sin medida, fracción del volumen que llega sin medida | uso máximo V / techo")
for r in sorted(diag, reverse=True)[:8]:
    print("   %7.2f  | %-5s %gx %-5s | %3d medidos, %3d sin medida, %.0f %% del volumen | %.2f / %.2f" % (
        r[0], r[1], r[2], r[3], r[4], r[5], 100 * r[6], r[7], r[8]))
big = [r for r in diag if r[0] > 1.5]
if big:
    print("   en los %d intervalos con V/techo > 1,5: fracción del volumen sin medida, mediana %.0f %%" % (len(big), 100 * st.median(r[6] for r in big)))

print("\n2. Costo / costo de la voraz en línea: mediana | peor (máx.) | mejor (mín.) | intervalos > 1,05 / < 0,95 | con enlace sobre 1")
for typ in ("misma", "15min", "A"):
    for sc in SCALES:
        ids = [k[3] for k in res if k[0] == "V" and k[1] == typ and k[2] == sc]
        base = {i: res[("V", typ, sc, i)][0] for i in ids}
        line = []
        for name, _, _ in RULES[1:] + [("techo", None, None)]:
            r = [res[(name, typ, sc, i)][0] / base[i] for i in ids]
            ov = sum(1 for i in ids if res[(name, typ, sc, i)][1] > 0)
            line.append("%s %.3f|%.2f|%.2f|%d/%d|%d" % (name, st.median(r), max(r), min(r), sum(1 for x in r if x > 1.05),
                                                       sum(1 for x in r if x < 0.95), ov))
        ov0 = sum(1 for i in ids if res[("V", typ, sc, i)][1] > 0)
        print("  %-6s %gx (n %d, V con enlace sobre 1: %d)  %s" % (typ, sc, len(ids), ov0, "  ".join(line)))
    print()
print("[%.0f s]" % (time.time() - t0))
