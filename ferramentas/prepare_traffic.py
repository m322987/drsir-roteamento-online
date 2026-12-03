"""Prepara una copia de los scripts de iperf3 de una matriz para el escenario B o para otra escala.

Uso: python3 -I prepare_traffic.py <scriptsTraffic> <matriz> <carpeta de salida> <escala> <A|B> <duración B en s>

- Copia <scriptsTraffic>/<matriz>/{Clients,Servers} en <carpeta de salida>/<matriz>/.
- Servidores: sin cambios.
- Clientes: en cada línea de iperf3 multiplica la tasa (-b <tasa>k) por <escala> y, en el escenario B,
  cambia la duración (-t 30) por <duración B>. El resto de la línea queda igual.
- Si la escala es 1 y el escenario es A, no hace falta: el lanzador usa los scripts originales.
Escribe en la salida un resumen: líneas cambiadas y tráfico pedido antes y después.
Las líneas de cliente tienen la forma (parse_tms.py, verificada en las 20 matrices):
  iperf3 -c 10.0.0.<dst> -p <puerto> -u -b <tasa>k -w 256k -t 30 ... clientOutput_<src>_to_<dst>.json
"""
import os
import re
import shutil
import sys

RATE = re.compile(r"(-b )([0-9.]+)k")
DUR = re.compile(r"(-t )(\d+)( )")


def main(root, tm, out, scale, mode, b_dur):
    scale, b_dur = float(scale), int(b_dur)
    src = os.path.join(root, tm)
    dst = os.path.join(out, tm)
    if os.path.exists(dst):
        raise SystemExit("ya existe %s" % dst)
    shutil.copytree(os.path.join(src, "Servers"), os.path.join(dst, "Servers"))
    os.makedirs(os.path.join(dst, "Clients"))
    n, before, after = 0, 0.0, 0.0
    for fname in sorted(os.listdir(os.path.join(src, "Clients"))):
        lines = open(os.path.join(src, "Clients", fname)).read().split("\n")
        new = []
        for line in lines:
            if line.strip().startswith("iperf3"):
                m = RATE.search(line)
                if not m or (mode == "B" and not DUR.search(line)):
                    raise SystemExit("línea de iperf3 con formato inesperado en %s: %s" % (fname, line))
                r0 = float(m.group(2))
                r1 = r0 * scale
                line = RATE.sub(lambda mm: "%s%.3fk" % (mm.group(1), r1), line, count=1)
                if mode == "B":
                    line = DUR.sub(lambda mm: "%s%d%s" % (mm.group(1), b_dur, mm.group(3)), line, count=1)
                n += 1
                before += r0
                after += r1
            new.append(line)
        with open(os.path.join(dst, "Clients", fname), "w") as fh:
            fh.write("\n".join(new))
        shutil.copymode(os.path.join(src, "Clients", fname), os.path.join(dst, "Clients", fname))
    print("prepare_traffic: %s, escenario %s, escala %g%s: %d flujos; pedido %.2f -> %.2f Mbit/s" % (
        tm, mode, scale, (", duración %d s" % b_dur) if mode == "B" else "", n, before / 1e3, after / 1e3))


if __name__ == "__main__":
    if len(sys.argv) != 7:
        raise SystemExit(__doc__)
    main(*sys.argv[1:])
