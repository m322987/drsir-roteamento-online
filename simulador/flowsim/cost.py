"""Costo de la red con los criterios de DRSIR (DD31): ancho de banda libre, retardo y pérdida.

PROVISIONAL (P1 bajo DD31): la forma de combinar los criterios y las curvas de retardo y pérdida se
ajustan con la validación de las métricas (T18: pruebas V1 y V2) y con las curvas medidas (T15).
Mientras tanto se usan modelos simples y declarados:

- Ancho de banda: la utilización de cada enlace dirigido, u = carga / capacidad (sube cuando baja el
  ancho de banda libre).
- Retardo de un enlace: d(u) = D_BASE + t_paq · u / (1 - u) (espera en cola de M/M/1), con t_paq el
  tiempo de transmisión de un paquete de 1502 bytes a la capacidad del enlace. D_BASE = 1,75 ms es la
  mediana medida por Ryu sin congestión (noche 1). Por encima de U_MAX se satura en el valor de U_MAX.
  [Hip] Con tráfico en ráfagas (artículo, §V-C) la cola real será mayor: T15 dará el factor.
- Pérdida de un enlace: modelo de fluido, max(0, 1 - 1/u): lo que excede la capacidad se pierde.
- Costo de la red = suma sobre los enlaces dirigidos de  u + d(u) / D_BASE - 1 + p(u) / P_REF,
  con pesos iguales, como DRSIR, y escalas fijas en lugar de la normalización mín-máx por par.
  (Restar 1 deja el término de retardo en 0 cuando no hay cola.)
"""
import math

D_BASE = 1.75e-3     # s, [Salida] mediana del retardo por enlace medido por Ryu, noche 1
PKT_BITS = 1502 * 8  # datagrama de 1460 bytes más 42 de cabeceras
P_REF = 0.01         # 1 % de pérdida vale lo mismo que un enlace lleno
U_MAX = 0.99
W_BW, W_DELAY, W_LOSS = 1.0, 1.0, 1.0


def link_delay(u, cap):
    uu = min(u, U_MAX)
    return D_BASE + (PKT_BITS / cap) * uu / (1.0 - uu)


def link_loss(u):
    return max(0.0, 1.0 - 1.0 / u) if u > 1.0 else 0.0


def link_cost(load, cap):
    u = load / cap
    return W_BW * u + W_DELAY * (link_delay(u, cap) / D_BASE - 1.0) + W_LOSS * link_loss(u) / P_REF


def network_cost(dload, caps):
    """dload: {(u, v): bit/s}; caps: {(min, max): bit/s por sentido}."""
    return sum(link_cost(x, caps[(u, v) if u < v else (v, u)]) for (u, v), x in dload.items())


def path_delay(path, dload, caps):
    tot = 0.0
    for u, v in zip(path[:-1], path[1:]):
        c = caps[(u, v) if u < v else (v, u)]
        tot += link_delay(dload.get((u, v), 0.0) / c, c)
    return tot


def finite(x):
    return x if math.isfinite(x) else 1e9
