"""Valida el simulador (carga, semántica del tráfico, instalación y observación de Ryu) contra corridas
de emulación: para cada foto con tráfico compara el used_bw que midió Ryu con el que predice el simulador,
usando SOLO las decisiones del agente (history/drl_paths) y la matriz; sin los JSON de iperf3.

Uso: python3 -I validate_observation.py <SDNapps_proac> <tabla.csv> <corrida> [<corrida> ...]

Dos variantes de tiempos del tráfico:
  nominal: los clientes arrancan cada 6 s exactos desde el primero (lo que usará el simulador al entrenar);
  eventos: los arranques reales de events.tsv (aísla el efecto de los tiempos).
Salida por corrida: razón medida/simulada enlace a enlace (enlaces con >= 200 kbit/s simulados) y suma por foto.
Es el primer paso del diagnóstico de la brecha (T17, DD33), con caminos que eligió el agente.
"""
import os
import statistics as st
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from flowsim.emu import Run  # noqa: E402
from flowsim.net import Network  # noqa: E402
from flowsim.observe import photo_used_bw  # noqa: E402
from flowsim.traffic import Schedule, load_demands  # noqa: E402


def pct(x, q):
    x = sorted(x)
    return x[min(len(x) - 1, max(0, int(round(q / 100.0 * (len(x) - 1)))))]


def compare(run, net, tm, timing):
    dem = load_demands(tm, run.matrix, run.scale)
    launch = run.launch if timing == "eventos" else None
    sched = Schedule(dem, run.scenario, launch=launch, b_duration=run.b_duration)
    ph = run.photos()
    times = [p[0] for p in ph]
    sim = photo_used_bw(net, sched, run.decisions(), times, run.install, run.reg_order)
    ratios, sums = [], []
    for (t, n, used, _), (_, s) in zip(ph, sim):
        if not run.with_traffic(t):
            continue
        for lk, v in s.items():
            if v >= 200e3 and lk in used:
                ratios.append(used[lk] / v)
        tot = sum(s.values())
        if tot > 0:
            sums.append(sum(used.values()) / tot)
    return ratios, sums


def main():
    sdn, tm, runs = sys.argv[1], sys.argv[2], sys.argv[3:]
    net = Network(sdn)
    pooled = {"nominal": [], "eventos": []}
    print("corrida                              variante  n     mediana  p10   p90   | suma por foto: mediana [mín, máx]")
    for rd in runs:
        run = Run(rd)
        for timing in ("nominal", "eventos"):
            r, s = compare(run, net, tm, timing)
            pooled[timing] += r
            print("%-36s %-8s %4d   %5.2f  %5.2f %5.2f | %5.2f [%5.2f, %5.2f]" % (
                os.path.basename(run.dir)[:36], timing, len(r), st.median(r), pct(r, 10), pct(r, 90),
                st.median(s), min(s), max(s)))
    print("\n== Todas las corridas juntas (enlace a enlace, fotos con tráfico)")
    for timing, r in pooled.items():
        within = sum(1 for x in r if 0.9 <= x <= 1.1) / len(r) * 100
        print("  %-8s n=%d  mediana %.3f  p10 %.3f  p90 %.3f  dentro de ±10 %%: %.0f %%" % (
            timing, len(r), st.median(r), pct(r, 10), pct(r, 90), within))


if __name__ == "__main__":
    main()
