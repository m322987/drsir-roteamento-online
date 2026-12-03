"""Comprueba que el lector de matrices del conjunto público de GÉANT (TOTEM) da lo mismo que la tabla de
Daniela para las matrices del 2 de enero de 2005 (P4a): misma numeración de nodos y misma escala.

flowsim 0.3.1 (21 nov) [Salida]: la numeración de nodos es la misma, pero la matriz que Daniela llama
IntraTM-2005-01-02-HH-00 es el archivo público del mismo día a la hora (HH + 12) mod 24. Las 20 matrices de la
tabla coinciden así, par por par, con diferencia máxima de 0,05 kbps (la tabla redondea a 0,1). El total de
cada hora coincide también con la lista geant_load de generate_tms.py. Como el desfase queda dentro del 2 de
enero, sacar ese día del entrenamiento (train_dqn.py) sigue dejando fuera todas las matrices de evaluación.

Uso: python3 -I check_totem.py <carpeta del conjunto público> <geant23_tm_from_iperf3.csv>
"""
import csv
import glob
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from flowsim.traffic import load_demands, load_totem_xml, public_name  # noqa: E402

root, tm = sys.argv[1], sys.argv[2]
files = sorted(glob.glob(os.path.join(root, "**", "IntraTM-*.xml"), recursive=True))
print("archivos IntraTM-*.xml: %d" % len(files))
if files:
    print("primero: %s\núltimo:  %s" % (os.path.basename(files[0]), os.path.basename(files[-1])))
byname = {os.path.basename(f)[:-4]: f for f in files}
names = sorted({r["matrix"] for r in csv.DictReader(open(tm))})
checked = ok = 0
for name in names:
    pub = public_name(name)
    if pub not in byname:
        print("%s: no está %s en el conjunto" % (name, pub))
        continue
    a, b = load_totem_xml(byname[pub]), load_demands(tm, name)
    keys = set(a) | set(b)
    diff = max(abs(a.get(k, 0.0) - b.get(k, 0.0)) / 1e3 * 100 for k in keys)  # en kbps de la matriz
    only = sum(1 for k in keys if (k in a) != (k in b))
    print("%s = %s: pares %d / %d; solo en uno %d; diferencia máxima %.3f kbps" % (name, pub, len(a), len(b), only, diff))
    checked += 1
    ok += (only == 0 and diff < 0.1)
print("matrices comparadas: %d; coinciden: %d. Si coinciden todas, el lector, la numeración y el desfase son correctos." % (checked, ok))
