"""Fase 3, compuerta B: ¿por qué 41 clientes de iperf3 quedaron vivos en f3b_on_B y f3b_ipa_B?
Hipótesis: con INSTALL_NOW, las reglas solo se reinstalan cuando cambia el enrutamiento; una regla sin paquetes
durante 270 s (idle_timeout de DRSIR) expira, y el controlador de DRSIR no reenvía IP en packet-in (solo ARP).
El sentido de vuelta de un flujo (servidor -> cliente) solo lleva la conexión de control de iperf3 si el par
inverso no tiene flujo propio. Cuenta, en la matriz de las 09:00, los flujos cuyo par inverso no tiene demanda
o tiene tan poca que pasa más de 270 s sin un paquete."""
import csv
import sys

TM, MATRIX = sys.argv[1], "IntraTM-2005-01-02-09-00"
rate = {}
for r in csv.DictReader(open(TM)):
    if r["matrix"] == MATRIX:
        rate[(int(r["src"]), int(r["dst"]))] = float(r["iperf_rate_kbps"])
pairs = [(s, d) for s in range(1, 24) for d in range(1, 24) if s != d]
with_demand = [p for p in pairs if rate.get(p, 0) > 0]
print("pares ordenados: %d; con flujo en la matriz de las 09: %d; sin flujo: %d"
      % (len(pairs), len(with_demand), len(pairs) - len(with_demand)))
no_rev = [p for p in with_demand if rate.get((p[1], p[0]), 0) == 0]
print("flujos cuyo par inverso no tiene flujo: %d" % len(no_rev))
# UDP de iperf3 con datagramas de 1460 bytes de carga útil: intervalo entre paquetes = 1460*8 / tasa
gap = lambda kbps: 1460 * 8 / (kbps * 1000.0)
slow_rev = [p for p in with_demand if 0 < rate.get((p[1], p[0]), 0) and gap(rate[(p[1], p[0])]) > 270]
print("flujos cuyo par inverso manda menos de un paquete cada 270 s: %d" % len(slow_rev))
print("tasas del par inverso más lentas (kbit/s):", sorted(rate[(d, s)] for s, d in with_demand if rate.get((d, s), 0) > 0)[:8])
print("sin flujo de vuelta, por par:", " ".join("%d-%d" % p for p in sorted(no_rev)))
