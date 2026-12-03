"""Gráfico: las cuatro métricas de DRSIR por hora, nuestras corridas frente a la Fig. 4 del artículo.
Uso: python3 -I plot_fig4.py <per_hour.csv> <salida.png> [configuración]"""
import csv
import math
import sys

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

src, out = sys.argv[1], sys.argv[2]
cfg = sys.argv[3] if len(sys.argv) > 3 else "drsir | A | x1 | orig"
rows = [r for r in csv.DictReader(open(src)) if r["config"] == cfg]
rows.sort(key=lambda r: r["hour"])
hours = [r["hour"] for r in rows]
x = list(range(len(rows)))

BLUE, ORANGE = "#2a78d6", "#eb6834"
INK, INK2, GRID, SURF = "#0b0b0b", "#5f5e5a", "#e6e5e0", "#fcfcfb"
PANELS = [("stretch", "Stretch medio", "%.2f"), ("delay_ms", "Retardo medio de los enlaces (ms)", "%.1f"),
          ("loss_pct", "Pérdida media (%)", "%.3f"), ("thr_kbps", "Throughput medio de los enlaces (kbit/s)", "%.0f")]

plt.rcParams.update({"font.family": "DejaVu Sans", "font.size": 9, "axes.edgecolor": GRID, "axes.labelcolor": INK2,
                     "xtick.color": INK2, "ytick.color": INK2, "axes.titlecolor": INK, "figure.facecolor": SURF,
                     "axes.facecolor": SURF})
fig, axes = plt.subplots(2, 2, figsize=(12, 7.2))
for ax, (m, title, fmt) in zip(axes.flat, PANELS):
    ours = [float(r[m + "_mean"]) for r in rows]
    ci = [float(r[m + "_ci95"]) if r[m + "_ci95"] not in ("", "nan") and not math.isnan(float(r[m + "_ci95"])) else 0.0
          for r in rows]
    art = [float(r[m + "_art"]) for r in rows]
    ax.plot(x, art, color=ORANGE, lw=2, ls="--", marker="s", ms=6, label="Artículo, Fig. 4 (leído a ojo)", zorder=2)
    ax.plot(x, ours, color=BLUE, lw=2, marker="o", ms=6, label="Nuestras corridas (media)", zorder=3,
            markeredgecolor=SURF, markeredgewidth=1.5)
    for xi, yi, ei, r in zip(x, ours, ci, rows):
        if ei > 0:
            ax.errorbar(xi, yi, yerr=ei, color=BLUE, lw=1.2, capsize=3, zorder=3)
    ax.set_title(title, loc="left", fontsize=10, pad=8)
    ax.set_xticks(x)
    ax.set_xticklabels(hours, rotation=0, fontsize=8)
    ax.grid(axis="y", color=GRID, lw=0.8)
    ax.set_axisbelow(True)
    for sp in ("top", "right"):
        ax.spines[sp].set_visible(False)
    lo = min(min(ours), min(art))
    ax.set_ylim(0 if m != "stretch" else 1.0, max(max(o + e for o, e in zip(ours, ci)), max(art)) * 1.12)
    up = 7 if art[-1] >= ours[-1] else -7
    ax.annotate("artículo", (x[-1], art[-1]), xytext=(6, up), textcoords="offset points", color=INK2, fontsize=8, va="center")
    ax.annotate("nosotros", (x[-1], ours[-1]), xytext=(6, -up), textcoords="offset points", color=INK2, fontsize=8, va="center")
    ax.set_xlabel("hora de la matriz (2 de enero de 2005)", fontsize=8)
    ax.set_xlim(-0.5, len(x) - 0.5 + 1.2)
h, l = axes[0, 0].get_legend_handles_labels()
fig.legend(h[::-1], l[::-1], loc="upper right", frameon=False, fontsize=9, ncol=2, bbox_to_anchor=(0.99, 0.995))
fig.suptitle("DRSIR en GÉANT-23, escenario A: noche 1 frente a la Fig. 4 del artículo", x=0.01, ha="left",
             fontsize=12, color=INK)
fig.text(0.01, 0.005, "Barras: IC 95 % en las horas con 5 repeticiones (00, 01 y 09); el resto, 1 corrida. "
         "Promedio de las fotos con tráfico. Las horas son las 16 matrices de la Fig. 4.", fontsize=8, color=INK2)
fig.tight_layout(rect=(0, 0.03, 1, 0.95))
fig.savefig(out, dpi=150)
print("ok", out)
