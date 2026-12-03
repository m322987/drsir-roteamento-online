"""Cómo observa la red el controlador de DRSIR (modelo de observación de Ryu).

[Código, DRSIR] y [Salida, hito 03 y noche 1]:
- Cada foto (Metrics/<n>_net_metrics.csv) se escribe al final de una vuelta del monitor, cada ~10,9 s.
- used_bw de un enlace es la tasa tx+rx de su puerto: la suma de los dos sentidos (V40), promediada en
  la ventana desde la foto anterior.
- Justo antes de escribir la foto, el controlador instala los caminos de la última decisión del agente.
  Con ese modelo, la carga medida por Ryu cuadra con la esperada: mediana 1,03 a 1,04 (analyze_run.py).
- Ryu cuenta bytes en el cable y la tasa de iperf3 cuenta datos de UDP: cada datagrama de 1460 bytes lleva
  42 bytes de cabeceras (Ethernet 14, IP 20, UDP 8). L2_OVERHEAD lo agrega a lo observado [Inf: explica
  el +3,4 % de la mediana sin él, en 29 corridas].
"""
L2_OVERHEAD = 42.0 / 1460.0
from .net import Network


def photo_used_bw(net, sched, decisions, photo_times, install="orig", reg_order=None, t_start=None,
                  overhead=L2_OVERHEAD):
    """Simula la columna used_bw de cada foto.

    decisions: lista de (t_decisión, {(s, d): camino}) ordenada por tiempo.
    photo_times: tiempos de las fotos (mismo origen que sched: segundos desde el primer cliente).
    Devuelve una lista de (t_foto, {(u, v) con u < v: bit/s}).
    """
    out = []
    prev = t_start if t_start is not None else (photo_times[0] - 11.0)
    for t in photo_times:
        # caminos instalados durante (prev, t]: los de la última decisión anterior a la foto previa
        dec = [d for td, d in decisions if td <= prev]
        dec = dec[-1] if dec else decisions[0][1]
        eff = net.effective_paths(dec, install, reg_order)
        active = sched.active_mean(prev, t)
        obs = Network.both_directions(net.link_load(active, eff))
        out.append((t, {k: v * (1.0 + overhead) for k, v in obs.items()}))
        prev = t
    return out
