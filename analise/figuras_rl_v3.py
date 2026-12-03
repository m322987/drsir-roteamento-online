"""Figuras y tablas en portugués para el informe final de RL (IA368FF), versión 3 (1 dic 2026). Suma la 6e: el escenario A
con carga alta (3,5×), con la regla de A (DD105): la figura 5 y las tablas 8 y 9. Lo demás es igual a la versión 2.

Versión 2 (30 nov 2026): la noche de carga alta
(fase 6, con el re-análisis de v2.12) y su repetición (6d, 30 nov, con la continuación), B a 1× con las reglas sin vencimiento
(6d; la 6b queda como primera ejecución), A a 1× (6b) y el ajuste del arranque (T81). La versión 1
(28 nov, figuras_rl.py) usaba la 6b para B a 1× y no tenía la repetición.

Las medidas fijadas antes (DD100) salen de los noche_por_corrida.csv de night_compare.py, hechos en el equipo de Manuel.
Lo que no estaba fijado (rotulado "pós-hoc" en las figuras y tablas) se recalcula aquí desde las corridas crudas: la media
de los máximos por ronda y la mediana ponderada por el tiempo en vigor de cada enrutamiento (A), y las series por ronda
del ajuste del arranque. Para el DRSIR original, el enrutamiento en vigor sale de la hora de las fotos, que el tar guarda
con un segundo de resolución: en A, sus valores pós-hoc pueden diferir ~0,01 de un recálculo en el equipo de origen.

Uso: python3 -I figuras_rl_v2.py <flowsim> <SDNapps_proac> <noche: noche_por_corrida.csv> <noche: noche_resumen.txt>
        <noche: carpeta de corridas> <6d: B2/noche_por_corrida.csv> <6d: B2/noche_resumen.txt> <6d: B1/noche_por_corrida.csv>
        <6b: B/noche_por_corrida.csv> <6b: A/noche_por_corrida.csv> <6b: carpeta de corridas>
        <T60_esperado_B1_salida.txt> <T81: carpeta de corridas> <6e: A/noche_por_corrida.csv> <6e: A/noche_resumen.txt>
        <salida>
Los dos de la 6e son los de f6e_analisis/A (a_compare.py, la regla de A), hechos en el equipo de Manuel.
Los B1 y B2 de la 6d son los de f6dc_analisis (todo junto, con la continuación).
Paleta: la de referencia de la habilidad dataviz, validada con validate_palette.js (6 categorías en pares adyacentes y
2 categorías en todos los pares); el orden de los colores sigue los espacios 1 a 6 y cada sistema conserva su color.
"""
import csv
import glob
import json
import os
import re
import statistics as st
import sys
from math import comb

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.lines import Line2D  # noqa: E402
from matplotlib.ticker import FixedLocator, FuncFormatter  # noqa: E402

(FLOWSIM, SDN, N_CSV, N_RES, N_RUNS, N2_CSV, N2_RES, B_CSV, B6_CSV, A_CSV, R6B, SIM, T81_RUNS, E_CSV, E_RES,
 OUT) = sys.argv[1:17]
sys.path.insert(0, FLOWSIM)
from flowsim.net import Network  # noqa: E402

net = Network(SDN)
os.makedirs(OUT, exist_ok=True)

# ------------------------------------------------------------------ estilo (dataviz, modo claro)
SURF, INK, INK2, GRID, AXIS, GRAY = "#ffffff", "#191919", "#666666", "#e7e7e7", "#c2c2c2", "#a3a3a3"
plt.rcParams.update({
    "font.family": "DejaVu Sans", "font.size": 8.5, "axes.titlesize": 9, "axes.titleweight": "bold",
    "axes.titlelocation": "left", "axes.edgecolor": AXIS, "axes.labelcolor": INK2, "xtick.color": INK2,
    "ytick.color": INK2, "axes.titlecolor": INK, "figure.facecolor": SURF, "axes.facecolor": SURF,
    "savefig.facecolor": SURF, "axes.spines.top": False, "axes.spines.right": False, "axes.linewidth": 0.8,
    "xtick.major.width": 0.8, "ytick.major.width": 0.8, "legend.frameon": False, "legend.fontsize": 8,
    "pdf.fonttype": 42, "ps.fonttype": 42})
# clave: (rótulo, color, marcador); colores en el orden de los espacios 1 a 6 de la paleta
SYS = {
    "dr": ("DRSIR original", "#257de0", "v"),
    "ipa": ("IPA em linha", "#f47230", "o"),
    "san": ("DRSIR com ajustes de implementação", "#00b894", "P"),
    "sp": ("caminho mais curto", "#f2a600", "D"),
    "on": ("guloso em linha (regra base)", "#ee7fac", "^"),
    "cap": ("caminho por capacidade", "#008a17", "s"),
}
LEG_ORDER = ["ipa", "on", "cap", "sp", "dr", "san"]
Z = {"ipa": 6, "on": 5, "cap": 4, "sp": 3, "dr": 2, "san": 1}


def virg(fmt):
    return FuncFormatter(lambda v, p: (fmt % v).replace(".", ","))


def c(x, nd=3):
    """Número con coma decimal."""
    return ("%.*f" % (nd, x)).replace(".", ",")


def grid_y(ax):
    ax.grid(axis="y", color=GRID, lw=0.8)
    ax.set_axisbelow(True)


def threshold(ax, y, text, x_text, va="bottom"):
    ax.axhline(y, color=INK2, lw=0.9, ls=(0, (4, 3)), zorder=0.5)
    ax.text(x_text, y, text, color=INK2, fontsize=7.5, ha="right", va=va)


def line(ax, x, y, key, lw=1.6, ms=5.5, hollow_mask=None, label=True, **kw):
    lab, col, mk = SYS[key]
    ax.plot(x, y, color=col, lw=lw, zorder=Z[key], solid_capstyle="round", solid_joinstyle="round", **kw)
    for i, (xi, yi) in enumerate(zip(x, y)):
        hol = hollow_mask is not None and hollow_mask[i]
        ax.plot([xi], [yi], marker=mk, ms=ms, mfc=SURF if hol else col, mec=col if hol else SURF,
                mew=1.2, ls="none", zorder=Z[key] + 0.1)


def handle(key, ls="-", hollow=False, lab=None):
    l, col, mk = SYS[key]
    return Line2D([0], [0], color=col, lw=1.6 if ls else 0, ls=ls or "none", marker=mk, ms=5.5,
                  mfc=SURF if hollow else col, mec=col if hollow else SURF, mew=1.2, label=lab or l)


def save(fig, name):
    for ext in ("png", "pdf"):
        fig.savefig(os.path.join(OUT, "%s.%s" % (name, ext)), dpi=300, bbox_inches="tight")
    plt.close(fig)


def write_csv(name, header, rows):
    with open(os.path.join(OUT, name), "w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(header)
        w.writerows(rows)


# ------------------------------------------------------------------ datos fijados antes (night_compare)
def by_hour(fn):
    out = {}
    for r in csv.DictReader(open(fn)):
        out.setdefault(r["hour"], {})[r["system"]] = r
    return out


def by_hour_counted(fn):
    """Como by_hour, pero con la corrida que cuenta en cada sistema y hora: la última sana (DD100), por nombre."""
    out = {}
    for r in sorted(csv.DictReader(open(fn)), key=lambda r: r["run"]):
        cur = out.setdefault(r["hour"], {}).get(r["system"])
        if cur is None or r["valid"] == "True" or cur["valid"] != "True":
            out[r["hour"]][r["system"]] = r
    return out


NIGHT = by_hour(N_CSV)
N2 = by_hour_counted(N2_CSV)
B, B6, A6 = by_hour_counted(B_CSV), by_hour(B6_CSV), by_hour(A_CSV)
NH = sorted(NIGHT)
assert sorted(N2) == NH, "la repetición no tiene las 12 horas"
H6 = sorted(A6)
HB = sorted(B)
E = by_hour_counted(E_CSV)        # la 6e: A a 3,5×, con la medida ponderada en u_med y la convención en u_med_conv
HE = sorted(E)
assert len(HE) == 12 and all(set(E[h]) == {"ipa", "on", "dr"} for h in HE), "la 6e no tiene las 12 horas y 3 sistemas"
f = lambda r, k: float(r[k])


def sim_table(fn):
    """{hora: {'sp': u, 'cap': u, 'on': u, 'ipa': u}} de T60_esperado_B1_salida.txt."""
    out = {}
    for l in open(fn):
        p = [x.strip() for x in l.split("|")]
        if len(p) >= 5 and re.fullmatch(r"\d\d", p[0]):
            num = [float(re.match(r"([\d.]+)", x).group(1)) for x in p[1:5]]
            out[p[0]] = dict(zip(("sp", "cap", "on", "ipa"), num))
    return out


SIMB = sim_table(SIM)


# ------------------------------------------------------------------ recálculos (pós-hoc) desde las corridas
def t_clients(run):
    return next(float(l.split("\t")[0]) for l in open(os.path.join(run, "logs/events.tsv")) if "client_01 launched" in l)


def timeline(run, policy):
    recs = sorted(glob.glob(os.path.join(run, "installed/*.json")))
    if recs:
        out = []
        for fn in recs:
            r = json.load(open(fn))
            out.append((r["t_fin"], {tuple(map(int, k.split("-"))): v for k, v in r["caminos"].items()}))
        return out
    inst = "orig" if policy == "dr" else "dir"
    versions = []
    for fn in sorted(glob.glob(os.path.join(run, "history/drl_paths/*.json"))):
        m = re.match(r"\d+_([0-9.]+)\.json$", os.path.basename(fn))
        d = json.load(open(fn))
        versions.append((float(m.group(1)), {(int(s), int(t)): list(d[s][t][0]) for s in d for t in d[s] if s != t}))
    out = []
    for fn in sorted(glob.glob(os.path.join(run, "Metrics/*_net_metrics.csv")), key=os.path.getmtime):
        t_end = os.path.getmtime(fn)
        older = [v for v in versions if v[0] <= t_end - 1.0]
        if older:
            out.append((t_end, net.effective_paths(older[-1][1], install=inst) if inst == "orig" else older[-1][1]))
    return out


def round_maxima(run, policy, weighted=False, t_from=20.0, t_to=270.0):
    """[(t desde los clientes, máximo por sentido)] por ronda, como night_compare; con weighted, cada enrutamiento
    pesa la fracción de la ventana en que estuvo en vigor (pós-hoc)."""
    tc, tl = t_clients(run), timeline(run, policy)
    R = [json.loads(x) for x in open(os.path.join(run, "measure/rounds.jsonl"))]
    out = []
    for prev, r in zip(R, R[1:]):
        a, b = prev["t_pedido"], r["t_pedido"]
        if not (t_from <= b - tc <= t_to):
            continue
        start = None
        for t0, routing in tl:
            if t0 <= a:
                start = routing
        if start is None:
            continue
        segs = [(a, start)] + ([(t0, rt) for t0, rt in tl if a < t0 < b] if weighted else [])
        load = {}
        for i, (t0, routing) in enumerate(segs):
            t1 = segs[i + 1][0] if i + 1 < len(segs) else b
            w = (t1 - t0) / (b - a)
            for k, bps in r["tasas_bps"].items():
                p = routing.get(tuple(map(int, k.split("-"))))
                if p is None or bps <= 0:
                    continue
                for l in zip(p[:-1], p[1:]):
                    load[l] = load.get(l, 0.0) + w * bps
        if load:
            out.append((b - tc, max(x / net.cap[tuple(sorted(l))] for l, x in load.items())))
    return out


def find_run(base, pat):
    hits = sorted(glob.glob(os.path.join(base, pat)))
    if len(hits) != 1:
        raise SystemExit("esperaba una corrida para %s en %s y hay %d" % (pat, base, len(hits)))
    return hits[0]


A_POST = {}
for h in H6:
    row = {}
    for s in ("ipa", "dr"):
        run = find_run(R6B, "2026-*_f6b_%s_A1_r1_%s" % (s, h))
        u = [m for _, m in round_maxima(run, s)]
        uw = [m for _, m in round_maxima(run, s, weighted=True)]
        row[s] = {"mean": st.mean(u), "wmed": st.median(uw)}
    A_POST[h] = row

T81_NIGHT = find_run(N_RUNS, "2026-*_f6_ipa_B2_r1_21")
T81_FIX = find_run(T81_RUNS, "2026-*_f6c_ipa_B2_r1_21")
SER_NIGHT = round_maxima(T81_NIGHT, "ipa", t_from=0.0, t_to=290.0)
SER_FIX = round_maxima(T81_FIX, "ipa", t_from=0.0, t_to=290.0)


def changes(run):
    rows = list(csv.DictReader(open(os.path.join(run, "online/cycles.csv"))))
    return [(int(r["ciclo"]), int(r["pares_distintos"])) for r in rows if r["cambia"] == "1"]


T81_ROWS = []
for s in ("on", "ipa"):
    for h in ("11", "17", "21"):
        rn = find_run(N_RUNS, "2026-*_f6_%s_B2_r1_%s" % (s, h))
        rf = find_run(T81_RUNS, "2026-*_f6c_%s_B2_r1_%s" % (s, h))
        T81_ROWS.append((s, h, changes(rn), changes(rf), f(NIGHT[h][s], "u_med"), st.median(m for _, m in round_maxima(rf, s))))

T81_OFF = by_hour(os.path.join(T81_RUNS, "f6c_analisis", "noche_por_corrida.csv"))
for i, (s, h, ch_n, ch_f, u_n, u_f_mine) in enumerate(T81_ROWS):
    u_f = f(T81_OFF[h][s], "u_med")
    assert abs(u_f - u_f_mine) < 1e-6, (s, h, u_f, u_f_mine)  # la cuenta de aquí es la de night_compare
    T81_ROWS[i] = (s, h, ch_n, ch_f, u_n, u_f)


# ------------------------------------------------------------------ pruebas de signo (DD100)
TOL = {"u_med": 0.005, "delay": 0.05, "loss": 0.001}


def p_sign(k, n):
    return sum(comb(n, i) for i in range(k, n + 1)) / 2.0 ** n


def sign_counts(table, mine, ref, key, mode="regla", alt=None):
    """(a favor, empate, en contra) por hora. mode="regla": la hora de una corrida que no cuenta es empate (DD100);
    "todas": cuentan todas. alt: {hora: (valor propio, valor ref)} para la variante ponderada."""
    a = e = n = 0
    for h in sorted(table):
        i, d = table[h][mine], table[h][ref]
        if mode == "regla" and not (i["valid"] == "True" and d["valid"] == "True"):
            e += 1
            continue
        if key == "congested":
            x, y = i[key] == "True", d[key] == "True"
            s = 0 if x == y else (1 if y else -1)
        else:
            x, y = (alt[h] if alt else (float(i[key]), float(d[key])))
            s = 1 if x < y - TOL[key] else (-1 if x > y + TOL[key] else 0)
        a, e, n = a + (s == 1), e + (s == 0), n + (s == -1)
    return a, e, n


def night_signs(fn):
    """Las pruebas de signo de la noche tal como las escribió night_compare (noche_resumen.txt)."""
    out = {}
    rx = re.compile(r"^\s+(IPA en línea|voraz en línea)\s+frente a (.+?)\s{2,}uso máximo (\d+-\d+-\d+)( PASA)?; "
                    r"congestión (\d+-\d+-\d+)( PASA)?; pérdida (\d+-\d+-\d+)( PASA)?; retardo (\d+-\d+-\d+)( PASA)?")
    for l in open(fn, encoding="utf-8"):
        m = rx.match(l)
        if m:
            out[(m.group(1), m.group(2).strip())] = [(m.group(k), bool(m.group(k + 1))) for k in (3, 5, 7, 9)]
    return out


NSIGNS = night_signs(N_RES)
N2SIGNS = night_signs(N2_RES)


# ------------------------------------------------------------------ figura 1: la carga alta (2×, B), dos noches
N2_KEYS = ["ipa", "dr"]       # la repetición (6d) corrió solo la IPA y DRSIR original


def fig_noite():
    x = list(range(len(NH)))
    fig, (a1, a2) = plt.subplots(2, 1, figsize=(6.6, 8.2), gridspec_kw={"hspace": 0.40, "height_ratios": [1.25, 1.2]})
    zord = {"ipa": 6, "on": 5, "dr": 4, "cap": 3, "sp": 2, "san": 1}
    rows = []
    for key in sorted(SYS, key=lambda k: zord[k]):
        u = [f(NIGHT[h][key], "u_med") for h in NH]
        d = [f(NIGHT[h][key], "d155_med") for h in NH]
        hol = [NIGHT[h][key]["valid"] != "True" for h in NH]
        lab, col, mk = SYS[key]
        if key == "on":   # la regla base coincide con la IPA: va debajo, como un halo
            a1.plot(x, u, color=col, lw=4.2, alpha=0.55, zorder=zord[key], solid_capstyle="round")
        else:
            a1.plot(x, u, color=col, lw=1.6, zorder=zord[key], solid_capstyle="round", solid_joinstyle="round")
            for xi, yi, hi in zip(x, u, hol):
                a1.plot([xi], [yi], marker=mk, ms=5.5, mfc=SURF if hi else col, mec=col if hi else SURF, mew=1.2,
                        ls="none", zorder=zord[key] + 0.1)
        for h, ui, di, hi in zip(NH, u, d, hol):
            rows.append(("1ª (26-27/11)", lab, h, "%.4f" % ui, "%.2f" % di, NIGHT[h][key]["congested"], "não conta" if hi else ""))
    # la repetición: un anillo por hora, del color del sistema, alrededor del punto de la primera noche
    for key in N2_KEYS:
        lab, col, mk = SYS[key]
        u2 = [f(N2[h][key], "u_med") for h in NH]
        a1.plot(x, u2, marker="o", ms=10.5, mfc="none", mec=col, mew=1.2, ls="none", zorder=zord[key] + 0.2)
        for h, ui in zip(NH, u2):
            rows.append(("2ª (30/11)", lab, h, "%.4f" % ui, "%.2f" % f(N2[h][key], "d155_med"), N2[h][key]["congested"],
                         "" if N2[h][key]["valid"] == "True" else "não conta"))
    j21 = NH.index("21")
    a1.annotate("às 21 h, a 2ª noite já usa o\najuste da partida (Tabela 7)", xy=(j21, f(N2["21"]["ipa"], "u_med")),
                xytext=(j21 - 0.6, 0.407), ha="right", va="bottom", fontsize=7, color=INK2,
                arrowprops=dict(arrowstyle="-", color=INK2, lw=0.7, shrinkA=2, shrinkB=7))
    threshold(a1, 1.0, "capacidade do enlace", len(NH) - 0.55)
    a1.set_ylim(0.4, 1.32)
    a1.yaxis.set_major_locator(FixedLocator([0.4, 0.6, 0.8, 1.0, 1.2]))
    a1.yaxis.set_major_formatter(virg("%.1f"))
    a1.set_ylabel("Utilização máxima por sentido\n(mediana das rodadas)")
    a1.set_title("(a) Utilização do enlace mais carregado: 1ª noite (pontos) e 2ª noite (anéis)")
    grid_y(a1)
    a1.set_xticks(x)
    a1.set_xticklabels(NH)
    a1.set_xlim(-0.5, len(NH) - 0.5)
    hs = [handle(k) for k in LEG_ORDER]
    hs[1] = Line2D([0], [0], color=SYS["on"][1], lw=4.2, alpha=0.55, label=SYS["on"][0] + ": coincide com a IPA")
    for key in N2_KEYS:
        hs.append(Line2D([0], [0], ls="none", marker="o", ms=10.5, mfc="none", mec=SYS[key][1], mew=1.2,
                         label=SYS[key][0] + ", 2ª noite"))
    a1.legend(handles=hs, loc="upper left", bbox_to_anchor=(-0.02, 1.40), ncol=2, columnspacing=1.4, handlelength=2.2)
    # (b) mapa de horas con congestión: las 6 filas de la primera noche y, abajo, las 2 de la repetición
    lines_b = [(k, NIGHT, "") for k in LEG_ORDER] + [(k, N2, ", 2ª noite") for k in N2_KEYS]
    ys = {}
    for r, (key, data, suf) in enumerate(lines_b):
        y = len(lines_b) - 1 - r + (0.6 if not suf else 0.0)   # un hueco entre las dos noches
        ys[r] = y
        n_cong = 0
        for j, h in enumerate(NH):
            row = data[h][key]
            cong = row["congested"] == "True"
            valid = row["valid"] == "True"
            n_cong += cong and valid
            fc = INK2 if cong else "#f1f1f1"
            a2.add_patch(plt.Rectangle((j - 0.46, y - 0.42), 0.92, 0.84, facecolor=fc, edgecolor="none"))
            dv = float(row["d155_med"])
            txt = ("%d" % round(dv)) if dv >= 100 else c(dv, 1)
            a2.text(j, y, txt + ("†" if not valid else ""), ha="center", va="center", fontsize=6.8,
                    color=SURF if cong else INK2)
        a2.text(len(NH) - 0.3, y, "%d de 12" % n_cong, ha="left", va="center", fontsize=7.5, color=INK)
        lab, col, mk = SYS[key]
        if suf:
            a2.plot([-0.78], [y], marker="o", ms=8, mfc="none", mec=col, mew=1.2, ls="none", clip_on=False)
        else:
            a2.plot([-0.78], [y], marker=mk, ms=5.5, mfc=col, mec=SURF, mew=1.0, ls="none", clip_on=False)
    a2.set_xlim(-0.5, len(NH) - 0.5)
    a2.set_ylim(-0.6, max(ys.values()) + 0.6)
    a2.set_yticks([ys[r] for r in range(len(lines_b))])
    a2.set_yticklabels([SYS[k][0] + suf for k, _, suf in lines_b])
    a2.tick_params(axis="y", length=0, pad=19)
    a2.set_xticks(x)
    a2.set_xticklabels(NH)
    a2.tick_params(axis="x", length=0)
    for sp_ in ("left", "bottom"):
        a2.spines[sp_].set_visible(False)
    a2.set_xlabel("Hora da matriz de tráfego (h)")
    a2.set_title("(b) Horas com congestionamento: atraso nos enlaces de 1,55 Mbit/s, em ms\n     (mediana das fotos de 20 a 270 s); em cinza escuro, mais de 5 ms")
    a2.text(len(NH) - 0.3, max(ys.values()) + 0.45, "horas", ha="left", va="bottom", fontsize=7.5, color=INK2)
    save(fig, "fig1_noite_carga_alta")
    write_csv("fig1_noite_carga_alta.csv", ["noite", "sistema", "hora", "utilizacao_max_mediana", "atraso_155_ms_mediana",
                                             "congestionada", "obs"], rows)


# ------------------------------------------------------------------ figura 2: B a 1× (6d, con las reglas sin vencimiento), emulación y simulador
def fig_B():
    x = list(range(len(HB)))
    fig, ax = plt.subplots(figsize=(6.6, 3.7))
    rows = []
    for key, simkey in (("dr", "sp"), ("ipa", "ipa")):
        u = [f(B[h][key], "u_med") for h in HB]
        line(ax, x, u, key)
        sim = [SIMB[h][simkey] for h in HB]
        lab, col, mk = SYS[key]
        ax.plot(x, sim, marker=mk, ms=9, mfc="none", mec=col, mew=1.1, ls="none", zorder=Z[key] + 0.2)
        for h, ui, si in zip(HB, u, sim):
            rows.append((lab, h, "%.4f" % ui, "%.3f" % si, "não conta" if B[h][key]["valid"] != "True" else ""))
    assert all(B[h][k]["valid"] == "True" for h in HB for k in ("ipa", "dr")), "en B a 1× (6d) cuentan todas"
    ax.set_ylim(0.2, 0.66)
    ax.yaxis.set_major_locator(FixedLocator([0.2, 0.3, 0.4, 0.5, 0.6]))
    ax.yaxis.set_major_formatter(virg("%.1f"))
    ax.set_ylabel("Utilização máxima por sentido\n(mediana das rodadas)")
    grid_y(ax)
    ax.set_xticks(x)
    ax.set_xticklabels(HB)
    ax.set_xlabel("Hora da matriz de tráfego (h)")
    ax.set_xlim(-0.5, len(HB) - 0.5)
    hs = [handle("ipa", lab="IPA em linha (emulação)"), handle("ipa", ls=None, hollow=True, lab="IPA em linha (simulador)"),
          handle("dr", lab="DRSIR original (emulação)"),
          handle("dr", ls=None, hollow=True, lab="caminho mais curto (simulador; ≈ DRSIR original)")]
    for h_ in hs[1::2]:
        h_.set_markersize(8)
        h_.set_markerfacecolor("none")
    ax.legend(handles=hs, loc="upper left", bbox_to_anchor=(0.0, 1.22), ncol=2, columnspacing=1.4, handlelength=2.2)
    save(fig, "fig2_cenario_B_1x")
    write_csv("fig2_cenario_B_1x.csv", ["sistema", "hora", "emulacao_utilizacao_max_mediana", "simulador", "obs"], rows)


# ------------------------------------------------------------------ figura 3: 6b, A a 1×: mediana, media y pico
def fig_6b_A():
    x = list(range(len(H6)))
    fig, axes = plt.subplots(3, 1, figsize=(6.6, 7.6), sharex=True, gridspec_kw={"hspace": 0.38})
    titles = ["(a) Mediana das rodadas (a medida fixada antes)", "(b) Média das rodadas (pós-hoc)",
              "(c) Pico: a rodada mais carregada"]
    rows = []
    for k, ax in enumerate(axes):
        for key in ("dr", "ipa"):
            if k == 0:
                y = [f(A6[h][key], "u_med") for h in H6]
            elif k == 1:
                y = [A_POST[h][key]["mean"] for h in H6]
            else:
                y = [f(A6[h][key], "u_max") for h in H6]
            line(ax, x, y, key)
            for h, yi in zip(H6, y):
                rows.append((SYS[key][0], ("mediana", "media_poshoc", "pico")[k], h, "%.4f" % yi))
        ax.set_title(titles[k])
        grid_y(ax)
    for ax in axes[:2]:
        ax.set_ylim(0.1, 0.36)
        ax.yaxis.set_major_locator(FixedLocator([0.10, 0.15, 0.20, 0.25, 0.30, 0.35]))
        ax.yaxis.set_major_formatter(virg("%.2f"))
    axes[2].set_ylim(0.2, 1.45)
    axes[2].yaxis.set_major_locator(FixedLocator([0.2, 0.4, 0.6, 0.8, 1.0, 1.2, 1.4]))
    axes[2].yaxis.set_major_formatter(virg("%.1f"))
    threshold(axes[2], 1.0, "capacidade do enlace", len(H6) - 0.6)
    axes[1].set_ylabel("Utilização máxima por sentido")
    axes[2].set_xticks(x)
    axes[2].set_xticklabels(H6)
    axes[2].set_xlabel("Hora da matriz de tráfego (h). Cenário A: o tráfego do artigo, que muda a cada 6 s")
    axes[2].set_xlim(-0.5, len(H6) - 0.5)
    fig.legend(handles=[handle("ipa"), handle("dr")], loc="upper left", bbox_to_anchor=(0.09, 0.955), ncol=2)
    save(fig, "fig3_6b_cenario_A")
    write_csv("fig3_6b_cenario_A.csv", ["sistema", "estatistica", "hora", "utilizacao_max"], rows)


# ------------------------------------------------------------------ figura 4: el ajuste del arranque (T81)
def fig_ajuste():
    fig, ax = plt.subplots(figsize=(6.6, 3.4))
    col = SYS["ipa"][1]
    sn = [(t, u) for t, u in SER_NIGHT if t <= 280]
    sf = [(t, u) for t, u in SER_FIX if t <= 280]
    tn, un = zip(*sn)
    tf, uf = zip(*sf)
    ax.plot(tn, un, color=GRAY, lw=1.6, marker="o", ms=4.5, mfc=GRAY, mec=SURF, mew=1.0, zorder=2)
    ax.plot(tf, uf, color=col, lw=1.6, marker="o", ms=4.5, mfc=col, mec=SURF, mew=1.0, zorder=3)
    mn = f(NIGHT["21"]["ipa"], "u_med")
    mf = f(T81_OFF["21"]["ipa"], "u_med")
    ax.text(tn[-1] + 6, un[-1], "sem o ajuste\nmediana %s" % c(mn), color=INK2, fontsize=7.5, va="center")
    ax.text(tf[-1] + 6, uf[-1], "com o ajuste\nmediana %s" % c(mf), color=INK, fontsize=7.5, va="center")
    ax.axvspan(20, 270, color=GRID, alpha=0.35, lw=0, zorder=0)
    ax.text(145, 0.05, "regime (20 a 270 s): onde se mede", color=INK2, fontsize=7.5, ha="center")
    ax.set_xlim(0, 330)
    ax.set_ylim(0, 0.75)
    ax.yaxis.set_major_locator(FixedLocator([0.0, 0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7]))
    ax.yaxis.set_major_formatter(virg("%.1f"))
    ax.set_xlabel("Segundos desde o lançamento dos clientes")
    ax.set_ylabel("Utilização máxima por sentido\n(por rodada de 10 s)")
    grid_y(ax)
    hs = [Line2D([0], [0], color=GRAY, lw=1.6, marker="o", ms=4.5, mfc=GRAY, mec=SURF,
                 label="IPA em linha sem o ajuste (1ª noite de carga alta, 21 h)"),
          Line2D([0], [0], color=col, lw=1.6, marker="o", ms=4.5, mfc=col, mec=SURF,
                 label="IPA em linha com o ajuste (verificação, 21 h)")]
    ax.legend(handles=hs, loc="upper left", bbox_to_anchor=(0.0, 1.2), ncol=1)
    save(fig, "fig4_ajuste_partida")
    write_csv("fig4_ajuste_partida.csv", ["serie", "segundos", "utilizacao_max"],
              [("sem_ajuste", "%.1f" % t, "%.4f" % u) for t, u in SER_NIGHT] +
              [("com_ajuste", "%.1f" % t, "%.4f" % u) for t, u in SER_FIX])




# ------------------------------------------------------------------ figura 5: la 6e, A a 3,5× (DD105)
def fig_6e():
    x = list(range(len(HE)))
    fig, (a1, a2) = plt.subplots(2, 1, figsize=(6.6, 6.4), gridspec_kw={"hspace": 0.42, "height_ratios": [1.35, 0.75]})
    zord = {"ipa": 6, "on": 5, "dr": 4}
    rows = []
    for key in ("on", "dr", "ipa"):
        u = [f(E[h][key], "u_med") for h in HE]
        hol = [E[h][key]["valid"] != "True" for h in HE]
        lab, col, mk = SYS[key]
        if key == "on":   # la regla base queda casi encima de la IPA: va debajo, como un halo
            a1.plot(x, u, color=col, lw=4.2, alpha=0.55, zorder=zord[key], solid_capstyle="round")
        else:
            a1.plot(x, u, color=col, lw=1.6, zorder=zord[key], solid_capstyle="round", solid_joinstyle="round")
            for xi, yi, hi in zip(x, u, hol):
                a1.plot([xi], [yi], marker=mk, ms=5.5, mfc=SURF if hi else col, mec=col if hi else SURF, mew=1.2,
                        ls="none", zorder=zord[key] + 0.1)
        for h, ui, hi in zip(HE, u, hol):
            r = E[h][key]
            rows.append((lab, h, "%.4f" % ui, "%.4f" % f(r, "u_med_conv"), "%.2f" % f(r, "d155_med"), r["congested"],
                         "%.4f" % f(r, "loss"), r["clients"], "%.2f" % f(r, "delay"), "não conta" if hi else ""))
    threshold(a1, 1.0, "capacidade do enlace", 2.35)   # à esquerda, onde as linhas ficam abaixo de 1
    a1.set_ylim(0.6, 1.3)
    a1.yaxis.set_major_locator(FixedLocator([0.6, 0.7, 0.8, 0.9, 1.0, 1.1, 1.2, 1.3]))
    a1.yaxis.set_major_formatter(virg("%.1f"))
    a1.set_ylabel("Utilização máxima por sentido\n(mediana ponderada das rodadas)")
    a1.set_title("(a) Utilização do enlace mais carregado, rodadas de 20 a 135 s")
    grid_y(a1)
    a1.set_xticks(x)
    a1.set_xticklabels(HE)
    a1.set_xlim(-0.5, len(HE) - 0.5)
    hs = [handle("ipa"), Line2D([0], [0], color=SYS["on"][1], lw=4.2, alpha=0.55, label=SYS["on"][0]), handle("dr"),
          handle("dr", ls=None, hollow=True, lab="não conta (regra de saúde)")]
    a1.legend(handles=hs, loc="upper left", bbox_to_anchor=(-0.02, 1.27), ncol=2, columnspacing=1.4, handlelength=2.2)
    ys = {}
    for r, key in enumerate(("ipa", "on", "dr")):
        y = 2 - r
        ys[r] = y
        n_cong = 0
        for j, h in enumerate(HE):
            row = E[h][key]
            cong = row["congested"] == "True"
            valid = row["valid"] == "True"
            n_cong += cong and valid
            fc = INK2 if cong else "#f1f1f1"
            a2.add_patch(plt.Rectangle((j - 0.46, y - 0.42), 0.92, 0.84, facecolor=fc, edgecolor="none"))
            dv = float(row["d155_med"])
            txt = ("%d" % round(dv)) if dv >= 100 else c(dv, 1)
            a2.text(j, y, txt + ("†" if not valid else ""), ha="center", va="center", fontsize=6.8,
                    color=SURF if cong else INK2)
        a2.text(len(HE) - 0.3, y, "%d de %d" % (n_cong, sum(1 for h in HE if E[h][key]["valid"] == "True")),
                ha="left", va="center", fontsize=7.5, color=INK)
        lab, col, mk = SYS[key]
        if key == "on":
            a2.plot([-0.78], [y], marker="s", ms=7.5, mfc=col, mec="none", alpha=0.55, ls="none", clip_on=False)
        else:
            a2.plot([-0.78], [y], marker=mk, ms=5.5, mfc=col, mec=SURF, mew=1.0, ls="none", clip_on=False)
    a2.set_xlim(-0.5, len(HE) - 0.5)
    a2.set_ylim(-0.6, 2.6)
    a2.set_yticks([ys[r] for r in range(3)])
    a2.set_yticklabels([SYS[k][0] for k in ("ipa", "on", "dr")])
    a2.tick_params(axis="y", length=0, pad=19)
    a2.set_xticks(x)
    a2.set_xticklabels(HE)
    a2.tick_params(axis="x", length=0)
    for sp_ in ("left", "bottom"):
        a2.spines[sp_].set_visible(False)
    a2.set_xlabel("Hora da matriz de tráfego (h). Cenário A (o tráfego do artigo), com 3,5 vezes a carga")
    a2.set_title("(b) Horas com congestionamento: atraso nos enlaces de 1,55 Mbit/s, em ms\n     (mediana das fotos de 20 a 135 s); em cinza escuro, mais de 5 ms")
    a2.text(len(HE) - 0.3, 2.45, "horas", ha="left", va="bottom", fontsize=7.5, color=INK2)
    save(fig, "fig5_cenario_A_carga_alta")
    write_csv("fig5_cenario_A_carga_alta.csv", ["sistema", "hora", "utilizacao_max_mediana_ponderada",
                                                 "utilizacao_max_mediana_convencao", "atraso_155_ms_mediana", "congestionada",
                                                 "perda_pct", "clientes", "atraso_fig4_ms", "obs"], rows)


fig_noite()
fig_B()
fig_6b_A()
fig_ajuste()
fig_6e()
print("figuras: listas")


# ------------------------------------------------------------------ tablas (Markdown y LaTeX)
MD, TEX = [], []


def tex_escape(t):
    rep = [("\\", "\\textbackslash{}"), ("&", "\\&"), ("%", "\\%"), ("_", "\\_"), ("#", "\\#"), ("†", "\\textdagger{}"),
           ("×", "$\\times$"), ("≈", "$\\approx$"), ("≤", "$\\le$"), ("→", "$\\rightarrow$"), ("¹", "\\textsuperscript{1}"),
           ("²", "\\textsuperscript{2}"), ("~", "$\\sim$")]
    for a, b in rep:
        t = t.replace(a, b)
    return t


def tex_head(h, width=13):
    """Encabezado en dos o tres líneas (tabular anidado), para que la tabla quepa en la página."""
    words, lines, cur = h.split(), [], ""
    for w in words:
        if cur and len(cur) + 1 + len(w) > width:
            lines.append(cur)
            cur = w
        else:
            cur = (cur + " " + w).strip()
    lines.append(cur)
    if len(lines) == 1:
        return tex_escape(h)
    return "\\begin{tabular}[b]{@{}c@{}}" + "\\\\".join(tex_escape(l) for l in lines) + "\\end{tabular}"


def table(label, caption, header, rows, notes, align=None):
    MD.append("**%s.** %s\n" % (label, caption))
    MD.append("| " + " | ".join(header) + " |")
    MD.append("|" + "|".join(["---"] * len(header)) + "|")
    for r in rows:
        MD.append("| " + " | ".join(r) + " |")
    MD.append("")
    for n in notes:
        MD.append("%s  " % n)
    MD.append("\n")
    al = re.sub(r"p\{([^}]*)\}", r">{\\raggedright\\arraybackslash}p{\1}", align or ("l" + "r" * (len(header) - 1)))
    TEX.append("\\begin{table}[htbp]\n\\centering\\small\n\\caption{%s}\n\\label{tab:%s}" % (
        tex_escape(caption), re.sub(r"\W+", "_", label.lower())))
    TEX.append("\\begin{tabular}{%s}\n\\toprule" % al)
    TEX.append(" & ".join(tex_head(h) for h in header) + " \\\\\n\\midrule")
    for r in rows:
        TEX.append(" & ".join(tex_escape(x) for x in r) + " \\\\")
    TEX.append("\\bottomrule\n\\end{tabular}")
    if notes:
        TEX.append("\\par\\smallskip\\begin{minipage}{\\linewidth}\\footnotesize " +
                   " \\\\ ".join(tex_escape(n) for n in notes) + "\\end{minipage}")
    TEX.append("\\end{table}\n")


def sig(t):
    a, e, n = t
    return "%d-%d-%d%s" % (a, e, n, " (passa)" if a >= need else "")


# Tabela 1: la primera noche de carga alta, uso máximo por hora
need = 10
rows = []
for h in NH:
    r = [h]
    for k in LEG_ORDER:
        row = NIGHT[h][k]
        v = c(f(row, "u_med")) + ("*" if row["congested"] == "True" else "") + ("†" if row["valid"] != "True" else "")
        r.append(v)
    rows.append(r)
rows.append(["horas com congestionamento"] + ["%d de 12" % sum(1 for h in NH if NIGHT[h][k]["congested"] == "True"
                                                                  and NIGHT[h][k]["valid"] == "True") for k in LEG_ORDER])
table("Tabela 1", "Carga alta (2×, cenário B), 1ª noite (26-27/11): utilização máxima por sentido, mediana das rodadas de 20 a 270 s",
      ["Hora", "IPA em linha", "guloso em linha", "caminho por capacidade", "caminho mais curto", "DRSIR original",
       "DRSIR com ajustes¹"], rows,
      ["¹ Uma versão do DRSIR com ajustes de implementação.",
       "* Hora com congestionamento: a mediana do atraso nos enlaces de 1,55 Mbit/s passa de 5 ms.",
       "† Não conta pela regra de saúde (CPU alheia à execução); o teste de sinal conta essa hora como empate.",
       "Uma execução por sistema e hora; as 12 horas são as réplicas."], align="p{2.1cm}cccccc")

# Tabela 2: la repetición (2ª noche), IPA y DRSIR original en las dos noches
u_n2_19_night = [r for r in csv.DictReader(open(N2_CSV)) if r["system"] == "ipa" and r["hour"] == "19"]
d_ipa_n = {h: abs(f(N2[h]["ipa"], "u_med") - f(NIGHT[h]["ipa"], "u_med")) for h in NH}
d_dr_n = {h: abs(f(N2[h]["dr"], "u_med") - f(NIGHT[h]["dr"], "u_med")) for h in NH}
assert max(v for h, v in d_ipa_n.items() if h != "21") <= 0.0055 and max(d_dr_n.values()) <= 0.0105, (d_ipa_n, d_dr_n)
assert [h for h in NH if NIGHT[h]["dr"]["congested"] == "True"] == [h for h in NH if N2[h]["dr"]["congested"] == "True"]
rows = []
for h in NH:
    cell = lambda row: c(f(row, "u_med")) + ("*" if row["congested"] == "True" else "") + ("†" if row["valid"] != "True" else "")
    rows.append([h, cell(NIGHT[h]["ipa"]), cell(N2[h]["ipa"]), cell(NIGHT[h]["dr"]), cell(N2[h]["dr"])])
cnt = lambda data, k: "%d de 12" % sum(1 for h in NH if data[h][k]["congested"] == "True" and data[h][k]["valid"] == "True")
rows.append(["horas com congestionamento", cnt(NIGHT, "ipa"), cnt(N2, "ipa"), cnt(NIGHT, "dr"), cnt(N2, "dr")])
table("Tabela 2", "Carga alta (2×, cenário B): a repetição. IPA em linha e DRSIR original na 1ª noite (26-27/11) e na 2ª (30/11)",
      ["Hora", "IPA em linha, 1ª noite", "IPA em linha, 2ª noite", "DRSIR original, 1ª noite", "DRSIR original, 2ª noite"], rows,
      ["Utilização máxima por sentido, mediana das rodadas de 20 a 270 s. * Hora com congestionamento, como na Tabela 1.",
       "2ª noite: só os dois sistemas, alternados hora a hora; as horas 19 e 21 rodaram na continuação da manhã, com as duas "
       "execuções de cada hora na mesma sessão e uma âncora que repetiu a da noite (atraso +0,011 ms). Às 19 h conta a IPA da "
       "continuação (%s); a da noite deu %s." % (c(f(N2["19"]["ipa"], "u_med")),
                                                   c(f(sorted(u_n2_19_night, key=lambda r: r["run"])[0], "u_med"))),
       "Entre as noites, o DRSIR original difere 0,010 ou menos e congestiona nas mesmas 6 horas; a IPA difere 0,005 ou "
       "menos, exceto às 21 h: a 2ª noite já usa o ajuste da partida (Tabela 7), com o qual a IPA deu 0,482 na verificação de 27/11.",
       "Duas execuções por sistema e hora, em noites diferentes; cada noite tem seu teste de sinal (Tabela 3)."],
      align="p{2.1cm}cccc")

# Tabela 3: pruebas de signo a 2× (las dos noches)
REFS_PT = [("DRSIR original", "DRSIR original"), ("DRSIR con ajustes", "DRSIR com ajustes¹"),
           ("camino más corto", "caminho mais curto"), ("camino por capacidad", "caminho por capacidade")]
rows = []
for mine, mine_pt in (("IPA en línea", "IPA em linha"), ("voraz en línea", "guloso em linha")):
    for ref, ref_pt in REFS_PT:
        v = NSIGNS[(mine, ref)]
        rows.append(["1ª noite: %s × %s" % (mine_pt, ref_pt)] + ["%s%s" % (t, " (passa)" if p else "") for t, p in v])
v = N2SIGNS[("IPA en línea", "DRSIR original")]
rows.append(["2ª noite: IPA em linha × DRSIR original"] + ["%s%s" % (t, " (passa)" if p else "") for t, p in v])
table("Tabela 3", "Carga alta: testes de sinal por hora (12 horas; passa com 10 ou mais a favor, P = 0,019)",
      ["Comparação", "Utilização máxima", "Congestionamento", "Perda (iperf3)", "Atraso"], rows,
      ["Horas a favor-empate-contra. Tolerâncias fixadas antes: 0,005 na utilização, 0,05 ms no atraso e 0,001 ponto "
       "percentual na perda. No congestionamento, a favor quando a referência congestiona e o sistema próprio não.",
       "¹ Uma versão do DRSIR com ajustes de implementação.",
       "Na 1ª noite, a única hora contra (atraso da IPA × DRSIR original, às 21 h) é de 0,051 ms; o guloso em linha, com o mesmo "
       "roteamento da IPA, teve o mesmo atraso do DRSIR. Na 2ª noite, o empate no atraso é às 19 h (0,01 ms)."],
      align="p{4.3cm}cccc")

# Tabela 4: B a 1× (6d, con las reglas sin vencimiento)
need = 12
rows = []
for h in HB:
    i, d = B[h]["ipa"], B[h]["dr"]
    rows.append([h, c(f(i, "u_med")), c(f(d, "u_med")), c(SIMB[h]["ipa"]),
                 c(SIMB[h]["sp"]), c(f(i, "u_max")), c(f(d, "u_max")) + (" (%d)" % int(d["rounds_over"]) if int(d["rounds_over"]) else "")])
assert all(f(B[h]["ipa"], "loss") == 0 for h in HB)
n_loss_dr = sum(1 for h in HB if f(B[h]["dr"], "loss") > 0)
d12 = f(B6["12"]["ipa"], "u_med") - f(B["12"]["ipa"], "u_med")
d_other = max(abs(f(B6[h]["ipa"], "u_med") - f(B[h]["ipa"], "u_med")) for h in HB if h != "12")
assert d_other <= 0.002 and 0.007 < d12 < 0.009, (d_other, d12)
table("Tabela 4", "Cenário B a 1× (carga real), 30/11: utilização máxima por sentido na emulação e no simulador",
      ["Hora", "IPA em linha", "DRSIR original", "IPA em linha (simulador)", "caminho mais curto (simulador)",
       "pico da IPA", "pico do DRSIR"], rows,
      ["Emulação: mediana das rodadas de 20 a 270 s; pico: a rodada mais carregada%s. "
       "O simulador foi calculado antes; o caminho mais curto é a referência do DRSIR original no simulador."
       % (" (entre parênteses, rodadas acima de 1)" if any(int(B[h]["dr"]["rounds_over"]) for h in HB) else
          "; nenhuma rodada passou de 1"),
       "Todas as execuções contam: com a correção na instalação de regras do sistema próprio (as regras não expiram por "
       "inatividade), todos os clientes de iperf3 completaram. Na primeira execução (27-28/11), 6 execuções da IPA não "
       "contaram porque 1 ou 2 clientes de fluxos ínfimos (0,0 kbit/s) perderam a conexão de controle no fim; ela está na Tabela 6.",
       "Entre as duas execuções, a IPA difere 0,002 ou menos em 15 horas; às 12 h, %s, porque em 27-28/11 mudou 85 pares "
       "no meio da execução e em 30/11 não mudou nenhum. O DRSIR original difere 0,0015 ou menos." % c(d12),
       "Nenhum dos dois sistemas congestionou em nenhuma hora pela medida fixada antes. A IPA não perdeu pacotes; o DRSIR "
       "original perdeu 1 pacote em %d horas, abaixo da tolerância." % n_loss_dr])

# Tabela 5: A a 1× (6b)
rows = []
for h in H6:
    i, d = A6[h]["ipa"], A6[h]["dr"]
    rows.append([h, "%s / %s" % (c(f(i, "u_med")), c(f(d, "u_med"))),
                 "%s / %s" % (c(A_POST[h]["ipa"]["wmed"]), c(A_POST[h]["dr"]["wmed"])),
                 "%s / %s" % (c(A_POST[h]["ipa"]["mean"]), c(A_POST[h]["dr"]["mean"])),
                 "%s / %s" % (c(f(i, "u_max")), c(f(d, "u_max")))])
table("Tabela 5", "Cenário A a 1× (o tráfego do artigo), 27-28/11: utilização máxima por sentido, IPA em linha / DRSIR original",
      ["Hora", "Mediana (fixada antes)", "Mediana ponderada (pós-hoc)", "Média (pós-hoc)", "Pico"], rows,
      ["Rodadas de 10 s de 20 a 270 s; em A, o tráfego dura ~170 s e a mediana cai na descida do tráfego.",
       "Mediana ponderada: cada roteamento pesa a fração da rodada em que esteve em vigor. A medida fixada antes avalia cada "
       "rodada com os caminhos do seu início, e a IPA instala ~0,8 s depois: em A, onde ela muda em quase todo ciclo, cada rodada "
       "fica com a decisão anterior.",
       "Os valores pós-hoc foram recalculados dos dados brutos; para o DRSIR, podem diferir ~0,01 de um recálculo na máquina de origem."],
      align="ccccc")

# Tabela 6: pruebas de signo a 1×
alt_w = {h: (A_POST[h]["ipa"]["wmed"], A_POST[h]["dr"]["wmed"]) for h in H6}
rows = [["B, 30/11 (com a correção): medida fixada antes"] + [sig(sign_counts(B, "ipa", "dr", k)) for k in ("u_med", "congested", "loss", "delay")],
        ["B, 27-28/11 (primeira execução): regra de saúde"] + [sig(sign_counts(B6, "ipa", "dr", k)) for k in ("u_med", "congested", "loss", "delay")],
        ["B, 27-28/11: contando as 6 execuções que não contam"] +
        [sig(sign_counts(B6, "ipa", "dr", k, mode="todas")) for k in ("u_med", "congested", "loss", "delay")],
        ["A, 27-28/11: medida fixada antes"] + [sig(sign_counts(A6, "ipa", "dr", k)) for k in ("u_med", "congested", "loss", "delay")],
        ["A, 27-28/11: mediana ponderada (pós-hoc)", sig(sign_counts(A6, "ipa", "dr", "u_med", alt=alt_w)), "—", "—", "—"]]
assert rows[0][1].startswith("13-3-0") and rows[0][4].startswith("7-6-3"), rows[0]
table("Tabela 6", "Carga real (1×): testes de sinal, IPA em linha × DRSIR original (16 horas; passa com 12 ou mais a favor, P = 0,038)",
      ["Cenário e leitura", "Utilização máxima", "Congestionamento", "Perda (iperf3)", "Atraso"], rows,
      ["Horas a favor-empate-contra, com as tolerâncias da Tabela 3. Em B, a execução que vale é a de 30/11, como ficou "
       "escrito antes de rodá-la; a de 27-28/11 fica como primeira execução.",
       "Em B, as horas da noite (19 a 03 h) se decidem por milésimos: o simulador previa empate nas 6 horas em que o enlace "
       "11→10 é o mais carregado com qualquer roteamento.",
       "No atraso de B, as 3 horas contra (07, 10 e 13 h) são de 0,07 a 0,12 ms, dentro da variação da própria medida: a IPA, "
       "com o mesmo roteamento, variou até 0,10 ms entre 27-28/11 e 30/11."], align="p{4.3cm}cccc")

# Tabela 7: el ajuste del arranque
rows = []
for s_, h, ch_n, ch_f, u_n, u_f in T81_ROWS:
    fmt = lambda ch: ", ".join("ciclo %d (%d)" % x for x in ch) or "nenhuma"
    rows.append([SYS[s_][0], h, fmt(ch_n), c(u_n), fmt(ch_f), c(u_f)])
table("Tabela 7", "Ajuste da partida: a primeira janela com tráfego não decide (cenário B a 2×, verificação de 27/11)",
      ["Sistema", "Hora", "Sem o ajuste: mudanças (pares)", "Utilização", "Com o ajuste: mudanças (pares)", "Utilização"], rows,
      ["Sem o ajuste: a 1ª noite de carga alta. O ciclo 1 decide ~7 s depois do lançamento dos clientes, com ~40 % da demanda, e o "
       "limiar de estabilidade de 1 % trava a correção (às 17 e 21 h a decisão do ciclo 1 ficou até o fim). A 2ª noite e B a 1× "
       "de 30/11 já usam o ajuste.",
       "Utilização: máxima por sentido, mediana das rodadas de 20 a 270 s. Uma execução por sistema e hora."],
      align="p{3.1cm}cp{3.3cm}cp{2.4cm}c")


# Tabela 8: la 6e, A a 3,5× (DD105), uso máximo ponderado por hora
need = 10
cell = lambda row: c(f(row, "u_med")) + ("*" if row["congested"] == "True" else "") + ("†" if row["valid"] != "True" else "")
rows = []
for h in HE:
    i, o, d = E[h]["ipa"], E[h]["on"], E[h]["dr"]
    rows.append([h, cell(i), cell(o), cell(d), "%s / %s" % (c(f(i, "loss"), 2), c(f(d, "loss"), 2) + ("†" if d["valid"] != "True" else "")),
                 "%s / %s" % (c(f(i, "delay"), 1), c(f(d, "delay"), 1) + ("†" if d["valid"] != "True" else ""))])
cntE = lambda k: "%d de %d" % (sum(1 for h in HE if E[h][k]["congested"] == "True" and E[h][k]["valid"] == "True"),
                               sum(1 for h in HE if E[h][k]["valid"] == "True"))
rows.append(["horas com congestionamento", cntE("ipa"), cntE("on"), cntE("dr"), "", ""])
d11 = E["11"]["dr"]
assert E["12"]["dr"]["valid"] != "True" and f(d11, "u_med") < f(E["11"]["ipa"], "u_med") and d11["congested"] == "True"
table("Tabela 8", "Cenário A com carga alta (3,5×), 01/12: utilização máxima por sentido, mediana ponderada das rodadas de 20 a 135 s",
      ["Hora", "IPA em linha", "guloso em linha", "DRSIR original", "Perda (%): IPA / DRSIR", "Atraso (ms): IPA / DRSIR"], rows,
      ["Regra do cenário A, fixada antes de rodar: rodadas de 20 a 135 s (em A, o tráfego vai de ~5 a ~140 s); em cada rodada, "
       "cada roteamento pesa o tempo em que esteve em vigor. A leitura do cenário B (os caminhos do início da rodada) está na Tabela 9.",
       "* Hora com congestionamento: a mediana do atraso nos enlaces de 1,55 Mbit/s, nas fotos da mesma janela, passa de 5 ms.",
       "† Não conta pela regra de saúde (CPU média durante o tráfego de %s %%, com limite de 10 %% em A); o teste de sinal conta "
       "essa hora como empate." % c(float(re.search(r"CPU=([\d.]+)", E["12"]["dr"]["health"]).group(1)), 1),
       "Às 11 h, o DRSIR troca de caminhos a cada volta entre rotas com gargalos diferentes: na média da rodada, sua utilização "
       "máxima cai (%s), mas ele congestiona (%s ms) e perde %s vezes mais pacotes que a IPA." % (
           c(f(d11, "u_med")), "%d" % round(f(d11, "d155_med")), c(f(d11, "loss") / f(E["11"]["ipa"], "loss"), 1)),
       "Perda de iperf3 sobre os clientes que completaram. O DRSIR teve mais clientes incompletos (48 de 72, contra 8 da IPA), "
       "então sua perda é um limite inferior. Atraso: o da Fig. 4.",
       "Uma execução por sistema e hora; as 12 horas são as réplicas."], align="cccccc")

# Tabela 9: pruebas de signo de la 6e
conv = lambda a, b: {h: (f(E[h][a], "u_med_conv"), f(E[h][b], "u_med_conv")) for h in HE}
rows, got = [], {}
for mine, ref, lab in (("ipa", "dr", "IPA em linha × DRSIR original"), ("on", "dr", "guloso em linha × DRSIR original"),
                       ("ipa", "on", "IPA em linha × guloso em linha")):
    t = [sign_counts(E, mine, ref, "u_med"), sign_counts(E, mine, ref, "u_med", alt=conv(mine, ref)),
         sign_counts(E, mine, ref, "congested"), sign_counts(E, mine, ref, "loss"), sign_counts(E, mine, ref, "delay")]
    got[(mine, ref)] = ["%d-%d-%d" % x for x in t]
    rows.append([lab] + [sig(x) for x in t])
assert got[("ipa", "dr")] == ["10-1-1", "9-2-1", "4-8-0", "9-2-1", "10-2-0"], got
assert got[("on", "dr")] == ["10-1-1", "9-2-1", "4-8-0", "9-2-1", "10-1-1"], got
assert got[("ipa", "on")] == ["0-7-5", "2-9-1", "0-12-0", "7-3-2", "3-3-6"], got
res = open(E_RES, encoding="utf-8").read()
assert "uso máximo 10-1-1 PASA; congestión 4-8-0; pérdida 9-2-1; retardo 10-2-0 PASA" in res
table("Tabela 9", "Cenário A com carga alta (3,5×): testes de sinal por hora (12 horas; passa com 10 ou mais a favor, P = 0,019)",
      ["Comparação", "Utilização (fixada antes)", "Utilização (leitura de B)", "Congestionamento", "Perda (iperf3)", "Atraso"], rows,
      ["Horas a favor-empate-contra, com as tolerâncias da Tabela 3. A hora das 12 h conta como empate nas comparações com o "
       "DRSIR (Tabela 8, †).",
       "Utilização fixada antes: a mediana ponderada da Tabela 8. Leitura de B: cada rodada com os caminhos do seu início; em A, "
       "onde os sistemas mudam de caminho quase a cada ciclo, ela fica com a decisão anterior. Informada ao lado, não decide.",
       "IPA × guloso: com a mesma demanda medida, os dois decidem igual em 10 das 12 horas (simulador, pós-hoc); na emulação, "
       "as diferenças vêm de a demanda variar entre execuções (até 0,024 para o mesmo guloso)."], align="p{4.3cm}ccccc")

open(os.path.join(OUT, "tabelas.md"), "w").write(
    "# Tabelas para o relatório final de RL (IA368FF)\n\nVersão 3, gerada por `figuras_rl_v3.py` em 01/12/2026, a partir das saídas de "
    "`night_compare.py` e de `a_compare.py` (medidas fixadas antes) e das execuções brutas (o que está marcado como pós-hoc).\n\n" + "\n".join(MD))
open(os.path.join(OUT, "tabelas.tex"), "w").write(
    "%% Tabelas para o relatório final de RL (IA368FF), versão 3. Requer \\usepackage{booktabs}, \\usepackage{array} e \\usepackage{textcomp}.\n"
    "%% Geradas por figuras_rl_v3.py em 01/12/2026.\n\n" + "\n".join(TEX))
print("tablas: listas")
