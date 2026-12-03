"""T53 (DD79, DD85): índice de pares de matrices consecutivas de TOTEM, para la línea en línea.

Uso: python3 -I build_pairs_index.py <carpeta con IntraTM-*.xml> <salida.csv>

Reglas (fijadas antes de mirar los datos):
- Un par es (anterior, objetivo) con el objetivo 15 minutos después de la anterior. Si falta alguno de los dos
  archivos (huecos de TOTEM), no hay par.
- Prueba: las 16 horas de la Fig. 4. La hora HH de Daniela es el archivo público del 2 de enero a la hora
  (HH + 12) mod 24 (V59). Su anterior es 15 minutos antes; para HH = 12 cae en el 1 de enero.
- Validación: los pares con anterior y objetivo dentro del 9 de enero.
- Entrenamiento: los pares que no tocan ni el 2 ni el 9 de enero (ni como anterior ni como objetivo).
- Los pares que cruzan el borde de esos días (por ejemplo 1 ene 23:45 -> 2 ene 00:00) no entran en
  entrenamiento ni en validación; el de la hora 12 de prueba se declara.
"""
import csv
import datetime as dt
import glob
import os
import sys

root, out = sys.argv[1], sys.argv[2]
TEST_HOURS = [0, 1, 3, 5, 7, 8, 9, 10, 11, 12, 13, 15, 17, 19, 21, 23]  # loads_16_sorted (V19)
STEP = dt.timedelta(minutes=15)
fmt = "IntraTM-%Y-%m-%d-%H-%M"

files = sorted(glob.glob(os.path.join(root, "**", "IntraTM-*.xml"), recursive=True))
times = {dt.datetime.strptime(os.path.basename(f)[:-4], fmt): f for f in files}
ts = sorted(times)
name = lambda t: t.strftime(fmt)  # noqa: E731
day = lambda t: t.strftime("%m-%d")  # noqa: E731
HELD = {"01-02", "01-09"}

rows = []
# huecos
gaps = []
for a, b in zip(ts[:-1], ts[1:]):
    if b - a != STEP:
        gaps.append((a, b, int((b - a) / STEP) - 1))
# entrenamiento y validación
for t in ts:
    p = t - STEP
    if p not in times:
        continue
    if day(t) not in HELD and day(p) not in HELD:
        rows.append(("train", name(p), name(t), ""))
    elif day(t) == "01-09" and day(p) == "01-09":
        rows.append(("val", name(p), name(t), "en punto" if t.minute == 0 else ""))
# prueba
missing_test = []
for hh in TEST_HOURS:
    t = dt.datetime(2005, 1, 2, (hh + 12) % 24, 0)
    p = t - STEP
    note = "Daniela %02d" % hh
    if day(p) != "01-02":
        note += "; anterior de un día de entrenamiento (%s)" % name(p)
    if t in times and p in times:
        rows.append(("test", name(p), name(t), note))
    else:
        missing_test.append((hh, name(p), p in times, name(t), t in times))

with open(out, "w", newline="") as fh:
    w = csv.writer(fh)
    w.writerow(["set", "anterior", "objetivo", "nota"])
    w.writerows(rows)

cnt = {}
for r in rows:
    cnt[r[0]] = cnt.get(r[0], 0) + 1
days = sorted({day(t) for t in ts})
print("matrices: %d, de %s a %s (%d días); esperadas sin huecos: %d" % (
    len(ts), name(ts[0]), name(ts[-1]), len(days), int((ts[-1] - ts[0]) / STEP) + 1))
print("huecos: %d tramos, %d intervalos faltantes; el más largo: %d intervalos (%s -> %s)" % (
    len(gaps), sum(g[2] for g in gaps), max(g[2] for g in gaps) if gaps else 0,
    *(name(x) for x in (max(gaps, key=lambda g: g[2])[:2] if gaps else (ts[0], ts[0])))))
print("matrices por día fuera de 2 y 9 ene: %d" % sum(1 for t in ts if day(t) not in HELD))
print("pares: entrenamiento %d; validación %d (en punto %d); prueba %d de 16" % (
    cnt.get("train", 0), cnt.get("val", 0), sum(1 for r in rows if r[0] == "val" and r[3]), cnt.get("test", 0)))
for r in rows:
    if r[0] == "test" and "entrenamiento" in r[3]:
        print("  declarar: %s -> %s (%s)" % (r[1], r[2], r[3]))
if missing_test:
    print("FALTAN pares de prueba:")
    for m in missing_test:
        print("  Daniela %02d: anterior %s %s; objetivo %s %s" % (m[0], m[1], "sí" if m[2] else "NO", m[3], "sí" if m[4] else "NO"))
else:
    print("los 16 pares de prueba existen")
