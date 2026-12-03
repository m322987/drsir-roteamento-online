"""Figuras do relatório final de IA368FF (2 de dezembro de 2026).

Uso: python3 -I figs_rl.py <noches_dir> <c1_resultados.md> <saida_dir>
  <noches_dir>: resultados/noites deste repositório
Gera, em PDF e EPS, ao largura de uma coluna IEEE (3,45 pol.):
  fig_c1_B        resultado intermediário, cenário B (DQN com a demanda conhecida x DRSIR)
  fig_B2x_noites  cenário B com carga 2x, duas noites: IPA em linha x DRSIR original
  fig_B1x_A35x    cenário B com a carga real (uso máximo) e cenário A com carga 3,5x (atraso)
  fig_ipa_guloso  diferença IPA - guloso em linha no uso máximo (B 2x, 1.a noite; A 3,5x)
Por sistema e hora vale a última execução válida (coluna valid), como na análise das noites.
"""
import csv, os, re, sys
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.ticker import FuncFormatter

NOCHES, C1MD, OUT = sys.argv[1], sys.argv[2], sys.argv[3]
os.makedirs(OUT, exist_ok=True)

plt.rcParams.update({
    "font.family": "DejaVu Sans", "font.size": 7.5, "axes.titlesize": 7.5, "axes.labelsize": 7.5,
    "legend.fontsize": 6.8, "xtick.labelsize": 6.8, "ytick.labelsize": 6.8, "axes.linewidth": 0.6,
    "lines.linewidth": 1.2, "lines.markersize": 3.2, "axes.spines.top": False, "axes.spines.right": False,
    "pdf.fonttype": 42, "ps.fonttype": 42,
})
AZUL, LARANJA, VERDE, CINZA = "#2B7BD6", "#E8692E", "#3E8E41", "#9A9A9A"
virgula = FuncFormatter(lambda v, _: ("%g" % v).replace(".", ","))
W = 3.45


def ler_noite(path):
    best = {}
    for r in csv.DictReader(open(path)):
        if r["valid"] == "True":
            best[(r["system"], r["hour"])] = r
    horas = sorted({h for (_, h) in best})
    return best, horas


def serie(best, horas, sist, col):
    return [float(best[(sist, h)][col]) if (sist, h) in best else float("nan") for h in horas]


def salvar(fig, nome):
    fig.savefig(os.path.join(OUT, nome + ".pdf"), bbox_inches="tight", pad_inches=0.02)
    fig.savefig(os.path.join(OUT, nome + ".eps"), bbox_inches="tight", pad_inches=0.02)
    fig.savefig(os.path.join(OUT, nome + ".png"), bbox_inches="tight", pad_inches=0.02, dpi=200)
    plt.close(fig)


# 1. c1, cenário B (resultado intermediário, demanda conhecida). Uso máximo medido = (tx+rx)/capacidade.
horas, dr, dqn = [], [], []
sec = False
for linha in open(C1MD, encoding="utf-8"):
    if linha.startswith("## 2."):
        sec = True
        continue
    if sec and linha.startswith("## "):
        break
    m = re.match(r"\|\s*(\d\d)\s*\|", linha)
    if sec and m:
        cols = [c.strip() for c in linha.strip().strip("|").split("|")]
        if len(cols) != 8:   # só a primeira tabela da seção (8 colunas); a de uso por classe tem 5
            continue
        a, b = [float(x) for x in cols[4].split("/")]
        horas.append(cols[0]); dr.append(a); dqn.append(b)
fig, ax = plt.subplots(figsize=(W, 1.75))
ax.plot(horas, dr, "-o", color=AZUL, label="DRSIR original")
ax.plot(horas, dqn, "--s", color=LARANJA, label="DQN com a demanda conhecida")
ax.text(4.35, 1.86, "congestionamento do DRSIR", ha="left", va="center", fontsize=6.5, color="0.25")
ax.set_ylabel("uso máximo (tx+rx)")
ax.set_xlabel("hora da matriz (2 de janeiro de 2005)")
ax.set_ylim(0, 2.05); ax.set_yticks([0, 0.5, 1, 1.5, 2]); ax.yaxis.set_major_formatter(virgula)
ax.grid(axis="y", lw=0.4, color="0.88")
ax.legend(frameon=False, loc="upper right", ncol=2, bbox_to_anchor=(1.0, 1.18))
salvar(fig, "fig_c1_B")

# 2. Cenário B com carga 2x, duas noites: IPA em linha x DRSIR original.
b1, h1 = ler_noite(os.path.join(NOCHES, "f6_analisis_v2.12", "noche_por_corrida.csv"))
b2, h2 = ler_noite(os.path.join(NOCHES, "f6dc_analisis", "B2", "noche_por_corrida.csv"))
horas = sorted(set(h1) | set(h2))
fig, (a1, a2) = plt.subplots(2, 1, figsize=(W, 3.0), sharex=True, gridspec_kw={"hspace": 0.18})
for best, est, rot in ((b1, "-", "1.ª noite"), (b2, ":", "2.ª noite")):
    a1.plot(horas, serie(best, horas, "dr", "u_med"), est, marker="o", color=AZUL, label="DRSIR original, " + rot)
    a1.plot(horas, serie(best, horas, "ipa", "u_med"), est, marker="s", color=LARANJA, label="IPA em linha, " + rot)
    a2.plot(horas, serie(best, horas, "dr", "d155_med"), est, marker="o", color=AZUL)
    a2.plot(horas, serie(best, horas, "ipa", "d155_med"), est, marker="s", color=LARANJA)
a1.axhline(1.0, color=CINZA, lw=0.6, ls="--")
a1.set_ylabel("uso máximo por sentido"); a1.yaxis.set_major_formatter(virgula)
a1.grid(axis="y", lw=0.4, color="0.88")
a1.legend(frameon=False, ncol=2, loc="lower center", bbox_to_anchor=(0.5, 1.0), columnspacing=0.8, handlelength=2.2)
a2.axhline(5.0, color=CINZA, lw=0.6, ls="--")
a2.set_yscale("log"); a2.set_ylabel("atraso nos enlaces\nde 1,55 Mbit/s (ms)")
a2.yaxis.set_major_formatter(virgula)
a2.set_xlabel("hora da matriz (2 de janeiro de 2005)")
a2.grid(axis="y", lw=0.4, color="0.88")
salvar(fig, "fig_B2x_noites")

# 3. Demais cenários: B com a carga real (uso máximo) e A com carga 3,5x (atraso), IPA em linha x DRSIR original.
#    No A 3,5x, a execução do DRSIR às 12 h não conta pela regra de saúde: aparece com marcador vazio.
bB1, hB1 = ler_noite(os.path.join(NOCHES, "f6dc_analisis", "B1", "noche_por_corrida.csv"))
pA = os.path.join(NOCHES, "f6e_analisis", "A", "noche_por_corrida.csv")
bA, hA = ler_noite(pA)
inval = {r["hour"]: float(r["d155_med"]) for r in csv.DictReader(open(pA))
         if r["system"] == "dr" and r["valid"] != "True"}
fig, (p1, p2) = plt.subplots(2, 1, figsize=(W, 3.05), gridspec_kw={"hspace": 0.55})
p1.plot(hB1, serie(bB1, hB1, "dr", "u_med"), "-o", color=AZUL, label="DRSIR original")
p1.plot(hB1, serie(bB1, hB1, "ipa", "u_med"), "-s", color=LARANJA, label="IPA em linha")
p1.set_ylabel("uso máximo\npor sentido"); p1.yaxis.set_major_formatter(virgula)
p1.set_ylim(0.2, 0.65); p1.grid(axis="y", lw=0.4, color="0.88")
p1.set_title("(a) cenário B, carga real", loc="left", pad=3)
p2.plot(hA, serie(bA, hA, "dr", "d155_med"), "-o", color=AZUL)
p2.plot(hA, serie(bA, hA, "ipa", "d155_med"), "-s", color=LARANJA)
for h, v in inval.items():
    p2.plot([hA.index(h)], [v], "o", mfc="white", mec=AZUL, mew=0.9, label="DRSIR, execução inválida")
p2.axhline(5.0, color=CINZA, lw=0.6, ls="--")
p2.set_yscale("log"); p2.set_ylabel("atraso nos enlaces\nde 1,55 Mbit/s (ms)")
p2.yaxis.set_major_formatter(virgula); p2.grid(axis="y", lw=0.4, color="0.88")
p2.set_title("(b) cenário A, carga 3,5×", loc="left", pad=3)
p2.set_xlabel("hora da matriz (2 de janeiro de 2005)")
hh, ll = p1.get_legend_handles_labels()
h2_, l2_ = p2.get_legend_handles_labels()
p1.legend(hh + h2_, ll + l2_, frameon=False, ncol=3, loc="lower center", bbox_to_anchor=(0.5, 1.13),
          columnspacing=0.9, handlelength=1.8, fontsize=6.5)
salvar(fig, "fig_B1x_A35x")
difB1 = [round(a - b, 4) for a, b in zip(serie(bB1, hB1, "dr", "u_med"), serie(bB1, hB1, "ipa", "u_med"))]
print("B 1x, DRSIR - IPA por hora:", list(zip(hB1, difB1)))
print("A 3,5x, atraso DRSIR / IPA:", list(zip(hA, serie(bA, hA, "dr", "d155_med"), serie(bA, hA, "ipa", "d155_med"))))
print("A 3,5x, DRSIR inválida:", inval)

# 4. Diferença IPA - guloso em linha no uso máximo (positivo = IPA pior), com a tolerância de 0,005.
dB = [a - b for a, b in zip(serie(b1, h1, "ipa", "u_med"), serie(b1, h1, "on", "u_med"))]
dA = [a - b for a, b in zip(serie(bA, hA, "ipa", "u_med"), serie(bA, hA, "on", "u_med"))]
assert h1 == hA, (h1, hA)
x = list(range(len(h1)))
fig, ax = plt.subplots(figsize=(W, 1.8))
ax.axhspan(-0.005, 0.005, color="#E6E6E6", lw=0)
ax.bar([i - 0.2 for i in x], dB, width=0.38, color=LARANJA, label="cenário B, carga 2× (1.ª noite)")
ax.bar([i + 0.2 for i in x], dA, width=0.38, color=VERDE, label="cenário A, carga 3,5×")
ax.axhline(0, color="0.3", lw=0.5)
ax.set_xticks(x); ax.set_xticklabels(h1)
ax.set_ylabel("IPA − guloso\n(uso máximo)"); ax.yaxis.set_major_formatter(virgula)
ax.set_xlabel("hora da matriz (2 de janeiro de 2005)")
from matplotlib.patches import Patch
h, l = ax.get_legend_handles_labels()
h.append(Patch(facecolor="#E6E6E6", edgecolor="none")); l.append("faixa de empate (±0,005)")
ax.legend(h, l, frameon=False, loc="lower center", bbox_to_anchor=(0.5, 1.0), ncol=2, fontsize=6.5,
          columnspacing=1.0, handlelength=1.4)
ax.set_ylim(-0.012, 0.03)
salvar(fig, "fig_ipa_guloso")

print("horas B2x:", horas)
print("dif. B 2x:", [round(v, 4) for v in dB])
print("dif. A 3,5x:", [round(v, 4) for v in dA])
print("figuras em", OUT, sorted(os.listdir(OUT)))
