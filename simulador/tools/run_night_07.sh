#!/usr/bin/env bash
# La noche de la 0.7 (DD93, T69): pruebas, datos y entrenamiento del método (d), las configuraciones (a), (b) y (c)
# con los arreglos, una segunda vuelta de (d) si corresponde y la selección con la compuerta C. Sin la prueba (DD84).
#
# Uso (desde la carpeta de flowsim, con drsir-rl activo, el cargador conectado y sin emular):
#   bash tools/run_night_07.sh            todo
#   bash tools/run_night_07.sh --corta    ensayo general: las mismas etapas con pocos datos y episodios (~30 min), y la
#                                         segunda vuelta de (d) siempre, para probar también ese camino
# Los tamaños se pueden cambiar sin tocar el guion: EP_GEN (episodios de datos de (d) por ronda), EP_DQN (episodios de
# (a), (b) y (c)), EVAL_EVERY, EPOCHS (épocas de (d)) y WORKERS (procesos del generador); por ejemplo
#   EP_GEN=80000 bash tools/run_night_07.sh
#
# Reglas fijadas antes de mirar (DD93):
# - (d) pasa a la segunda vuelta solo si la media de los mejores puntajes de sus 3 semillas es < 1,000 y la semilla
#   elegida pasa la compuerta C. La segunda vuelta completa con esa política y entrena solo con sus datos.
# - La selección entre todas las configuraciones es la de DD70/DD90 (compare_online.py). La prueba no se calcula.
# Todo queda en runs/n07/; el resumen, en runs/n07/RESUMEN.txt. Si una etapa falla, el guion se detiene ahí.
set -euo pipefail

S=${S:-$HOME/masters/drsir/repo/SDNapps_proac}
T=${T:-data/geant23_tm_from_iperf3.csv}
Z=${Z:-$HOME/masters/drsir/data/totem}
OUT=runs/n07
EP_GEN=${EP_GEN:-80000}; EP_DQN=${EP_DQN:-3000}; EVAL_EVERY=${EVAL_EVERY:-375}; EPOCHS=${EPOCHS:-150}
WORKERS=${WORKERS:-$(( $(nproc) - 2 ))}; FORCE_R2=""
if [[ "${1:-}" == "--corta" ]]; then
  OUT=runs/n07_corta; EP_GEN=300; EP_DQN=60; EVAL_EVERY=30; EPOCHS=8; FORCE_R2=1
fi
COMMON="--obs-version 2 --topk 5 --control-frac 0.9 --a-delay 2 --scale-range 0.8,3.0"
mkdir -p "$OUT"
LOG="$OUT/RESUMEN.txt"
say() { echo "[$(date '+%H:%M:%S')] $*" | tee -a "$LOG"; }

# ---------------------------------------------------------------- 0. condiciones
[[ -f flowsim/adv.py && -f tools/train_adv.py ]] || { echo "Corre esto desde la carpeta de flowsim 0.7"; exit 1; }
if [[ -e "$OUT/.terminado" ]]; then echo "$OUT ya tiene una noche terminada; muévela o bórrala antes"; exit 1; fi
if pgrep -f "ryu-manager|mininet|run_drsir" > /dev/null; then echo "Hay una emulación corriendo: no se entrena a la vez"; exit 1; fi
say "flowsim $(git --no-pager log --oneline -1 2>/dev/null || echo '(sin git)'); $(python3 -c 'import numpy, torch; print("numpy", numpy.__version__, "| torch", torch.__version__, "| cuda", torch.cuda.is_available())')"
say "perfil de energía: $(powerprofilesctl get 2>/dev/null || echo 'desconocido') (las campañas usan balanced); procesos para generar: $WORKERS"
say "tamaños: $EP_GEN episodios de datos por ronda de (d), $EP_DQN episodios de (a)/(b)/(c), $EPOCHS épocas de (d)${FORCE_R2:+; ensayo general (segunda vuelta forzada)}"
python3 -c 'import torch, sys; sys.exit(0 if torch.cuda.is_available() else 1)' || { say "No hay GPU visible para PyTorch"; exit 1; }

# ---------------------------------------------------------------- 1. pruebas
say "1. pruebas"
python3 -I tools/test_online.py $S $T $Z > "$OUT/test_online.log" 2>&1 || { say "FALLA test_online (ver $OUT/test_online.log)"; exit 1; }
python3 -I tools/test_adv.py $S $T $Z > "$OUT/test_adv.log" 2>&1 || { say "FALLA test_adv"; exit 1; }
python tools/test_popart.py $S $T > "$OUT/test_popart.log" 2>&1 || { say "FALLA test_popart"; exit 1; }
say "   $(tail -n 1 $OUT/test_online.log); $(tail -n 1 $OUT/test_adv.log); $(tail -n 1 $OUT/test_popart.log)"

# ---------------------------------------------------------------- 2. prueba mínima de la DQN con la observación 2
say "2. prueba mínima de (a) con la observación 2"
python tools/train_online.py --sdn $S --totem $Z --smoke --q-form afterstate $COMMON --out "$OUT/smoke_a" > "$OUT/smoke_a.log" 2>&1 \
  || { say "FALLA la prueba mínima (ver $OUT/smoke_a.log)"; exit 1; }
say "   $(grep -h 'paridad' $OUT/smoke_a.log | cut -c1-150)"

# ---------------------------------------------------------------- 3. datos de (d), ronda 1
say "3. datos de (d), ronda 1: $EP_GEN episodios"
python3 -I tools/gen_adv.py --sdn $S --totem $Z --out "$OUT/data_r1" --episodes $EP_GEN --workers $WORKERS --seed 1 \
  > "$OUT/data_r1.log" 2>&1 || { say "FALLA gen_adv (ver $OUT/data_r1.log)"; exit 1; }
sed 's/^/   /' "$OUT/data_r1/resumen.txt" | tee -a "$LOG"

# ---------------------------------------------------------------- 4. (d) ronda 1 en la CPU y (a), (b), (c) en la GPU, a la vez
say "4. (d) ronda 1, 3 semillas (CPU), en paralelo con (a), (b) y (c), 3 semillas cada una (GPU)"
pids=()
for s in 0 1 2; do
  OMP_NUM_THREADS=2 python3 -I tools/train_adv.py --data "$OUT/data_r1" --sdn $S --totem $Z --out "$OUT/adv_r1_s$s" --seed $s \
    --epochs $EPOCHS > "$OUT/adv_r1_s$s.log" 2>&1 &
  pids+=($!)
done
for c in a b c; do
  case $c in a) F="--q-form afterstate";; b) F="--q-form direct";; c) F="--q-form afterstate --popart";; esac
  q=()
  for s in 0 1 2; do
    OMP_NUM_THREADS=1 python tools/train_online.py --sdn $S --totem $Z $F $COMMON --seed $s --episodes $EP_DQN \
      --eval-every $EVAL_EVERY --out "$OUT/dqn_${c}_s$s" > "$OUT/dqn_${c}_s$s.log" 2>&1 &
    q+=($!)
  done
  for p in "${q[@]}"; do wait $p || say "   AVISO: una corrida de ($c) terminó con error (ver $OUT/dqn_${c}_s*.log)"; done
  say "   ($c) lista: $(for s in 0 1 2; do python3 -c "import json;b=json.load(open('$OUT/dqn_${c}_s$s/best.json'));print('s$s %.4f' % b['best_score'], end='; ')" 2>/dev/null || echo -n "s$s sin resultado; "; done)"
done
for p in "${pids[@]}"; do wait $p || { say "FALLA el entrenamiento de (d), ronda 1"; exit 1; }; done
say "   (d) ronda 1: $(for s in 0 1 2; do python3 -c "import json;b=json.load(open('$OUT/adv_r1_s$s/best.json'));print('s$s %.4f (δ %g, compuerta %s)' % (b['best_score'], b['best_delta'], 'pasa' if b['gate_C_seed'] else 'no pasa'), end='; ')"; done)"

# ---------------------------------------------------------------- 5. segunda vuelta de (d), si corresponde
DEC=$(python3 - "$OUT" <<'EOF'
import json, sys, statistics as st
out = sys.argv[1]
b = [json.load(open("%s/adv_r1_s%d/best.json" % (out, s))) for s in range(3)]
mean = st.mean(x["best_score"] for x in b)
best = min(range(3), key=lambda s: (b[s]["best_score"], s))
go = mean < 1.0 and b[best]["gate_C_seed"]
print("%s %d %.5f" % ("si" if go else "no", best, mean))
EOF
)
read GO BEST MEAN <<< "$DEC"
# las corridas de la DQN entran a la selección solo si terminaron y su evaluador en NumPy reproduce la red (paridad)
RUNS="$OUT/adv_r1_s0 $OUT/adv_r1_s1 $OUT/adv_r1_s2"
for d in $(ls -d $OUT/dqn_?_s? 2>/dev/null); do
  if [[ -f $d/best.json ]] && grep -q "paridad.*-> OK" "$d.log"; then RUNS="$RUNS $d"; else say "   fuera de la selección: $d (sin terminar o sin paridad)"; fi
done
if [[ "$GO" == "si" || -n "$FORCE_R2" ]]; then
  if [[ "$GO" == "si" ]]; then
    say "5. segunda vuelta de (d): media de la ronda 1 $MEAN < 1 y la semilla $BEST pasa la compuerta; se completa con su política"
  else
    say "5. segunda vuelta de (d) forzada por el ensayo general (media de la ronda 1 $MEAN); se completa con la semilla $BEST"
  fi
  python3 -I tools/gen_adv.py --sdn $S --totem $Z --out "$OUT/data_r2" --episodes $EP_GEN --workers $WORKERS --seed 2 \
    --policy "$OUT/adv_r1_s$BEST/model_best.npz" > "$OUT/data_r2.log" 2>&1 || { say "FALLA gen_adv, ronda 2"; exit 1; }
  sed 's/^/   /' "$OUT/data_r2/resumen.txt" | tee -a "$LOG"
  pids=()
  for s in 0 1 2; do
    OMP_NUM_THREADS=4 python3 -I tools/train_adv.py --data "$OUT/data_r2" --sdn $S --totem $Z --out "$OUT/adv_r2_s$s" --seed $s \
      --epochs $EPOCHS > "$OUT/adv_r2_s$s.log" 2>&1 &
    pids+=($!)
  done
  for p in "${pids[@]}"; do wait $p || { say "FALLA el entrenamiento de (d), ronda 2"; exit 1; }; done
  say "   (d) ronda 2: $(for s in 0 1 2; do python3 -c "import json;b=json.load(open('$OUT/adv_r2_s$s/best.json'));print('s$s %.4f (δ %g)' % (b['best_score'], b['best_delta']), end='; ')"; done)"
  RUNS="$RUNS $OUT/adv_r2_s0 $OUT/adv_r2_s1 $OUT/adv_r2_s2"
else
  say "5. sin segunda vuelta de (d): media de la ronda 1 $MEAN (hace falta < 1 y que la mejor semilla pase la compuerta)"
fi

# ---------------------------------------------------------------- 6. selección y compuerta C (sin la prueba)
say "6. selección (DD70/DD90) y compuerta C, sin la prueba"
python3 -I tools/compare_online.py --sdn $S --totem $Z --out "$OUT/seleccion" $RUNS > "$OUT/seleccion.log" 2>&1 \
  || { say "FALLA compare_online (ver $OUT/seleccion.log)"; exit 1; }
grep -E "^  [0-9]|ELEGIDA|MODELO PARA|COMPUERTA C DEL" "$OUT/seleccion/seleccion.txt" | cut -c1-240 | sed 's/^/   /' | tee -a "$LOG"
touch "$OUT/.terminado"
say "listo. Pega o adjunta $LOG y $OUT/seleccion/seleccion.txt"
