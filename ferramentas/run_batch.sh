#!/usr/bin/env bash
# Lote de corridas de DRSIR (o de una referencia) para las campañas de noche (DD36).
#
# Uso:   ~/masters/drsir/tools/run_batch.sh <prefijo> <repeticiones> <hora> [<hora> ...]
# Ej.:   ~/masters/drsir/tools/run_batch.sh n2 5 00 01 03 05 07 08 09 10 11 12 13 15 17 19 21 23
#        REP_FROM=2 ~/masters/drsir/tools/run_batch.sh n2 5 03 05     (repeticiones 2 a 5)
#        POLICY=shortest ~/masters/drsir/tools/run_batch.sh sp 3 00 09
#
# - Orden: repetición por repetición (r1 con todas las horas, después r2...), para que una deriva
#   del equipo durante la noche no se confunda con la variabilidad entre repeticiones.
# - Cada corrida es una llamada a run_drsir.sh, con nombre <prefijo>_r<rep>_<hora>. Las variables
#   (POLICY, SCENARIO, SCALE, REPO_BRANCH, AJUSTE_*, DELAY, LINK_LOSS...) pasan tal cual.
#   AGENT_START vale traffic si no se indica (DD23, DD38).
# - Opcionales: REP_FROM=<n> (primera repetición, por defecto 1) y PAUSE=<s> (pausa entre corridas, 30).
# - Todo corre dentro de systemd-inhibit: el equipo no se suspende mientras dura el lote.
# - Deja en experiments/: <prefijo>_lote.log (lo que sale en pantalla) y <prefijo>_fallos.txt (si hubo).
# - Para detenerlo: Ctrl+C una vez y esperar la limpieza de la corrida en curso.
# - v2.6 (V66): sale con 0 si todas las corridas terminaron y con 1 si alguna falló dos veces.
# - v2.10: FAIL_FAST=1 (lotes de prueba): la primera corrida que falla detiene el lote, sin repetirla.

set -uo pipefail
export LC_NUMERIC=C
ARGS=("$@")
[ "${#ARGS[@]}" -ge 3 ] || { sed -n '2,20p' "$0"; exit 1; }
PREFIX="$1"; REPS="$2"; shift 2; HOURS=("$@")
EXP="$HOME/masters/drsir/experiments"
TOOLS="$HOME/masters/drsir/tools"
TRAFFIC_DIR="$HOME/masters/originals/ryu_vm_assets/scriptsTraffic"
REP_FROM="${REP_FROM:-1}"
PAUSE="${PAUSE:-30}"
FAIL_FAST="${FAIL_FAST:-0}"
export AGENT_START="${AGENT_START:-traffic}"

[[ "$REPS" =~ ^[0-9]+$ ]] && [ "$REPS" -ge 1 ] || { echo "ERROR: <repeticiones> debe ser un entero >= 1"; exit 1; }
[[ "$PREFIX" =~ ^[A-Za-z0-9_-]+$ ]] || { echo "ERROR: el prefijo solo puede tener letras, números, _ y -"; exit 1; }
for h in "${HOURS[@]}"; do
  [ -d "$TRAFFIC_DIR/IntraTM-2005-01-02-$h-00" ] || { echo "ERROR: no existe la matriz de la hora $h"; exit 1; }
done

if [ -z "${DRSIR_INHIBITED:-}" ]; then
  exec env DRSIR_INHIBITED=1 systemd-inhibit --what=sleep:idle --who=drsir --why="lote $PREFIX" "$0" "${ARGS[@]}"
fi

LOG="$EXP/${PREFIX}_lote.log"
FAILS="$EXP/${PREFIX}_fallos.txt"
N=$(( (REPS - REP_FROM + 1) * ${#HOURS[@]} ))
[ "$N" -ge 1 ] || { echo "ERROR: REP_FROM ($REP_FROM) mayor que <repeticiones> ($REPS)"; exit 1; }

echo "Se pedirá la contraseña de sudo una sola vez para todo el lote."
sudo -v || { echo "ERROR: sin permisos de sudo"; exit 1; }
( while true; do sudo -n true; sleep 50; done ) & KEEP=$!
trap 'kill $KEEP 2>/dev/null' EXIT

{
  echo "=== Lote $PREFIX: $N corridas (repeticiones $REP_FROM a $REPS; horas ${HOURS[*]}), unos $(( N * 7 )) min ==="
  echo "inicio: $(date -Is)"
  echo "opciones: AGENT_START=$AGENT_START POLICY=${POLICY:-drsir} SCENARIO=${SCENARIO:-A} SCALE=${SCALE:-1}" \
       "REPO_BRANCH=${REPO_BRANCH:-own-env-py3} AJUSTE_1=${AJUSTE_1:-0} AJUSTE_2=${AJUSTE_2:-0}" \
       "AJUSTE_INSTALL=${AJUSTE_INSTALL:-orig} DELAY=${DELAY:-1ms} LINK_LOSS=${LINK_LOSS:-}"
  i=0; ok=0
  for r in $(seq "$REP_FROM" "$REPS"); do
    for h in "${HOURS[@]}"; do
      i=$((i + 1))
      echo; echo "### [$i/$N] $(date +%H:%M:%S) ${PREFIX}_r${r}_${h}"
      if "$TOOLS/run_drsir.sh" "${PREFIX}_r${r}_${h}" "IntraTM-2005-01-02-$h-00"; then
        ok=$((ok + 1))
      elif [ "$FAIL_FAST" = 1 ]; then
        echo "FALLO r$r $h $(date -Is); FAIL_FAST=1: el lote se detiene sin repetir" | tee -a "$FAILS"
        break 2
      else
        # v2.4: una corrida abortada (por ejemplo, si Ryu registra una excepción al arrancar) se repite una vez
        echo "FALLO r$r $h $(date -Is); se repite una vez como ${PREFIX}_r${r}_${h}_re"
        sleep "$PAUSE"
        if "$TOOLS/run_drsir.sh" "${PREFIX}_r${r}_${h}_re" "IntraTM-2005-01-02-$h-00"; then
          ok=$((ok + 1))
        else
          echo "FALLO r$r $h (también la repetición) $(date -Is)" | tee -a "$FAILS"
        fi
      fi
      sleep "$PAUSE"
    done
  done
  echo; echo "=== Fin del lote $PREFIX: $ok de $N corridas terminaron sin error ($(date -Is)) ==="
  [ -f "$FAILS" ] && { echo "Fallos:"; cat "$FAILS"; }
  # v2.6 (V66): el código de salida es 0 si todas terminaron (también tras repetirse) y 1 si alguna falló dos
  # veces. Antes salía 1 aunque no hubiera fallos, porque la última orden era la prueba de que existiera _fallos.txt.
  [ "$ok" -eq "$N" ]
} 2>&1 | tee -a "$LOG"
