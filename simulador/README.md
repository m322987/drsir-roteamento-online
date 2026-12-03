# flowsim · simulador de flujos del frente DRSIR

Simulador de flujos de GÉANT-23 para entrenar el sistema propio (DD33: simulación para entrenar, emulación para evaluar). Imita lo que hace la emulación con Mininet y Ryu, mecanismo por mecanismo (DD33: mecanismos antes que parámetros).

## Versión 0.8 (25 de noviembre): el sistema propio en el lazo del controlador (fase 3, T56 y T74)

- **`flowsim/controller.py`**: la decisión del controlador real, con el mismo código de la evaluación: `OnlineAssignEnv` con lo medido igual a lo verdadero, y la regla base (`policy_greedy_hop`) o el `AdvScorer` del método (d), con las opciones del entorno que trae su `.npz` (DD94).
  - `Controller.cycle(medido)`: decide, aplica el umbral de estabilidad (DD80: si la J estimada mejora menos que el umbral, se mantiene lo instalado) y guarda la ventana en la historia de la observación 2 (al empezar, ventanas vacías, como `pair_A`).
  - El estado inicial y los pares sin tasa van por el camino por capacidad (DD88).
  - `routing_J` es la misma J que mide el entorno; `to_drl_paths` y `from_rates` traducen a `drl_paths.json` y desde `measure/demand.json`.
- La usa `online_runner.py`, de las herramientas v2.8, con `POLICY=online` (la voraz en línea) o `POLICY=ipa` (la IPA en línea: la red Q de ventaja sobre la regla base, el método (d); nombre de D12).
- **`tools/test_controller.py`**: 14 pruebas. Con el modelo de la noche (`runs/n07/adv_r1_s1/model_ep2.npz` y su `config.json`), (d) en el controlador decide exactamente lo mismo que en la evaluación.
- Lo medido en el chat: una ronda tarda ~0,1 a 0,2 s, con la regla base o con (d), con 461 pares medidos.
- Nada de lo anterior cambia.

## Versión 0.7 (24 de noviembre): una DQN que no puede romper la regla base (DD91 a DD93)

Por qué (T63 a T68): con la información del controlador, la regla base ya está casi en el óptimo; la DQN con objetivos que se apoyan en su propia estimación aprendió a cancelar el costo medido (T64: elegía caminos 2000 veces más caros). Lo que más pesa con tráfico cambiante es cuánto tarda el sistema en reaccionar (T68).
- **Observación 2** (`obs_version=2`, DD92): rasgos acotados (logaritmos), costo inmediato normalizado con el castigo, brecha al mejor candidato, la **mirada hacia adelante** (la utilización que tendrían los enlaces de cada candidato con las demandas medidas que faltan asignar, por su camino por capacidad: máximo y media) y, por par, la historia de 2 ventanas anteriores (edad y tendencia), más la fracción de volumen nueva y el volumen total.
- **Los K mejores candidatos** (`topk`, DD92): el agente elige entre los 5 mejores según la regla base; la fila 0 es exactamente la base. Lo catastrófico queda fuera por construcción.
- **Demora configurable en A** (DD91): 2 s para el controlador propio (instala apenas decide; se mide en la fase 3); 11 s era la vuelta de DRSIR.
- **Método (d)** (`flowsim/adv.py`, DD93), solo NumPy: la ventaja de cada candidato sobre la política de completar, con etiquetas exactas por rollouts en el simulador (iteración de políticas aproximada); la red aprende el residuo sobre lo inmediato medido y elige otra fila solo si la ganancia estimada supera δ (elegido con la validación). Con la red en cero es la base exacta.
- `tools/gen_adv.py` (datos, en paralelo), `tools/train_adv.py` (entrenamiento y δ), `tools/test_adv.py` (6 pruebas); `compare_online.py` compara las corridas de (d) con las de `train_online.py`.
- `train_online.py`: `--obs-version 2 --topk 5 --a-delay 2` para (a), (b) y (c); `dqn.Agent` acepta las dimensiones.
- `tools/run_night_07.sh`: la noche completa, con etapas y condiciones fijadas antes.
- `tools/test_online.py`: 19 pruebas (14 a 19 nuevas); `tools/test_popart.py`: 8 (la 8 nueva).

## Versión 0.6.1 (24 de noviembre): regla base robusta y pilotos nuevos (DD88 a DD90)

Después del primer piloto (no pasó: T64) y del análisis del 9 de enero (T63, T65):
- **Lo no medido va por el camino por capacidad** (DD88, reemplaza esa parte de DD85): `OnlineAssignEnv(background="capacity")` es lo predeterminado. La **regla base** es la voraz en línea con esta regla; todo se mide contra ella.
- **La DQN puede decidir solo las demandas grandes** (`control_frac`, DD89): las primeras por volumen hasta cubrir esa fracción del volumen medido; las chicas las decide la regla base dentro del entorno. Con la voraz como agente, el resultado es exactamente el de la voraz.
- **Recompensa normalizada** (`reward_norm`, DD89): recompensas y `cand[:, 5]` divididos por la J de la regla base con lo medido; constante en el episodio, no cambia la mejor política. El agente usa castigo 0 en su r̂ (el castigo ya está en `cand[:, 5]`).
- **Tipo de par "pico"** (DD89): el 10 % de los pares, al azar, llega multiplicado por 2 a 4 sin haberse medido.
- **Puntaje** (DD90): media por tipo y escala de ΣJ(DQN)/ΣJ(base); validación a 1×, 2×, 2,5× y 3×; un modelo `model_ep<N>.npz` por punto de evaluación. La compuerta C la deciden misma, 15 min y A; "pico" se reporta.
- `tools/test_online.py`: 13 pruebas (10 a 13 nuevas).

## Versión 0.6 (24 de noviembre): el sistema en línea (fase 4)

El sistema decide cada ~10 s con la demanda que mide el controlador (DD75). Lo nuevo:
- `flowsim/online.py`: `OnlineAssignEnv`, con dos cuentas (DD81). El agente ve solo lo medido (orden, volúmenes, cargas y cambio de costo de cada candidato); la recompensa sale de lo que llega de verdad. Los pares que llegan sin medida van por el camino más corto (DD85); `background="capacity"` es una opción en estudio. Con lo medido = lo verdadero, el entorno es exactamente el de la 0.5. Además: los tres tipos de pares de DD79 ("misma", "15min" y "A"), `policy_greedy_hop` (la voraz en línea), `policy_capacity` (el camino más corto por capacidad, DD78) y `NumpyScorer`, el paso hacia adelante de la red en NumPy para el controlador (sin PyTorch).
- `flowsim/online_eval.py`: los conjuntos de validación (9 de enero) y de prueba (2 de enero, la tabla de Daniela), el puntaje de validación (media de J(DQN)/J(voraz en línea)) y la compuerta C (DD84).
- `flowsim/dqn.py`: `popart=True` (configuración (c) de DD79; van Hasselt et al., 2016), `export_npz` y `q_values`. Sin PopArt, el aprendizaje es el de la 0.5 (lo comprueba `test_popart.py`).
- `tools/train_online.py`: entrena una semilla y elige su mejor punto con la validación. **No calcula la prueba.**
- `tools/compare_online.py`: elige la configuración (DD70), recalcula la compuerta C con `NumpyScorer` y, con `--test`, calcula la prueba una sola vez, solo para la configuración elegida.
- `tools/test_online.py` (NumPy, 9 pruebas) y `tools/test_popart.py` (PyTorch, 7 pruebas).

Comandos: ver "Fase 4" al final.

## Versión 0.5 (21 de noviembre, noche): plan de pruebas de la DQN

**Margen real sobre la voraz** [Salida, `headroom.py` del chat; mismas 16 matrices de prueba]: con búsqueda local sobre la voraz y una cota inferior por desviación de flujo (Fratta, Gerla y Kleinrock, 1973) con flujo divisible entre los mismos 20 caminos, la voraz queda a 0,1 % del óptimo a 1×, a ~0,15 % a 1,7× y a menos de 0,5 % en 15 de las 16 horas a 2,5×. La excepción son las 12:00 a 2,5× (voraz 639, búsqueda local 497, divisible 496). La DQN de `totem3000` nunca bajó de la voraz, ni siquiera ahí. **Conclusión:** la meta realista es igualar a la voraz, que ya está casi en el óptimo, con caminos cortos y de forma estable; ganarle solo es posible con sobrecarga.

Novedades:
- `--q-form afterstate` (`dqn.py`): Q(s, a) = r(s, a) + γ·g(s, a). La recompensa inmediata de cada candidato se conoce exacta y entra sin aproximar; la red aprende solo el valor de lo que queda (Sutton y Barto, 2018, §6.8, "afterstates"). Con g plano la política es la voraz, así que también es aprendizaje residual sobre la voraz (Silver et al., 2018). Comprobado aquí: la fórmula coincide con la recompensa del entorno (error relativo 1e-7). `--q-form direct` es la red de la 0.4.
- **Validación sin tocar la prueba:** `--val-day` (por defecto 2005-01-09, 24 matrices en punto, carga parecida a la de prueba) queda fuera del entrenamiento. El mejor punto se elige con la validación y de ahí salen `model_best.pt` y los `routing_*.json`. Puntaje: J de la DQN dividido por J de la voraz con castigo, con J = costo + castigo × saltos de más.
- Las referencias (camino más corto, voraz y voraz con castigo) se calculan una sola vez; `eval_log.csv` trae las columnas `split` y `J`, y se escribe `config.json`.
- `tools/compare_runs.py`: compara corridas y agrupa las semillas por configuración.

Plan y comandos: ver "Plan de pruebas" al final.

## Versión 0.4 (21 de noviembre, noche)

- **Opción `--hop-penalty`** (propuesta para P1, pendiente de decisión de Manuel; por defecto 0, como la 0.3): la recompensa de cada paso resta además ese valor por cada salto de más respecto del camino más corto de la demanda, sea cual sea su volumen. El costo de la red con que se evalúa no cambia.
  - Por qué [Salida, `runs/totem3000`]: con la recompensa de la 0.3, la DQN llega casi al costo de la voraz (10,7 frente a 10,2 a 1×), pero con caminos mucho más largos: stretch en saltos de 1,15 a 1,95 según la evaluación (1,66 en la última), contra 1,06 de la voraz. En las 09:00, solo 187 de 506 pares usan el camino más corto. [Inf] Para las demandas chicas, el cambio de costo entre caminos es diminuto y la red elige casi al azar: un salto de más cuesta lo mismo que la carga de la demanda en un enlace más (~0,002).
  - En la voraz, un castigo de 0,005 a 0,02 por salto baja el stretch de 1,06 a ~1,01 y sube el costo menos de 1 % [Salida].
- Las líneas `episodio …` muestran también el stretch de la DQN y de la voraz.

## Versión 0.3.1 (21 de noviembre, noche)

- **Correspondencia con el conjunto público de TOTEM** [Salida]: la numeración de nodos es la misma, pero la matriz que Daniela llama `IntraTM-2005-01-02-HH-00` es el archivo público del mismo día a la hora (HH + 12) mod 24. Las 20 matrices de la tabla coinciden así par por par (diferencia máxima 0,05 kbps, por el redondeo de la tabla), y sus totales coinciden con la lista `geant_load` de `generate_tms.py`. `traffic.public_name()` hace la conversión y `check_totem.py` la usa.
- El desfase queda dentro del 2 de enero, así que entrenar con los otros días (10 676 matrices) sigue dejando fuera todas las de evaluación (P4a).
- [Salida] Leer un XML tarda ~0,7 ms. El total por matriz, a la escala de Daniela, tiene mediana 66 Mbit/s (p10 49, p90 91), en el rango de las de evaluación (50 a 97).

## Versión 0.3 (21 de noviembre, tarde)

- **Memoria de experiencias circular sobre una lista** (`replay.py`): muestrear 256 experiencias de 200 000 tarda ~0,1 ms en vez de ~0,8 ms con la `deque` de la 0.2 [Salida]. Probada aquí; `dqn.py` la usa.
- **La tabla de matrices viene incluida** en `data/geant23_tm_from_iperf3.csv` (20 matrices de los scripts de Daniela).
- Sección nueva "Primer entrenamiento", con los tiempos medidos aquí.

## Qué modela (versión 0.2; sin cambios en la 0.3, 21 de noviembre de 2026)

| Mecanismo | Módulo | De dónde sale |
|---|---|---|
| Topología, capacidades por sentido y 20 caminos por par | `net.py` | `bw_r.txt` y `k_paths.json` de DRSIR |
| Instalación: `orig` o `dir` (DD30) | `net.py` | `simple_monitor.py` de DRSIR |
| Demandas: tasa de iperf3 = matriz / 100, con escala | `traffic.py` | Tabla de matrices (DD29) |
| Escenario A: un script cada 6 s; dentro del script, un flujo cada 0,402 s en orden de destino; flujos de 30 s | `traffic.py` | Lanzador de Daniela; [Salida] 7256 flujos de la noche 1 |
| Escenario B: todos los scripts a la vez; flujos de `b_duration` s | `traffic.py` | DD28 |
| Observación de Ryu: foto cada ~10,9 s, `used_bw` = tx+rx promediado desde la foto anterior (V40), instalación justo antes de cada foto, más 42 bytes de cabeceras por datagrama de 1460 | `observe.py` | Código de DRSIR; [Inf] para las cabeceras |
| Costo de la red con los criterios de DRSIR: utilización, retardo (M/M/1 sobre 1,75 ms) y pérdida de fluido | `cost.py` | DD31. **Provisional:** se ajusta con T18 (V1, V2) y T15 |
| Entorno de asignación: una demanda por paso, de mayor a menor; 20 caminos; recompensa = −Δcosto | `env.py` | Propuesta v0.4, §4.1; P2, P3 |
| DQN: una red que puntúa cada candidato, Double DQN, red objetivo sincronizada cada `sync_every` pasos | `dqn.py` | Propuesta v0.4, §4.2. Necesita PyTorch |

## Validación contra la emulación

`tools/validate_observation.py` compara, foto a foto, el `used_bw` que midió Ryu con el que predice el simulador. Usa solo las decisiones del agente y la matriz, sin los registros de iperf3.

Resultado con las 29 corridas de la línea base (noche 1 y P0), enlace a enlace, en las fotos con tráfico [Salida, 21 nov]:

| Versión del modelo | Mediana | p10 | p90 | Dentro de ±10 % |
|---|---|---|---|---|
| Arranques cada 6 s, todos los flujos del script a la vez | 1,030 | 0,51 | 1,65 | 39 % |
| + un flujo cada 0,402 s dentro del script | 1,034 | 0,94 | 1,21 | 69 % |
| + cabeceras (42 bytes por datagrama) | **1,006** | 0,91 | 1,17 | **72 %** |

La mediana de cada corrida queda entre 1,00 y 1,01. Usar los arranques reales (`events.tsv`) en lugar de los nominales no cambia nada: el lanzador es puntual.

## Uso

```bash
python3 -I tools/validate_observation.py <SDNapps_proac> <geant23_tm_from_iperf3.csv> <corrida> [<corrida> ...]
```

Solo biblioteca estándar de Python 3.8 o posterior.

## Referencias en el simulador (todas las demandas a la vez) [Salida, 21 nov, `tools/baselines_sim.py`]

| Escala | Política | Utilización máxima por sentido (mediana / peor de las 16) | Enlaces sobre 1 | Stretch (saltos) | Costo |
|---|---|---|---|---|---|
| 1× (Daniela) | camino más corto | 0,42 / 0,60 | 0 | 1,00 | 14,0 |
| 1× | voraz | 0,30 / 0,42 | 0 | 1,06 | 10,2 |
| 1,7× | camino más corto | 0,71 / 1,02 | 0,1 | 1,00 | 88,2 |
| 1,7× | voraz | 0,48 / 0,71 | 0 | 1,06 | 20,6 |
| 2,5× | camino más corto | 1,04 / 1,50 | 0,9 | 1,00 | 448,6 |
| 2,5× | voraz | 0,68 / 1,24 | 0,1 | 1,06 | 104,1 |

El costo depende del modelo provisional; la utilización, no.

## Entrenar la DQN

```bash
python tools/train_dqn.py --sdn <SDNapps_proac> --tm <tabla.csv> --out <carpeta> --smoke        # prueba mínima, CPU
python tools/train_dqn.py --sdn <SDNapps_proac> --tm <tabla.csv> --out <carpeta> --device cuda  # entrenamiento
python tools/train_dqn.py ... --totem <carpeta del conjunto público>                           # P4a
python3 -I tools/check_totem.py <carpeta del conjunto público> <tabla.csv>                     # antes de usar --totem
```

Salidas: `train_log.csv`, `eval_log.csv` (DQN, camino más corto y voraz en las 16 horas, a 1×, 1,7× y 2,5×), `model.pt` y `routing_<hora>_x<escala>.json`, que se evalúa en emulación con `POLICY=file POLICY_FILE=<json>` (herramientas v2).

**Probado aquí:** el entorno, las referencias y el guion de entrenamiento con un agente de reemplazo. **No probado aquí:** `dqn.py`, porque este espacio no tiene PyTorch; su prueba mínima es `--smoke` en el equipo de Manuel.

## Primer entrenamiento (versión 0.3)

Desde la carpeta `~/masters/drsir/flowsim`, con el entorno `drsir-rl` activo (`conda activate drsir-rl`):

```bash
S=~/masters/drsir/repo/SDNapps_proac; T=data/geant23_tm_from_iperf3.csv
python tools/train_dqn.py --sdn $S --tm $T --out runs/smoke --smoke                       # 1: prueba mínima, ~1 min
python tools/train_dqn.py --sdn $S --tm $T --out runs/e500 --episodes 500 --eval-every 100 # 2: primera corrida corta
python3 -I tools/check_totem.py ~/masters/drsir/data/totem $T                              # 3: antes de usar --totem
python tools/train_dqn.py --sdn $S --tm $T --out runs/totem3000 --totem ~/masters/drsir/data/totem # 4: entrenamiento con P4a
```

**Tiempos esperados** [Est]: el entorno da ~0,24 ms por paso en este espacio, y un episodio tiene ~465 pasos (las demandas no nulas de una matriz). Con un aprendizaje por paso, cada paso de entrenamiento cuesta del orden de 2 a 4 ms, así que 500 episodios son unos 10 a 20 min y 3000 episodios, 1 a 1,5 h. La red es pequeña: en CPU (`--device cpu`) el tiempo es del mismo orden, así que la primera corrida no depende de la GPU.

**Cómo leer el resultado:** `eval_log.csv` compara, en las 16 horas y a 1×, 1,7× y 2,5×, el costo de la red con la DQN, el camino más corto y la referencia voraz. Lo mínimo esperable es que la DQN no quede peor que el camino más corto; la voraz es una referencia fuerte. La corrida 2 entrena con las 20 matrices de la tabla con variaciones (escala al azar y ruido), que incluyen las 16 de evaluación: sirve para ver que aprende, no para reportar (P4a). La 4 entrena con otros días del conjunto público.

## Plan de pruebas (flowsim 0.5)

Lo que no cambia, para poder comparar: las 16 matrices de prueba del 2 de enero, las escalas, el costo de la red con que se evalúa en el simulador, los 20 caminos candidatos de DRSIR y, en la emulación, las matrices a escala 1, los escenarios A y B y las métricas (Ryu y iperf3).

Desde `~/masters/drsir/flowsim`, con `drsir-rl` activo y la variable de abajo:

```bash
S=~/masters/drsir/repo/SDNapps_proac; T=data/geant23_tm_from_iperf3.csv; Z=~/masters/drsir/data/totem
# E1a: afterstate + castigo 0,01, 3 semillas a la vez (~30-35 min)
for s in 0 1 2; do OMP_NUM_THREADS=1 nohup python tools/train_dqn.py --sdn $S --tm $T --totem $Z --episodes 1000 --eval-every 125 --q-form afterstate --hop-penalty 0.01 --seed $s --out runs/e1a_s$s > runs/e1a_s$s.log 2>&1 & done; wait; echo listo E1a
# E1b (ablación): la red de la 0.4 con el mismo castigo
for s in 0 1 2; do OMP_NUM_THREADS=1 nohup python tools/train_dqn.py --sdn $S --tm $T --totem $Z --episodes 1000 --eval-every 125 --q-form direct --hop-penalty 0.01 --seed $s --out runs/e1b_s$s > runs/e1b_s$s.log 2>&1 & done; wait; echo listo E1b
python3 -I tools/compare_runs.py runs/e1a_s0 runs/e1a_s1 runs/e1a_s2 runs/e1b_s0 runs/e1b_s1 runs/e1b_s2
```

Criterio fijado antes de ver los resultados: una configuración pasa si, en la media de sus semillas, J de validación ≤ 1,01; en la prueba, stretch ≤ 1,05 en las tres escalas y costo ≤ 1,02 veces el de la voraz a 1× y 1,7×; y la diferencia entre semillas en J ≤ 0,01. Si pasan las dos, gana la de menor J. Si no pasa ninguna, se sigue con el resto del plan (normalización de escala, rasgos de demanda futura, restricción de candidatos).


## Fase 4 (flowsim 0.6): la DQN en línea

Desde `~/masters/drsir/flowsim`, con `drsir-rl` activo, el cargador conectado, el perfil de energía de siempre y **sin emular al mismo tiempo**:

```bash
S=~/masters/drsir/repo/SDNapps_proac; T=data/geant23_tm_from_iperf3.csv; Z=~/masters/drsir/data/totem
python3 -I tools/test_online.py $S $T $Z          # 19 pruebas, solo NumPy (~30 s)
python3 -I tools/test_adv.py $S $T $Z             # 6 pruebas del método (d), solo NumPy (~20 s)
python tools/test_popart.py $S $T                 # 8 pruebas de PopArt y del agente, PyTorch en CPU (< 1 min)
# prueba mínima de las tres configuraciones (CPU, ~1 min cada una)
python tools/train_online.py --sdn $S --totem $Z --smoke --q-form afterstate --out runs/smoke_a
python tools/train_online.py --sdn $S --totem $Z --smoke --q-form direct --out runs/smoke_b
python tools/train_online.py --sdn $S --totem $Z --smoke --q-form afterstate --popart --out runs/smoke_c
# piloto de la 0.6: configuración (a), una semilla, 1000 episodios (hecho: runs/on_a_s0, no pasó)
# pilotos de la 0.6.1 (T66), los tres a la vez:
OMP_NUM_THREADS=1 nohup python tools/train_online.py --sdn $S --totem $Z --q-form afterstate --seed 0 --control-frac 0.9 --episodes 3000 --eval-every 375 --out runs/p61_cf09 > runs/p61_cf09.log 2>&1 &
OMP_NUM_THREADS=1 nohup python tools/train_online.py --sdn $S --totem $Z --q-form afterstate --seed 0 --control-frac 0.9 --reward-norm --episodes 3000 --eval-every 375 --out runs/p61_cf09_norm > runs/p61_cf09_norm.log 2>&1 &
OMP_NUM_THREADS=1 nohup python tools/train_online.py --sdn $S --totem $Z --q-form afterstate --seed 0 --reward-norm --episodes 1000 --eval-every 125 --out runs/p61_norm > runs/p61_norm.log 2>&1 &
# las tres configuraciones × 3 semillas, de a tres a la vez; a F se le agregan las opciones que ganen en los
# pilotos de la 0.6.1 (por ejemplo --control-frac 0.9 --reward-norm --episodes 3000 --eval-every 375)
for c in a b c; do
  case $c in a) F="--q-form afterstate";; b) F="--q-form direct";; c) F="--q-form afterstate --popart";; esac
  for s in 0 1 2; do OMP_NUM_THREADS=1 nohup python tools/train_online.py --sdn $S --totem $Z $F --seed $s --out runs/on_${c}_s$s > runs/on_${c}_s$s.log 2>&1 & done; wait
done; echo listo
# selección y compuerta C (sin la prueba); después, la prueba una sola vez
python3 -I tools/compare_online.py --sdn $S --totem $Z --out runs/seleccion runs/on_?_s?
python3 -I tools/compare_online.py --sdn $S --totem $Z --out runs/seleccion --test --tm $T runs/on_?_s?
```

Todas las configuraciones llevan castigo 0,01 por salto de más (DD57), mezcla de pares 1,1,1, escalas de entrenamiento de 0,8 a 2,5 y ruido 0,3, fijados antes de entrenar. La corrida del piloto (`on_a_s0`) es la semilla 0 de la configuración (a) y entra en la selección.

## La noche de la 0.7 (T69)

```bash
cd ~/masters/drsir/flowsim
bash tools/run_night_07.sh --corta                 # ensayo general, ~35-40 min: todas las etapas con pocos datos
nohup bash tools/run_night_07.sh > runs/n07.out 2>&1 &
tail -f runs/n07/RESUMEN.txt
```

Etapas: pruebas; prueba mínima de (a) con la observación 2; datos de (d) (80 000 episodios, `nproc - 2` procesos; se cambia con `EP_GEN=`); (d) con 3 semillas en la CPU a la vez que (a), (b) y (c) con 3 semillas en la GPU (3000 episodios); la segunda vuelta de (d) si su media es < 1 y su mejor semilla pasa la compuerta; la selección y la compuerta C sin la prueba. La prueba se calcula después, una sola vez, con `compare_online.py --test`.
