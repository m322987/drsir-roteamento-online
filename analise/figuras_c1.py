"""Figuras del primer grupo de resultados (22 de noviembre de 2026): campaña c1 y ablación E1b.
Lee las tablas de c1_resultados.md (salida de c1_analysis.py) y curvas_val.csv; escribe PNG en <salida>.
Uso: python3 -I figuras_c1.py <c1_resultados.md> <curvas_val.csv> <carpeta de salida>
Colores (paleta validada con validate_palette.py, modo claro): DRSIR original = azul, DQN v1 = naranja;
el DRSIR con ajustes (c2) usará el aguamarina, con etiquetas directas por su contraste bajo."""
import csv
import os
import re
import sys

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

MD, CURVAS, OUT = sys.argv[1:4]
os.makedirs(OUT, exist_ok=True)
BLUE, ORANGE = "#2a78d6", "#eb6834"
INK, INK2, GRID, SURF = "#0b0b0b", "#52514e", "#e6e5e0", "#fcfcfb"
plt.rcParams.update({"font.family": "DejaVu Sans", "font.size": 9, "axes.edgecolor": GRID, "axes.labelcolor": INK2,
                     "xtick.color": INK2, "ytick.color": INK2, "axes.titlecolor": INK, "figure.facecolor": SURF,
                     "axes.facecolor": SURF, "axes.spines.top": False, "axes.spines.right": False,
                     "savefig.facecolor": SURF})


def tabla(seccion):
    """Filas de la primera tabla después del encabezado que empieza con `seccion`."""
    lineas = open(MD, encoding="utf-8").read().splitlines()
    i = next(k for k, l in enumerate(lineas) if l.startswith(seccion))
    filas, dentro = [], False
    for l in lineas[i + 1:]:
        if l.startswith("|"):
            dentro = True
            celdas = [c.strip() for c in l.strip("|").split("|")]
            if re.fullmatch(r"\d\d", celdas[0]):
                filas.append(celdas)
        elif dentro:
            break
    return filas


def par(celda):
    a, b = celda.split(" / ")
    return a, b


def num(s):
    return float(re.match(r"-?[\d.]+(e[+-]?\d+)?", s.strip()).group(0))


def rango(s):
    m = re.match(r"([\d.]+) \[([\d.]+); ([\d.]+)\]", s.strip())
    return float(m.group(1)), float(m.group(2)), float(m.group(3))


def ejes_horas(ax, horas):
    ax.set_xticks(range(len(horas)))
    ax.set_xticklabels(horas)
    ax.grid(axis="y", color=GRID, lw=0.8)
    ax.set_axisbelow(True)
    ax.tick_params(length=0)


def serie(ax, x, y, color, marca, etiqueta):
    ax.plot(x, y, color=color, lw=2, marker=marca, ms=6, markeredgecolor=SURF, markeredgewidth=1.5,
            label=etiqueta, zorder=3)


# ---------- Figura 1: escenario B por hora ----------
B = tabla("## 2. Escenario B")
horas = [f[0] for f in B]
x = range(len(horas))
ret = [tuple(map(num, par(f[1]))) for f in B]
umax = [tuple(map(num, par(f[4]))) for f in B]
fig, (a1, a2) = plt.subplots(2, 1, figsize=(8.2, 5.6), sharex=True, gridspec_kw={"hspace": 0.32})
serie(a1, x, [u[0] for u in umax], BLUE, "o", "DRSIR original")
serie(a1, x, [u[1] for u in umax], ORANGE, "s", "DQN v1 (nuestra)")
a1.set_ylabel("uso máximo medido")
a1.set_title("Uso máximo de los enlaces: menor con la DQN en las 16 horas", loc="left", fontsize=10)
a1.legend(frameon=False, loc="upper right", fontsize=8)
serie(a2, x, [r[0] for r in ret], BLUE, "o", "DRSIR original")
serie(a2, x, [r[1] for r in ret], ORANGE, "s", "DQN v1 (nuestra)")
a2.set_ylabel("retardo medio (ms)")
a2.set_title("Retardo medio de la red: igual salvo a las 05 y 07, donde DRSIR congestiona", loc="left", fontsize=10)
i5, i7 = horas.index("05"), horas.index("07")
a2.annotate("congestión de DRSIR", ((i5 + i7) / 2, max(ret[i5][0], ret[i7][0])), xytext=(0, 12),
            textcoords="offset points", ha="center", fontsize=8, color=INK2)
a2.set_ylim(0, max(r[0] for r in ret) * 1.35)
a2.set_xlabel("hora de la matriz (2 de enero de 2005)")
for ax in (a1, a2):
    ejes_horas(ax, horas)
fig.suptitle("Campaña c1, escenario B (la matriz completa a la vez, 280 s): DRSIR original frente a la DQN v1",
             x=0.01, ha="left", fontsize=11, color=INK)
fig.text(0.01, 0.005, "Una corrida por sistema y hora, alternadas, con cargador (herramientas v2.5, ventana fija de 295 s). "
         "Uso máximo = (tx+rx)/capacidad de un sentido, como lo mide DRSIR: puede llegar a 2.",
         fontsize=7.5, color=INK2)
fig.savefig(os.path.join(OUT, "c1_B_por_hora.png"), dpi=160, bbox_inches="tight")
plt.close(fig)

# ---------- Figura 2: uso medio por clase de enlace en B ----------
C = tabla("**Uso medio por clase de enlace en B**")
clases = ["100 Mbit/s", "25 Mbit/s", "1,55 Mbit/s"]
med = []
for j in range(3):
    d = [num(par(f[1 + j])[0]) for f in C]
    q = [num(par(f[1 + j])[1]) for f in C]
    med.append((sum(d) / len(d), sum(q) / len(q)))
fig, ax = plt.subplots(figsize=(6.4, 3.6))
w = 0.36
for j, (d, q) in enumerate(med):
    ax.bar(j - w / 2 - 0.01, d, w, color=BLUE, label="DRSIR original" if j == 0 else None, zorder=3)
    ax.bar(j + w / 2 + 0.01, q, w, color=ORANGE, label="DQN v1 (nuestra)" if j == 0 else None, zorder=3)
    ax.text(j - w / 2 - 0.01, d, "%.3f" % d, ha="center", va="bottom", fontsize=8, color=INK)
    ax.text(j + w / 2 + 0.01, q, "%.3f" % q, ha="center", va="bottom", fontsize=8, color=INK)
ax.set_xticks(range(3))
ax.set_xticklabels(["enlaces de " + c for c in clases])
ax.set_ylabel("uso medio (tx+rx / capacidad)")
ax.grid(axis="y", color=GRID, lw=0.8)
ax.set_axisbelow(True)
ax.tick_params(length=0)
ax.legend(frameon=False, loc="upper left", fontsize=8)
ax.set_title("El mecanismo: la DQN pasa tráfico a los enlaces de 100 Mbit/s", loc="left", fontsize=10.5, color=INK)
fig.text(0.01, -0.03, "Escenario B, c1: media de las 16 horas, entre los 20 y los 280 s de tráfico. "
         "La dirección del cambio es la misma en las 16 horas.", fontsize=7.5, color=INK2)
fig.savefig(os.path.join(OUT, "c1_B_uso_por_clase.png"), dpi=160, bbox_inches="tight")
plt.close(fig)

# ---------- Figura 3: escenario A por hora ----------
A = tabla("## 3. Escenario A")
horasA = [f[0] for f in A]
xa = range(len(horasA))
retA = [(rango(par(f[3])[0]), num(par(f[3])[1])) for f in A]
umA = [tuple(map(num, par(f[7]))) for f in A]
fig, (a1, a2) = plt.subplots(2, 1, figsize=(8.2, 5.6), sharex=True, gridspec_kw={"hspace": 0.32})
mid = [r[0][0] for r in retA]
lo = [r[0][0] - r[0][1] for r in retA]
hi = [r[0][2] - r[0][0] for r in retA]
a1.errorbar(xa, mid, yerr=[lo, hi], color=BLUE, lw=1.2, capsize=3, fmt="none", zorder=2)
serie(a1, xa, mid, BLUE, "o", "DRSIR original (media; barra = rango de sus corridas)")
serie(a1, xa, [r[1] for r in retA], ORANGE, "s", "DQN v1 (nuestra)")
a1.set_ylabel("retardo medio (ms)")
a1.set_ylim(1.4, 2.1)
a1.set_title("Retardo medio de la red: la DQN cae dentro del rango de DRSIR o muy cerca", loc="left", fontsize=10)
a1.legend(frameon=False, loc="upper right", fontsize=8)
serie(a2, xa, [u[0] for u in umA], BLUE, "o", "DRSIR original")
serie(a2, xa, [u[1] for u in umA], ORANGE, "s", "DQN v1 (nuestra)")
a2.set_ylabel("uso máximo medido")
a2.set_ylim(0, 0.7)
a2.set_title("Uso máximo: menor con la DQN en 15 de 16 horas, sin congestión en ninguno", loc="left", fontsize=10)
a2.set_xlabel("hora de la matriz (2 de enero de 2005)")
for ax in (a1, a2):
    ejes_horas(ax, horasA)
fig.suptitle("Escenario A (el del artículo: los flujos entran escalonados, ~22 % de la matriz a la vez)",
             x=0.01, ha="left", fontsize=11, color=INK)
fig.text(0.01, 0.005, "DRSIR: noche 1 y c1 (2 a 6 corridas por hora). DQN v1: una corrida por hora en c1. "
         "Herramientas v2.5, con cargador.", fontsize=7.5, color=INK2)
fig.savefig(os.path.join(OUT, "c1_A_por_hora.png"), dpi=160, bbox_inches="tight")
plt.close(fig)

# ---------- Figura 4: curvas de validación E1a y E1b ----------
rows = list(csv.DictReader(open(CURVAS, encoding="utf-8")))
fig, ax = plt.subplots(figsize=(7.2, 3.9))
for run in sorted({r["corrida"] for r in rows}):
    rr = sorted((int(r["episodio"]), float(r["val_J_sobre_voraz_castigo"])) for r in rows if r["corrida"] == run)
    e1b = run.startswith("e1b")
    ax.plot([a for a, _ in rr], [b for _, b in rr], color=ORANGE, lw=1.3 if e1b else 1.6, ls="--" if e1b else "-",
            alpha=0.9, zorder=2)
    if run == "e1b_s2":
        ax.annotate("E1b s2: se emula en p6", (rr[-1][0], rr[-1][1]), xytext=(-4, -12), textcoords="offset points",
                    fontsize=7.5, color=INK, ha="right")
v1 = next(float(r["val_J_sobre_voraz_castigo"]) for r in rows if r["corrida"] == "e1a_s1" and r["episodio"] == "500")
ax.plot([500], [v1], marker="o", ms=9, color=ORANGE, markeredgecolor=INK, zorder=4)
ax.annotate("v1 congelada (E1a s1, episodio 500)", (500, v1), xytext=(0, -16), textcoords="offset points",
            ha="center", fontsize=7.5, color=INK)
ax.plot([], [], color=ORANGE, lw=1.6, ls="-", label="E1a: afterstate (Q = r + γ·g)")
ax.plot([], [], color=ORANGE, lw=1.3, ls="--", label="E1b: Q directa")
ax.legend(frameon=False, loc="upper right", fontsize=8)
ax.set_xlabel("episodio")
ax.set_ylabel("J de validación / voraz")
ax.grid(axis="y", color=GRID, lw=0.8)
ax.set_axisbelow(True)
ax.tick_params(length=0)
ax.set_xlim(100, 1040)
ax.set_ylim(1.0, 1.52)
ax.set_title("Validación cada 125 episodios (9 de enero de 2005, 24 matrices; menos es mejor; 1 = voraz)",
             loc="left", fontsize=10, color=INK)
fig.text(0.01, -0.04, "Tres semillas por configuración, castigo por salto 0,01 en las dos. Entre un punto de control y el "
         "siguiente la curva sube o baja hasta ~5 %.", fontsize=7.5, color=INK2)
fig.savefig(os.path.join(OUT, "e1_validacion.png"), dpi=160, bbox_inches="tight")
plt.close(fig)
print("figuras en", OUT, sorted(os.listdir(OUT)))
