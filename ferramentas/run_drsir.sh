#!/usr/bin/env bash
# Corrida de DRSIR en el entorno propio: Ryu (drsir-ryu) + agente (drsir-agent) + Mininet GÉANT-23 con una matriz.
#
# Uso:   ~/masters/drsir/tools/run_drsir.sh <nombre> [matriz]
# Ej.:   ~/masters/drsir/tools/run_drsir.sh primera IntraTM-2005-01-02-00-00
# Opcional: DELAY=0ms ~/masters/drsir/tools/run_drsir.sh ...   (por defecto 1ms, el de GeantTM_Original.py)
# Opcional: AGENT_START=traffic ...  (el agente arranca cuando empiezan los clientes de iperf3;
#           por defecto AGENT_START=ryu: junto con el controlador, como execute_dRL.sh)
#
# Versión 2 (19 de noviembre, noche). Opciones nuevas; sin ninguna, la corrida es igual a la versión 1:
#   REPO_BRANCH=drsir-ajustes   rama esperada del repositorio (por defecto own-env-py3). Las opciones
#                            Las opciones AJUSTE_* solo valen con la rama drsir-ajustes (no publicada todavía).
#   POLICY=shortest|argmin   referencia que no aprende (policy_runner.py) en lugar del agente (drsir).
#   POLICY=file POLICY_FILE=<json>  caminos fijos de un archivo con el formato de drl_paths.json
#                            (el sistema propio entrenado en flowsim, evaluado en emulación).
#   SCENARIO=B               escenario B (DD28, funcionamiento adicional): todos los clientes a la vez,
#                            flujos de B_DURATION s (280 desde v2.3: los 28 ciclos del agente ven tráfico).
#   SCALE=<x>                tasa de iperf3 multiplicada por x (DD29: solo escenarios declarados o curvas).
#   LINK_LOSS="a-b:pct,..."  pérdida configurada en esos enlaces, por sentido (validación, DD32).
#   PING_PROBE="a-b,..."     RTT de esos pares de hosts al terminar el tráfico (validación, DD32).
# Comprueba además que iperf3 sea la 3.6 y cuenta los switches en OVS con list-br (V37).
# Versión 2.6 (24 nov, T40): al cerrar mata los iperf3 que deja Mininet (V69) y lo registra en events.tsv;
# run_info.txt anota cuántos había vivos al arrancar.
# Versión 2.7 (25 nov, fase 3, T55): MEASURE=1 enciende la medición por par (DD77): Ryu carga además
#   $TOOLS/ryu_apps/pair_meter.py, que escribe <corrida>/measure/ (demand.json, rounds.jsonl, counters.csv).
#   Vale para las dos ramas y para todas las políticas; el repositorio no cambia. MEASURE_PERIOD (10 s por
#   defecto). Sin MEASURE, la corrida es la de v2.6. Avisa si el perfil de energía no es balanced.
# Versión 2.14 (27 nov, T60): solo cambia el número; night_compare.py sirve también para la 6b.
# Versión 2.13 (27 nov, T81): SKIP_FIRST=1 hace que el sistema propio no decida con la primera ventana con tráfico
#   (online_runner.py); run_info lo anota como "primera ventana:" y loop_check.py replica la misma regla.
# Versión 2.12 (27 nov): solo cambia el número; analyze_run.py ya no se cae si el sistema propio cambia una sola vez.
# Versión 2.11 (26 nov, tarde): solo cambia el número; la noche de carga alta trae night_compare.py (DD100).
# Versión 2.10 (26 nov): SMOKE=<s> es la prueba de humo: Ryu y Mininet sin tráfico (--iperf=no) ni agente,
#   <s> segundos; falla si Ryu registra un error, si el controlador no calcula métricas de enlaces o, con
#   INSTALL_NOW=1, si no repasa. Atrapa en ~2 min lo que pasa en las primeras vueltas (f3c del 26 nov).
#   Con INSTALL_NOW, el resumen cuenta también las vueltas con métricas incompletas (se saltan, DD99).
# Versión 2.9 (25 nov, noche): con INSTALL_NOW, el resumen cuenta las líneas "metrics k_paths" del controlador y avisa
#   si no hay (sin la espera de estadísticas de puertos, el controlador no calculaba métricas de enlaces). Las
#   instalaciones y su demora desde el archivo salen con INSTALL_NOW, también para el DRSIR con ajustes, y los repasos
#   de own_install.py (DD98): sin ellos, una regla que vence por inactividad no vuelve.
# Versión 2.8 (25 nov, fase 3, T56 y T74): el sistema propio en el lazo.
#   POLICY=online                 la voraz en línea, la regla base (online_runner.py, en drsir-rl, con flowsim.controller)
#   POLICY=ipa MODEL=<npz>        la IPA en línea: la red Q de ventaja sobre la regla base (DD94; nombre de D12)
#   Las dos necesitan MEASURE=1, REPO_BRANCH=drsir-ajustes y AJUSTE_INSTALL=dir. El estado inicial es el camino por
#   capacidad (DD88). INSTALL_NOW=1 (por defecto con online e ipa): el controlador instala apenas cambia
#   drl_paths.json (DD91; own_install.py de drsir-ajustes). Por la regla 1 vale también para el DRSIR con ajustes
#   (POLICY=drsir en drsir-ajustes, INSTALL_NOW=1 explícito): su agente escribe el archivo con un intercambio atómico.
#   El DRSIR original (own-env-py3) instala en su vuelta. STABILITY (0.01, DD80, confirmado), HOP_PENALTY (0.01),
#   FLOWSIM_DIR (~/masters/drsir/flowsim).
#   FLOW_DUMP=<s>: a los <s> s de arrancar la política, guarda las tablas de flujos de los 23 switches en flows/.
#
# Orden, como execute_dRL.sh de la máquina de Ryu: controlador y agente a la vez; después la red.
# Todo lo que produce la corrida queda en ~/masters/drsir/experiments/<fecha>_<nombre>/.
# El repositorio no se modifica (PYTHONDONTWRITEBYTECODE=1 y RUN_DIR fuera del repositorio).

set -uo pipefail
export LC_NUMERIC=C   # printf con punto decimal (sistema en español)

NAME="${1:?Uso: run_drsir.sh <nombre> [IntraTM-2005-01-02-HH-00]}"
TM="${2:-IntraTM-2005-01-02-00-00}"
DELAY="${DELAY:-1ms}"
AGENT_START="${AGENT_START:-ryu}"
REPO_BRANCH="${REPO_BRANCH:-own-env-py3}"
POLICY="${POLICY:-drsir}"
MEASURE="${MEASURE:-0}"
MEASURE_PERIOD="${MEASURE_PERIOD:-10}"
MODEL="${MODEL:-}"
STABILITY="${STABILITY:-0.01}"
SKIP_FIRST="${SKIP_FIRST:-0}"   # v2.13 (T81): 1 = el sistema propio no decide con la primera ventana con tráfico
HOP_PENALTY="${HOP_PENALTY:-0.01}"
FLOW_DUMP="${FLOW_DUMP:-}"
ONLINE=0; case "$POLICY" in online|ipa) ONLINE=1;; esac
INSTALL_NOW="${INSTALL_NOW:-$ONLINE}"
TRAFFIC_MODE="${SCENARIO:-A}"
SCALE="${SCALE:-1}"
B_DURATION="${B_DURATION:-280}"
LINK_LOSS="${LINK_LOSS:-}"
PING_PROBE="${PING_PROBE:-}"
SMOKE="${SMOKE:-}"   # v2.10: prueba de humo de <s> segundos, sin tráfico ni agente

MASTERS="$HOME/masters"
REPO="$MASTERS/drsir/repo"
APP="$REPO/SDNapps_proac"
TOOLS="$MASTERS/drsir/tools"
TRAFFIC="$MASTERS/originals/ryu_vm_assets/scriptsTraffic"
ENVS="$HOME/miniforge3/envs"
RYU="$ENVS/drsir-ryu/bin/ryu-manager"
AGENT_PY="$ENVS/drsir-agent/bin/python"
RL_PY="$ENVS/drsir-rl/bin/python"
FLOWSIM_DIR="${FLOWSIM_DIR:-$MASTERS/drsir/flowsim}"
SYS_PY="/usr/bin/python3"
RUN_DIR="$MASTERS/drsir/experiments/$(date +%Y-%m-%d_%H%M)_${NAME}"
EVENTS="$RUN_DIR/logs/events.tsv"

die() { echo "ERROR: $*" >&2; exit 1; }
ev()  { printf "%.3f\tlauncher\t%s\n" "$(date +%s.%N)" "$*" >> "$EVENTS"; echo ">>> $*"; }

# --- 0. Comprobaciones previas ---
[ -x "$RYU" ]        || die "no encuentro $RYU (entorno drsir-ryu)"
[ -x "$AGENT_PY" ]   || die "no encuentro $AGENT_PY (entorno drsir-agent)"
[ -d "$TRAFFIC/$TM" ] || die "no existe la matriz $TRAFFIC/$TM"
[ -f "$TOOLS/geant23_mininet.py" ] || die "falta $TOOLS/geant23_mininet.py"
[ -f "$TOOLS/ryu_user_flags.py" ] || die "falta $TOOLS/ryu_user_flags.py"
"$ENVS/drsir-ryu/bin/python" "$TOOLS/ryu_lldp_delay_patch.py" --check > /dev/null \
  || die "la Ryu de drsir-ryu no tiene la modificación LLDP de Daniela (ryu_lldp_delay_patch.py --apply)"
case "$AGENT_START" in ryu|traffic) ;; *) die "AGENT_START debe ser ryu o traffic";; esac
case "$POLICY" in drsir|shortest|argmin|file|online|ipa) ;; *) die "POLICY debe ser drsir, shortest, argmin, file, online o ipa";; esac
POLICY_FILE="${POLICY_FILE:-}"
if [ "$POLICY" = file ]; then
  [ -f "$POLICY_FILE" ] || die "POLICY=file necesita POLICY_FILE con un archivo de caminos que exista"
  POLICY_FILE="$(readlink -f "$POLICY_FILE")"
fi
case "$TRAFFIC_MODE" in A|B) ;; *) die "SCENARIO debe ser A o B";; esac
case "$MEASURE" in 0|1) ;; *) die "MEASURE debe ser 0 o 1";; esac
MEASURE_APP=""
if [ "$MEASURE" = 1 ]; then
  MEASURE_APP="$TOOLS/ryu_apps/pair_meter.py"
  [ -f "$MEASURE_APP" ] && [ -f "$TOOLS/ryu_apps/pair_meter_core.py" ] || die "MEASURE=1 necesita $TOOLS/ryu_apps/pair_meter.py y pair_meter_core.py"
  awk -v x="$MEASURE_PERIOD" 'BEGIN{exit !(x+0>0)}' || die "MEASURE_PERIOD debe ser un número positivo"
fi
case "$REPO_BRANCH" in own-env-py3|drsir-ajustes) ;; *) die "REPO_BRANCH debe ser own-env-py3 o drsir-ajustes";; esac
awk -v x="$SCALE" 'BEGIN{exit !(x+0>0)}' || die "SCALE debe ser un número positivo"
BRANCH="$(git -C "$REPO" rev-parse --abbrev-ref HEAD)"
[ "$BRANCH" = "$REPO_BRANCH" ] || die "el repositorio está en la rama '$BRANCH'; se esperaba $REPO_BRANCH (REPO_BRANCH)"
if [ "$REPO_BRANCH" = "own-env-py3" ] && [ -n "${AJUSTE_1:-}${AJUSTE_2:-}${AJUSTE_INSTALL:-}" ]; then
  die "las opciones AJUSTE_* solo valen con REPO_BRANCH=drsir-ajustes (en own-env-py3 se ignorarían)"
fi
iperf3 --version 2>/dev/null | head -1 | grep -q "^iperf 3\.6 " || die "iperf3 no es la 3.6: $(iperf3 --version 2>&1 | head -1) (DD24)"
case "$POLICY" in shortest|argmin|file) [ -f "$TOOLS/policy_runner.py" ] || die "falta $TOOLS/policy_runner.py";; esac
case "$INSTALL_NOW" in 0|1) ;; *) die "INSTALL_NOW debe ser 0 o 1";; esac
if [ "$ONLINE" = 1 ]; then
  # v2.8: el sistema propio (fase 3)
  [ "$MEASURE" = 1 ] || die "POLICY=$POLICY necesita MEASURE=1: decide con la demanda medida por par (DD77)"
  [ "$REPO_BRANCH" = drsir-ajustes ] || die "POLICY=$POLICY corre en REPO_BRANCH=drsir-ajustes"
  [ "${AJUSTE_INSTALL:-orig}" = dir ] || die "POLICY=$POLICY necesita AJUSTE_INSTALL=dir: cada sentido con su propia decisión"
  [ -x "$RL_PY" ] || die "no encuentro $RL_PY (entorno drsir-rl)"
  [ -f "$TOOLS/online_runner.py" ] || die "falta $TOOLS/online_runner.py"
  [ -f "$FLOWSIM_DIR/flowsim/controller.py" ] || die "falta $FLOWSIM_DIR/flowsim/controller.py (flowsim 0.8)"
  if [ "$POLICY" = ipa ]; then
    [ -f "$MODEL" ] || die "POLICY=ipa necesita MODEL con el modelo de la IPA en línea (.npz)"
    MODEL="$(readlink -f "$MODEL")"
  else
    [ -z "$MODEL" ] || die "MODEL solo vale con POLICY=ipa (con POLICY=online decide la regla base)"
  fi
  awk -v x="$STABILITY" 'BEGIN{exit !(x+0>=0)}' || die "STABILITY debe ser un número ≥ 0"
  case "$SKIP_FIRST" in 0|1) ;; *) die "SKIP_FIRST debe ser 0 o 1";; esac
  awk -v x="$HOP_PENALTY" 'BEGIN{exit !(x+0>=0)}' || die "HOP_PENALTY debe ser un número ≥ 0"
  [ "$INSTALL_NOW" = 0 ] || [ -f "$APP/own_install.py" ] || die "falta own_install.py en drsir-ajustes: aplica el parche del repositorio (INSTALL_NOW=1)"
else
  # Regla 1 (D12): el DRSIR con ajustes también instala apenas decide; el original y las referencias, no
  if [ "$INSTALL_NOW" = 1 ]; then
    [ "$POLICY" = drsir ] && [ "$REPO_BRANCH" = drsir-ajustes ] || die "INSTALL_NOW=1 es para el sistema propio (online, ipa) y para el DRSIR con ajustes (POLICY=drsir en drsir-ajustes)"
    [ -f "$APP/own_install.py" ] || die "falta own_install.py en drsir-ajustes: aplica el parche del repositorio (INSTALL_NOW=1)"
  fi
  [ -z "$MODEL" ] || die "MODEL solo vale con POLICY=ipa"
  [ "$SKIP_FIRST" = 0 ] || die "SKIP_FIRST=1 solo vale con el sistema propio (POLICY=online o ipa)"
fi
[ -z "$FLOW_DUMP" ] || awk -v x="$FLOW_DUMP" 'BEGIN{exit !(x+0>0)}' || die "FLOW_DUMP debe ser un número de segundos"
[ -z "$(git -C "$REPO" status --porcelain)" ] || die "el repositorio tiene cambios sin registrar (git status)"
[ -e "$RUN_DIR" ] && die "ya existe $RUN_DIR"

echo "Se pedirá la contraseña de sudo una sola vez (Mininet necesita administrador)."
sudo -v || die "sin permisos de sudo"
( while true; do sudo -n true; sleep 50; done ) & SUDO_KEEP=$!

mkdir -p "$RUN_DIR"/{Metrics,stretch,logs,mininet,history/drl_paths,history/paths_metrics}
: > "$EVENTS"
cp "$APP/drl_paths.json" "$APP/paths_metrics.json" "$RUN_DIR/"   # estado inicial, como en el repositorio
if [ "$ONLINE" = 1 ]; then   # v2.8 (DD88): el sistema propio empieza por el camino por capacidad
  ( cd "$APP" && env DRSIR_RUN_DIR="$RUN_DIR" FLOWSIM_DIR="$FLOWSIM_DIR" PYTHONDONTWRITEBYTECODE=1 \
      "$RL_PY" -I "$TOOLS/online_runner.py" --initial ) > "$RUN_DIR/logs/agent_initial.log" 2>&1 \
    || die "no se pudo escribir el estado inicial (ver $RUN_DIR/logs/agent_initial.log)"
fi

{
  echo "corrida:      $(basename "$RUN_DIR")"
  echo "fecha:        $(date -Is)"
  echo "herramientas: v2.14"
  # v2.6 (V69): procesos de iperf3 que ya estaban vivos al arrancar (de corridas anteriores)
  echo "iperf3 vivos al arrancar: clientes $(pgrep -fc 'iperf3 -c ' || true), servidores $(pgrep -fc 'iperf3 -s ' || true)"
  echo "matriz:       $TM"
  echo "retardo:      $DELAY"
  echo "agente desde: $AGENT_START"
  echo "política:     $POLICY$([ "$POLICY" = file ] && echo " ($POLICY_FILE)")$([ "$POLICY" = online ] && echo " (voraz en línea)")$([ "$POLICY" = ipa ] && echo " (IPA en línea)")"
  [ "$ONLINE" = 0 ] && [ "$INSTALL_NOW" = 1 ] && echo "instalación:  apenas decide (INSTALL_NOW=1; regla 1, DRSIR con ajustes)"
  if [ "$ONLINE" = 1 ]; then
    [ "$POLICY" = ipa ] && echo "modelo:       $MODEL (md5 $(md5sum "$MODEL" | cut -c1-32))"
    echo "instalación:  $([ "$INSTALL_NOW" = 1 ] && echo "apenas decide (INSTALL_NOW=1, DD91)" || echo "en la vuelta del controlador (INSTALL_NOW=0)")"
    echo "estabilidad:  $STABILITY"
    echo "primera ventana: $([ "$SKIP_FIRST" = 1 ] && echo "no se decide (SKIP_FIRST=1, T81)" || echo "se decide")"
    echo "castigo por saltos: $HOP_PENALTY"
    echo "flowsim:      $(git -C "$FLOWSIM_DIR" rev-parse --short HEAD 2>/dev/null || echo ?) ($FLOWSIM_DIR)"
  fi
  [ -n "$FLOW_DUMP" ] && echo "tablas:       a los $FLOW_DUMP s de arrancar la política (FLOW_DUMP)"
  echo "escenario:    $TRAFFIC_MODE$([ "$TRAFFIC_MODE" = B ] && echo " (flujos de $B_DURATION s)")"
  echo "escala:       $SCALE"
  echo "pérdida conf: ${LINK_LOSS:-ninguna}"
  echo "ajustes:      A1=${AJUSTE_1:-0} A2=${AJUSTE_2:-0} INSTALL=${AJUSTE_INSTALL:-orig}"
  echo "medición:     $([ "$MEASURE" = 1 ] && echo "por par (pair_meter.py, cada $MEASURE_PERIOD s)" || echo "apagada")"
  # v2.2 (V46): estado de energía del equipo, que afecta la velocidad de la CPU
  echo "energía:      cargador=$(cat /sys/class/power_supply/A*/online 2>/dev/null | head -1) perfil=$(powerprofilesctl get 2>/dev/null || echo ?) gobernador=$(cat /sys/devices/system/cpu/cpu0/cpufreq/scaling_governor 2>/dev/null || echo ?)"
  echo "perfil ACPI:  $(cat /sys/firmware/acpi/platform_profile 2>/dev/null || echo ?)"
  echo "cpu MHz:      $(awk -F: '/cpu MHz/{s+=$2;n++} END{if(n) printf "%.0f", s/n}' /proc/cpuinfo) (media al arrancar)"
  echo "ryu parcheada: $("$ENVS/drsir-ryu/bin/python" "$TOOLS/ryu_lldp_delay_patch.py" --check | tail -1)"
  echo "repositorio:  $(git -C "$REPO" rev-parse HEAD) (rama $BRANCH, base $(git -C "$REPO" rev-parse --short base-27a5118))"
  echo "ryu:          $("$RYU" --version 2>&1 | tail -1)"
  echo "tensorflow:   $("$AGENT_PY" -c 'import tensorflow as tf; print(tf.__version__)' 2>/dev/null)"
  echo "mininet:      $(mn --version 2>&1)"
  echo "ovs:          $(ovs-vsctl --version | head -1)"
  echo "iperf3:       $(iperf3 --version | head -1)"
  echo "kernel:       $(uname -r)"
  echo "cpu:          $(nproc) hilos"
} > "$RUN_DIR/run_info.txt"
grep -q "cargador=0" "$RUN_DIR/run_info.txt" && echo "AVISO: el equipo no está conectado al cargador; las corridas tardan más (V46) y no se comparan con las demás."
grep -q "perfil=balanced" "$RUN_DIR/run_info.txt" || echo "AVISO: el perfil de energía no es balanced ($(grep -o 'perfil=[^ ]*' "$RUN_DIR/run_info.txt")); las campañas usan balanced."
grep -q "iperf3 vivos al arrancar: clientes 0, servidores 0" "$RUN_DIR/run_info.txt" || echo "AVISO: hay procesos de iperf3 vivos de antes ($(grep 'iperf3 vivos al arrancar' "$RUN_DIR/run_info.txt" | cut -d: -f2)); en B harán esperar al tope (V69)."

RYU_PID=""; AGENT_PID=""; MN_PID=""; WATCH_PID=""; VMSTAT_PID=""
cleanup() {
  ev "limpieza"
  touch "$RUN_DIR/STOP"
  [ -n "$MN_PID" ] && wait "$MN_PID" 2>/dev/null
  [ -n "$AGENT_PID" ] && kill "$AGENT_PID" 2>/dev/null
  [ -n "$RYU_PID" ] && kill "$RYU_PID" 2>/dev/null
  [ -n "$WATCH_PID" ] && kill "$WATCH_PID" 2>/dev/null
  [ -n "$VMSTAT_PID" ] && kill "$VMSTAT_PID" 2>/dev/null
  sleep 1
  sudo mn -c > "$RUN_DIR/logs/mn_clean_after.log" 2>&1
  # v2.6 (V69, T40): mn -c no mata a los iperf3 de los hosts; quedaban colgados y en B hacían esperar al tope de 90 s
  local nc ns
  nc="$(pgrep -fc 'iperf3 -c ' || true)"; ns="$(pgrep -fc 'iperf3 -s ' || true)"
  sudo pkill -f 'iperf3 -[cs] ' 2>/dev/null; sleep 1
  ev "iperf3 al cerrar: clientes $nc, servidores $ns; después de limpiar: $(pgrep -fc 'iperf3 -[cs] ' || true)"
  sudo chown -R "$(id -u):$(id -g)" "$RUN_DIR"
  kill "$SUDO_KEEP" 2>/dev/null
}
trap cleanup EXIT

# --- 0a. Política de caminos fijos: se guarda una copia del archivo en la corrida ---
[ "$POLICY" = file ] && cp "$POLICY_FILE" "$RUN_DIR/policy_file.json"

# --- 0b. Scripts de tráfico: los originales, o una copia escalada o del escenario B ---
TRAFFIC_USED="$TRAFFIC"
if [ "$TRAFFIC_MODE" = B ] || awk -v x="$SCALE" 'BEGIN{exit !(x+0!=1)}'; then
  TRAFFIC_USED="$RUN_DIR/mininet/traffic"
  "$SYS_PY" -I "$TOOLS/prepare_traffic.py" "$TRAFFIC" "$TM" "$TRAFFIC_USED" "$SCALE" "$TRAFFIC_MODE" "$B_DURATION" \
    | tee -a "$RUN_DIR/run_info.txt" || die "no se pudieron preparar los scripts de tráfico"
fi

# --- 1. Limpiar Mininet ANTES de arrancar el controlador (mn -c mata a ryu-manager) ---
ev "mn -c inicial"
sudo mn -c > "$RUN_DIR/logs/mn_clean_before.log" 2>&1

# --- 1b. Uso de CPU y memoria cada segundo, durante toda la corrida ---
vmstat -t 1 > "$RUN_DIR/logs/vmstat.log" 2>&1 & VMSTAT_PID=$!

# --- 2. Controlador Ryu (con las opciones que registraba la Ryu de la máquina de Daniela) ---
ev "arranca ryu-manager"
( cd "$APP" && exec env DRSIR_RUN_DIR="$RUN_DIR" PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PYTHONPATH="$APP" \
    MEASURE_PERIOD="$MEASURE_PERIOD" INSTALL_NOW="$INSTALL_NOW" \
    "$RYU" --user-flags "$TOOLS/ryu_user_flags.py" --observe-links --ofp-tcp-listen-port 6633 simple_monitor.py $MEASURE_APP ) \
    > "$RUN_DIR/logs/ryu.log" 2>&1 &
RYU_PID=$!
sleep 1
# --- 2b. Red GÉANT-23 con la matriz, 1 s después de Ryu ---
# Los switches tienen que conectarse dentro de los 10 s de espera inicial de simple_awareness
# (fanout = 4). Si se conectan cuando esa espera termina, cada evento de topología dispara
# get_topology (con time.sleep(0.5)) y el controlador se atrasa: corridas del 19-11 01:38 y 01:57.
ev "arranca Mininet ($TM, retardo $DELAY)"
( cd "$RUN_DIR/mininet" && exec sudo "$SYS_PY" "$TOOLS/geant23_mininet.py" \
    --controllerIp=127.0.0.1 --controllerPort=6633 --ac=yes --iperf="$([ -n "$SMOKE" ] && echo no || echo yes)" \
    --tm="$TM" --traffic-dir="$TRAFFIC_USED" --delay="$DELAY" --cli=no \
    --traffic-mode="$TRAFFIC_MODE" --b-duration="$B_DURATION" --link-loss="$LINK_LOSS" --ping-probe="$PING_PROBE" \
    --hold-until="$RUN_DIR/STOP" --events="$EVENTS" ) > "$RUN_DIR/logs/mininet.log" 2>&1 &
MN_PID=$!
sleep 4
if ! kill -0 "$RYU_PID" 2>/dev/null || grep -q Traceback "$RUN_DIR/logs/ryu.log"; then
  tail -20 "$RUN_DIR/logs/ryu.log"
  die "ryu-manager no arrancó (ver $RUN_DIR/logs/ryu.log); corrida abortada"
fi

# --- 3. Agente DRSIR (función; se llama según AGENT_START) ---
start_agent() {
  if [ "$POLICY" = drsir ]; then
    ev "arranca el agente (DRL_paths_threading.py)"
    ( cd "$APP" && exec env DRSIR_RUN_DIR="$RUN_DIR" PYTHONDONTWRITEBYTECODE=1 CUDA_VISIBLE_DEVICES="" INSTALL_NOW="$INSTALL_NOW" \
        "$AGENT_PY" -u DRL_paths_threading.py ) > "$RUN_DIR/logs/agent.log" 2>&1 &
  elif [ "$ONLINE" = 1 ]; then
    # v2.8: el sistema propio, en la misma posición que el agente y con el mismo registro (agent.log)
    ev "arranca el sistema propio (online_runner.py $POLICY)"
    ( cd "$APP" && exec env DRSIR_RUN_DIR="$RUN_DIR" PYTHONDONTWRITEBYTECODE=1 FLOWSIM_DIR="$FLOWSIM_DIR" \
        STABILITY="$STABILITY" HOP_PENALTY="$HOP_PENALTY" SKIP_FIRST="$SKIP_FIRST" \
        "$RL_PY" -I -u "$TOOLS/online_runner.py" "$POLICY" ${MODEL:+--model "$MODEL"} ) > "$RUN_DIR/logs/agent.log" 2>&1 &
  else
    # Misma posición en la corrida que el agente; mismo registro (agent.log), para que el análisis sea el mismo
    ev "arranca el agente (policy_runner.py $POLICY)"
    ( cd "$APP" && exec env DRSIR_RUN_DIR="$RUN_DIR" PYTHONDONTWRITEBYTECODE=1 CUDA_VISIBLE_DEVICES="" \
        "$AGENT_PY" -u "$TOOLS/policy_runner.py" "$POLICY" "$TOOLS" $POLICY_FILE ) > "$RUN_DIR/logs/agent.log" 2>&1 &
  fi
  AGENT_PID=$!
  if [ -n "$FLOW_DUMP" ]; then   # v2.8: una vez, las tablas de flujos (compuerta B: ~20 pares)
    ( sleep "$FLOW_DUMP"; mkdir -p "$RUN_DIR/flows"
      for i in $(seq 1 23); do sudo ovs-ofctl -O OpenFlow13 --no-names dump-flows "s$i" > "$RUN_DIR/flows/s$i.txt" 2>&1; done
      ev "tablas de flujos guardadas en flows/ (FLOW_DUMP=$FLOW_DUMP)" ) &
  fi
}
[ "$AGENT_START" = "ryu" ] && [ -z "$SMOKE" ] && start_agent

# --- 4. Copia de cada versión de drl_paths.json y paths_metrics.json (para el análisis de acciones y la línea base argmin) ---
snapshot_loop() {
  local f last_d="" last_p="" n_d=0 n_p=0 m
  while [ ! -e "$RUN_DIR/STOP" ]; do
    m="$(stat -c %y "$RUN_DIR/drl_paths.json" 2>/dev/null)"
    if [ -n "$m" ] && [ "$m" != "$last_d" ]; then
      # v2.2 (V45): el nombre lleva la hora de modificación del archivo, no la de la copia
      sleep 0.5; n_d=$((n_d+1)); last_d="$m"
      cp "$RUN_DIR/drl_paths.json" "$RUN_DIR/history/drl_paths/$(printf %03d $n_d)_$(date -r "$RUN_DIR/drl_paths.json" +%s.%N).json"
    fi
    m="$(stat -c %y "$RUN_DIR/paths_metrics.json" 2>/dev/null)"
    if [ -n "$m" ] && [ "$m" != "$last_p" ]; then
      sleep 0.5; n_p=$((n_p+1)); last_p="$m"
      cp "$RUN_DIR/paths_metrics.json" "$RUN_DIR/history/paths_metrics/$(printf %03d $n_p)_$(date -r "$RUN_DIR/paths_metrics.json" +%s.%N).json"
    fi
    sleep 0.5
  done
}
snapshot_loop & WATCH_PID=$!


# --- 5b. Comprobar que los 23 switches se conectan al controlador (hasta 90 s) ---
n_sw() { grep 'Datapath registered' "$RUN_DIR/logs/ryu.log" | awk '{print $3}' | sort -u | wc -l; }
for i in $(seq 1 90); do
  n="$(n_sw)"
  [ "$n" -ge 23 ] && break
  kill -0 "$RYU_PID" 2>/dev/null || { tail -20 "$RUN_DIR/logs/ryu.log"; die "ryu-manager se cayó; corrida abortada"; }
  sleep 1
done
sudo ovs-vsctl show > "$RUN_DIR/logs/ovs_show.txt" 2>&1   # estado de cada switch y de su conexión al controlador
# V37: OVS 3.3.9 no imprime is_connected en "show"; se cuentan los switches (bridges) que existen en OVS.
ev "switches distintos registrados en Ryu: $n de 23; switches en OVS: $(sudo ovs-vsctl list-br 2>/dev/null | wc -l)"
[ "$n" -ge 23 ] || { tail -20 "$RUN_DIR/logs/ryu.log"; die "solo $n switches distintos registrados en 90 s; corrida abortada (ver logs/ovs_show.txt)"; }

# v2.4: si Ryu registra una excepción al arrancar (un Traceback en ryu.log), la corrida se aborta y
# run_batch.sh la repite una vez.
ryu_ok() { ! grep -q Traceback "$RUN_DIR/logs/ryu.log"; }
ryu_ok || { tail -20 "$RUN_DIR/logs/ryu.log"; die "Ryu registró una excepción al arrancar; corrida abortada"; }

# --- 5b. v2.10: la prueba de humo. Sin tráfico ni agente: <SMOKE> segundos mirando las vueltas del controlador ---
if [ -n "$SMOKE" ]; then
  ev "prueba de humo: $SMOKE s sin tráfico ni agente"
  T_END=$((SECONDS + SMOKE))
  while [ "$SECONDS" -lt "$T_END" ]; do
    ryu_ok || { tail -20 "$RUN_DIR/logs/ryu.log"; die "PRUEBA DE HUMO: FALLA, Ryu registró un error (ver logs/ryu.log)"; }
    kill -0 "$RYU_PID" 2>/dev/null || die "PRUEBA DE HUMO: FALLA, ryu-manager terminó"
    sleep 1
  done
  NKP=$(grep -c 'metrics k_paths' "$RUN_DIR/logs/ryu.log" 2>/dev/null || true)
  NRF=$(grep -c '^\[INSTALL_NOW\] repaso [0-9]' "$RUN_DIR/logs/ryu.log" 2>/dev/null || true)
  NIN=$(grep -c 'métricas de enlaces incompletas' "$RUN_DIR/logs/ryu.log" 2>/dev/null || true)
  NI1=$(grep -c '^\[INSTALL_NOW\] 1: ' "$RUN_DIR/logs/ryu.log" 2>/dev/null || true)
  echo "prueba de humo: métricas de enlaces ${NKP:-0}; vueltas con métricas incompletas ${NIN:-0}; instalación inicial ${NI1:-0}; repasos ${NRF:-0}" | tee -a "$RUN_DIR/run_info.txt"
  [ "${NKP:-0}" -ge 2 ] || die "PRUEBA DE HUMO: FALLA, el controlador no calculó métricas de enlaces en ${SMOKE} s"
  if [ "$INSTALL_NOW" = 1 ]; then
    [ "${NI1:-0}" -ge 1 ] || die "PRUEBA DE HUMO: FALLA, no se instaló el estado inicial"
    [ "${NRF:-0}" -ge 2 ] || die "PRUEBA DE HUMO: FALLA, sin repasos"
  fi
  ev "PRUEBA DE HUMO: OK"
  echo "PRUEBA DE HUMO: OK ($(basename "$RUN_DIR"))"
  exit 0
fi

# --- 5c. Si AGENT_START=traffic, el agente arranca cuando empiezan los clientes de iperf3 ---
if [ "$AGENT_START" = "traffic" ]; then
  until grep -q "Launching clients" "$EVENTS"; do
    kill -0 "$MN_PID" 2>/dev/null || die "Mininet terminó antes de lanzar el tráfico"
    sleep 1
  done
  ryu_ok || { tail -20 "$RUN_DIR/logs/ryu.log"; die "Ryu registró una excepción antes del tráfico; corrida abortada"; }
  start_agent
fi

# --- 6. Esperar al agente (28 ciclos de 10 s) ---
echo "Corrida en marcha. Registros en $RUN_DIR/logs/ (por ejemplo: tail -f $RUN_DIR/logs/agent.log)"
wait "$AGENT_PID"; AGENT_RC=$?
ev "termina el agente (código $AGENT_RC)"
AGENT_PID=""

# --- 7. Cierre (lo hace cleanup al salir) y resumen ---
trap - EXIT
cleanup
echo
echo "=== Resumen de $(basename "$RUN_DIR") ==="
echo "ciclos del agente (stretch/):        $(ls "$RUN_DIR/stretch" | wc -l)"
echo "fotos de métricas (Metrics/):        $(ls "$RUN_DIR/Metrics" | wc -l)"
echo "versiones de drl_paths.json:         $(ls "$RUN_DIR/history/drl_paths" | wc -l)"
echo "versiones de paths_metrics.json:     $(ls "$RUN_DIR/history/paths_metrics" | wc -l)"
echo "reintentos D4:                       $(grep -c '\[D4\]' "$RUN_DIR/logs/agent.log")"
[ "$MEASURE" = 1 ] && echo "rondas de medición (measure/):      $(wc -l < "$RUN_DIR/measure/rounds.jsonl" 2>/dev/null || echo 0)"
if [ "$ONLINE" = 1 ]; then
  echo "ciclos del sistema propio (online/): $(($(wc -l < "$RUN_DIR/online/cycles.csv" 2>/dev/null || echo 1) - 1)), con cambio: $(awk -F, 'NR>1 && $13=="1"' "$RUN_DIR/online/cycles.csv" 2>/dev/null | wc -l), frenados por el umbral: $(awk -F, 'NR>1 && $13=="0" && $14+0>0' "$RUN_DIR/online/cycles.csv" 2>/dev/null | wc -l)"
fi
if [ "$INSTALL_NOW" = 1 ]; then   # v2.9: también para el DRSIR con ajustes; y el controlador tiene que seguir calculando las métricas de enlaces
  # demora entre el archivo y el fin de su instalación, sin la primera (el estado inicial espera a que la red esté lista)
  DLY=$(sed -n 's/^\[INSTALL_NOW\] \([0-9]*\): .*(\([0-9.]*\) s desde el archivo)$/\1 \2/p' "$RUN_DIR/logs/ryu.log" 2>/dev/null \
        | awk '$1 > 1 {print $2}' | LC_ALL=C sort -n | awk '{a[NR] = $1} END {if (NR) printf "%s / %s", a[int((NR + 1) / 2)], a[NR]; else printf "-"}')
  echo "instalaciones (installed/):          $(ls "$RUN_DIR/installed" 2>/dev/null | wc -l); desde el archivo, sin la primera (mediana / máx., s): $DLY"
  NRF=$(grep -c '^\[INSTALL_NOW\] repaso [0-9]' "$RUN_DIR/logs/ryu.log" 2>/dev/null || true)
  NCT=$(grep -c '^\[INSTALL_NOW\] repaso cortado' "$RUN_DIR/logs/ryu.log" 2>/dev/null || true)
  echo "repasos (sin cambios, cada 10 s):    ${NRF:-0}; cortados por un archivo nuevo: ${NCT:-0}"
  [ "${NRF:-0}" -gt 0 ] || echo "AVISO: sin repasos: una regla que vence no vuelve (DD98); falta la 2.ª parte del parche del repositorio del 25 nov."
  NKP=$(grep -c 'metrics k_paths' "$RUN_DIR/logs/ryu.log" 2>/dev/null || true)
  NIN=$(grep -c 'métricas de enlaces incompletas' "$RUN_DIR/logs/ryu.log" 2>/dev/null || true)
  echo "métricas de enlaces (metrics k_paths): ${NKP:-0}; vueltas con métricas incompletas (se saltan): ${NIN:-0}"
  [ "${NKP:-0}" -gt 0 ] || echo "AVISO: el controlador no calculó métricas de enlaces: falta la espera de estadísticas de puertos (parche del repositorio del 25 nov, 2.ª parte)."
fi
echo "errores (Traceback) por registro:"
for f in ryu agent mininet; do echo "  $f: $(grep -c Traceback "$RUN_DIR/logs/$f.log")"; done
echo "carpeta: $RUN_DIR"
