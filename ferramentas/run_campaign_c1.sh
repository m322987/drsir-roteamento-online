#!/usr/bin/env bash
# Campaña c1 (noche del 21 al 22 de noviembre de 2026).
# DRSIR original y nuestra DQN v1 (E1a, semilla 1, episodio 500), escenarios A y B, las 16 matrices,
# una corrida por sistema (DD48), todo con las herramientas v2.5 y en el mismo período (DD47).
# Orden: hora por hora y, dentro de cada hora, alternando sistemas, para que una deriva del equipo
# durante la noche no se confunda con la diferencia entre sistemas.
# DRSIR corre en su rama (own-env-py3); la DQN, en drsir-ajustes con AJUSTE_INSTALL=dir.
# Al terminar, o si se corta después de arrancar, deja experiments/c1_listo (E1b espera ese archivo).
# Opcional: SKIP_DRSIR_A=1 no repite DRSIR en A (ya está en la noche 1): 48 corridas, unas 6 h.
#
# Uso: systemd-inhibit --what=sleep:idle --who=drsir --why=c1 bash ~/masters/drsir/tools/run_campaign_c1.sh 2>&1 | tee -a ~/masters/drsir/experiments/c1_campana.log
set -u
REPO="$HOME/masters/drsir/repo"
TOOLS="$HOME/masters/drsir/tools"
EXP="$HOME/masters/drsir/experiments"
RT="$HOME/masters/drsir/flowsim/runs/e1a_s1"
HOURS="00 01 03 05 07 08 09 10 11 12 13 15 17 19 21 23"
KEEP=""
SKIP_DRSIR_A="${SKIP_DRSIR_A:-0}"
N=64; [ "$SKIP_DRSIR_A" = 1 ] && N=48

die() { echo "ERROR: $*"; exit 1; }

# --- Comprobaciones antes de arrancar: si alguna falla, no corre nada y no se crea c1_listo ---
grep -q 'herramientas: v2.5' "$TOOLS/run_drsir.sh" || die "las herramientas no son la v2.5"
[ "$(cat /sys/class/power_supply/A*/online 2>/dev/null | head -1)" = 1 ] || die "el equipo no está conectado al cargador"
for h in $HOURS; do [ -f "$RT/routing_${h}_x1.json" ] || die "falta $RT/routing_${h}_x1.json"; done
libre=$(df -BG --output=avail "$EXP" | tail -1 | tr -dc 0-9)
[ "$libre" -ge 12 ] || die "hay $libre GB libres; la campaña ocupa unos 7 GB y pido 12 de margen"
[ -z "$(git -C "$REPO" status --porcelain)" ] || die "el repositorio tiene cambios sin registrar (git status)"
for b in own-env-py3 drsir-ajustes; do
  git -C "$REPO" rev-parse -q --verify "$b" > /dev/null || die "no existe la rama $b"
done
[ ! -e "$EXP/c1_listo" ] || die "ya existe $EXP/c1_listo, de una campaña anterior"

echo "Campaña c1: $N corridas (16 horas; DRSIR y DQN; A y B; SKIP_DRSIR_A=$SKIP_DRSIR_A), unas $(( N / 8 )) h. Inicio: $(date -Is)"
echo "Se pide la contraseña de sudo una sola vez."
sudo -v || die "sin permisos de sudo"
( while true; do sudo -n true; sleep 50; done ) & KEEP=$!
trap 'git -C "$REPO" checkout -q own-env-py3; date -Is > "$EXP/c1_listo"; [ -n "$KEEP" ] && kill "$KEEP" 2>/dev/null' EXIT
export DRSIR_INHIBITED=1   # el systemd-inhibit de afuera cubre toda la campaña

on()  { git -C "$REPO" checkout -q "$1" || die "no pude pasar a la rama $1"; }
dqn() { REPO_BRANCH=drsir-ajustes AJUSTE_INSTALL=dir POLICY=file POLICY_FILE="$RT/routing_${1}_x1.json" \
          "$TOOLS/run_batch.sh" "$2" 1 "$1"; }

for h in $HOURS; do
  echo; echo "##### hora $h ($(date +%H:%M))"
  if [ "$SKIP_DRSIR_A" != 1 ]; then on own-env-py3; "$TOOLS/run_batch.sh" c1_drsirA 1 "$h"; fi
  on drsir-ajustes;  dqn "$h" c1_dqnA
  on own-env-py3; SCENARIO=B "$TOOLS/run_batch.sh" c1_drsirB 1 "$h"
  on drsir-ajustes;  SCENARIO=B dqn "$h" c1_dqnB
done
echo; echo "=== Campaña c1 terminada: $(date -Is) ==="
if ls "$EXP"/c1_*_fallos.txt > /dev/null 2>&1; then
  echo "Corridas que fallaron también al repetirse:"; cat "$EXP"/c1_*_fallos.txt
else
  echo "Ninguna corrida falló dos veces."
fi
