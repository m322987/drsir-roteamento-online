"""Opciones de Ryu que registraba la instalación de la máquina RyuController_drl y que Ryu 4.34 no trae.

Fuente [Salida, 19 de noviembre de 2026]: /home/controlador/ryu/ryu/flags.py de esa máquina,
líneas 76-79 (bloque "# k_shortest_forwarding"). simple_awareness.py:65 usa CONF.fanout;
sin esta opción, ryu-manager se cae al arrancar (NoSuchOptError: fanout).

Se registran las tres opciones de ese bloque con los mismos valores por defecto.
execute_dRL.sh no pasaba --fanout, así que vale 4, y simple_awareness espera 10 s
(get_initiation_delay) antes de dar por descubierta la topología.

Uso: ryu-manager --user-flags <este archivo> ...   (lo hace run_drsir.sh)
"""
from ryu import cfg

CONF = cfg.CONF
CONF.register_cli_opts([
    # k_shortest_forwarding
    cfg.IntOpt('k_paths', default=4, help='number of candidate paths of KSP.'),
    cfg.StrOpt('weight', default='bw', help='weight type of computing shortest path.'),
    cfg.IntOpt('fanout', default=4, help='switch fanout number.')])
