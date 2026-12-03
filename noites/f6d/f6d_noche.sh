#!/usr/bin/env bash
# Fase 6d (T86, DD103): la noche con las reglas sin vencimiento.
# La IPA en línea y DRSIR original, alternados hora por hora. Primero B a 1× (las 16 horas), donde la IPA perdió
# clientes. Después B a 2× (las 12 horas), como segunda repetición de la carga alta; primero las 6 horas en que
# DRSIR se congestionó. Antes, la prueba de humo y un ancla (el camino más corto a las 09, B a 1×). 57 corridas, ~7 h.
# El cambio (DD103) está en la rama drsir-ajustes (drsir-ajustes_reglas_sin_vencer.patch): con INSTALL_NOW=1, las reglas
# no vencen por inactividad. DRSIR original (own-env-py3) no cambia.
# Dos comprobaciones de que el cambio está activo:
#   - en la prueba de humo, la línea de ryu.log con idle_timeout=0;
#   - en la primera corrida de la IPA (B a 1×, hora 00, con FLOW_DUMP=275): esa línea, y a los 275 s de lanzar los
#     clientes, las 506 reglas de entrada sin idle_timeout. Los 275 s quedan después de la ventana de medida (20 a 270 s)
#     y antes del informe final de iperf3.
#   Si el cambio no está activo, la noche se detiene. Si está activo y aun así falta algún cliente, avisa y sigue.
# Lo esperado y cómo se lee están en LEEME_fase6d.md, escrito antes de correr.
# Se detiene sola, y analiza y empaqueta lo que haya, si fallan 3 corridas seguidas (también al repetirse), si el ancla
# falla dos veces, si el cargador falta más de 15 min, si aparece experiments/f6d_parar o si se llega a HASTA.
#
# Uso (LEEME_fase6d.md), dos líneas:
#   sudo -v
#   HASTA=09:00 nohup bash ~/Descargas/paquete_fase6d/f6d_noche.sh > ~/masters/drsir/experiments/f6d_noche.log 2>&1 < /dev/null &
# HASTA=hh:mm (opcional): no empieza una corrida que, con el análisis (~15 min), terminaría después de esa hora.
# PLAN=1 bash f6d_noche.sh           solo comprueba y muestra el orden; no corre nada ni pide sudo.
# SOLO_ANALISIS=1 bash f6d_noche.sh  solo analiza y empaqueta las corridas f6d que ya existen.
set -uo pipefail
export LC_NUMERIC=C

PY=~/miniforge3/envs/drsir-rl/bin/python
T=~/masters/drsir/tools
E=~/masters/drsir/experiments
R=~/masters/drsir/repo
TM=~/masters/drsir/data/geant23_tm/geant23_tm_from_iperf3.csv
TRAFFIC=~/masters/originals/ryu_vm_assets/scriptsTraffic
MODEL=~/masters/drsir/flowsim/runs/n07/adv_r1_s1/model_ep2.npz
MODEL_MD5=6e25908aa0e4087c31196edb3e5439c4
VERDICT="$E/f6c_analisis/veredicto.txt"
SKIP=1                      # T81 dio SÍ (DD101): la IPA va con SKIP_FIRST=1, como en la 6b
HOURS1="00 01 03 05 07 08 09 10 11 12 13 15 17 19 21 23"   # B a 1×
HOURS2="07 08 09 10 12 13 05 11 15 17 19 21"               # B a 2×: primero las 6 horas en que DRSIR se congestionó
ANCHOR_H=09
TOTAL=57                    # 1 ancla + 16 × 2 + 12 × 2
MIN_RUN=7.3                 # minutos por corrida, con la pausa (6b y noche de carga alta: de 7,0 a 7,5)
RUN_S=438                   # lo mismo, en segundos
ANALYSIS_MIN=15             # el análisis y el paquete (en la 6b, 5 min)
GATE_DUMP=275               # FLOW_DUMP de la primera corrida de la IPA: s desde que arranca la política (= el lanzamiento de los clientes)
PSU="${PSU:-/sys/class/power_supply/A*/online}"
OUT="$E/f6d_analisis"
TAR="${TAR:-$HOME/Descargas/f6d_resultados.tar.gz}"
STOPFILE="$E/f6d_parar"
HASTA="${HASTA:-}"
PLAN="${PLAN:-0}"
SOLO_ANALISIS="${SOLO_ANALISIS:-0}"

die() { echo "ERROR: $*"; exit 1; }
say() { echo "== $(date '+%H:%M') $*"; }
label() { case $1 in sp) echo "camino más corto";; dr) echo "DRSIR original";; ipa) echo "IPA en línea";; esac; }
branch_of() { case $1 in sp|dr) echo own-env-py3;; *) echo drsir-ajustes;; esac; }
opts_of() {
  case $1 in
    sp)  echo "POLICY=shortest" ;;
    dr)  echo "POLICY=drsir" ;;
    ipa) echo "POLICY=ipa AJUSTE_INSTALL=dir MODEL=$MODEL SKIP_FIRST=$SKIP" ;;
  esac
}
charger() { [ "$(cat $PSU 2>/dev/null | head -1)" = 1 ]; }
eta() { date -d "+$(awk -v n="$1" -v m="$MIN_RUN" 'BEGIN{printf "%d", n * m + 0.5}') min" '+%H:%M'; }

# El orden: "<sistema> <escala> <hora> <prefijo> <repetición>" por línea
order() {
  echo "sp 1 $ANCHOR_H f6da_sp_B1 1"
  local i h
  i=0
  for h in $HOURS1; do
    if [ $((i % 2)) = 0 ]; then echo "ipa 1 $h f6d_ipa_B1 1"; echo "dr 1 $h f6d_dr_B1 1"
    else echo "dr 1 $h f6d_dr_B1 1"; echo "ipa 1 $h f6d_ipa_B1 1"; fi
    i=$((i + 1))
  done
  i=0
  for h in $HOURS2; do
    if [ $((i % 2)) = 0 ]; then echo "ipa 2 $h f6d_ipa_B2 1"; echo "dr 2 $h f6d_dr_B2 1"
    else echo "dr 2 $h f6d_dr_B2 1"; echo "ipa 2 $h f6d_ipa_B2 1"; fi
    i=$((i + 1))
  done
}

DEADLINE=""
if [ -n "$HASTA" ]; then
  DEADLINE=$(date -d "$HASTA" +%s 2>/dev/null) || die "HASTA=$HASTA no es una hora (hh:mm)"
  [ "$DEADLINE" -le "$(date +%s)" ] && DEADLINE=$((DEADLINE + 86400))
fi
fit() {   # cuántas corridas alcanzan antes de HASTA, contando desde ahora la prueba de humo (3 min) y el análisis
  [ -n "$DEADLINE" ] || { echo "$TOTAL"; return; }
  local n=$(( (DEADLINE - $(date +%s) - 180 - ANALYSIS_MIN * 60) / RUN_S ))
  [ $n -lt 0 ] && n=0; [ $n -gt $TOTAL ] && n=$TOTAL; echo $n
}

if [ "$PLAN" != 1 ] && [ "$SOLO_ANALISIS" != 1 ] && [ -z "${DRSIR_INHIBITED:-}" ]; then
  exec env DRSIR_INHIBITED=1 systemd-inhibit --what=sleep:idle --who=drsir --why="noche 6d" bash "$0" "$@"
fi
export DRSIR_INHIBITED=1
trap '' HUP

# --- La comprobación inicial (DD103), sobre la primera corrida de la IPA ---
GATE_STOP=""
gate_body() {
  local r i f a b n_in=0 n_idle=0 line inc mx
  r=$(ls -d "$E"/2026-*_f6d_ipa_B1_r1_00*/ 2>/dev/null | tail -1); r=${r%/}
  echo "Comprobación inicial (DD103): ${r:+$(basename "$r")}"
  if [ -z "$r" ]; then GATE_STOP="no encuentro la corrida de la IPA de las 00"; return; fi
  if grep -q "reglas con idle_timeout=0 (no vencen" "$r/logs/ryu.log" 2>/dev/null; then
    echo "1. ryu.log: SÍ, el controlador instala con idle_timeout=0"
  else
    echo "1. ryu.log: NO, falta la línea del cambio"
    GATE_STOP="el cambio no está activo: ryu.log de $(basename "$r") sin 'idle_timeout=0'"
  fi
  for i in $(seq 1 23); do
    f="$r/flows/s$i.txt"; [ -f "$f" ] || continue
    a=$(grep -c "nw_src=10\.0\.0\.$i," "$f"); b=$(grep "nw_src=10\.0\.0\.$i," "$f" | grep -c "idle_timeout=")
    n_in=$((n_in + a)); n_idle=$((n_idle + b))
  done
  echo "2. Tablas de flujos a los $GATE_DUMP s: $n_in reglas de entrada (esperado: 506), $n_idle con idle_timeout (esperado: 0)"
  if [ "$n_idle" -gt 0 ]; then GATE_STOP="las reglas siguen con idle_timeout en OVS ($n_idle de $n_in)"
  elif [ "$n_in" = 0 ]; then echo "   ATENCIÓN: sin tablas de flujos; el cambio se confirma solo con ryu.log"
  elif [ "$n_in" -lt 506 ]; then echo "   ATENCIÓN: faltan reglas de entrada; se mira mañana"; fi
  line=$(cd "$T" && $PY -I diag_clientes_b.py "$E" "$(basename "$r")" 2>&1 | grep -F "$(basename "$r") |")
  inc=$(echo "$line" | awk -F' [|] ' '{print $4}')
  mx=$(echo "$line" | awk -F' [|] ' '{split($6, x, " / "); print x[2]}')
  if [ -z "$inc" ]; then echo "3. Clientes: no pude leerlos (diag_clientes_b.py); se mira mañana"
  elif [ "$inc" = 0 ]; then echo "3. Clientes: SÍ, ninguno incompleto; el último terminó a los ${mx:-?} s (esperado: 288,3, como DRSIR)"
  else echo "3. Clientes: ATENCIÓN, $inc incompletos con el cambio activo; la noche sigue y se mira mañana"; fi
  [ -n "$line" ] && echo "   $line"
}
gate() {   # devuelve 1 si la noche tiene que parar
  mkdir -p "$OUT"
  gate_body > "$OUT/comprobacion_inicial.txt" 2>&1
  if [ -n "$GATE_STOP" ]; then echo "VEREDICTO: NO: $GATE_STOP. La noche se detiene." >> "$OUT/comprobacion_inicial.txt"
  else echo "VEREDICTO: SÍ: el cambio está activo; la noche sigue." >> "$OUT/comprobacion_inicial.txt"; fi
  sed 's/^/   /' "$OUT/comprobacion_inicial.txt"
  [ -z "$GATE_STOP" ] || { STOP="comprobación inicial: $GATE_STOP"; return 1; }
  return 0
}

# --- El análisis y el paquete (también si la noche se detiene antes) ---
check_line() {
  local r=${1%/} m l p2 p5 out
  m=$r/measure/measure_check.txt; l=$r/online/loop_check.txt
  p2=$(grep 'Compuerta B, parte 2' "$m" 2>/dev/null | tail -1 | awk '{print $NF}')
  p5=$(grep '^5\. Reglas de entrada que se pierden' "$m" 2>/dev/null | awk '{print $NF}')
  out="$(basename "$r")  medición: parte 2 ${p2:-?}, reglas perdidas ${p5:-?}"
  if [ -f "$l" ]; then
    out="$out; lazo: 1a $(sed -n 's/^1a\..*: \([0-9]* de [0-9]*\) ciclos.*/\1/p' "$l")"
    out="$out, 1b $(sed -n 's/^1b\..*; \([0-9.]*\) % de los pares.*/\1 %/p' "$l")"
    out="$out, 1c $(grep '^1c\.' "$l" | awk '{print $NF}')"
    out="$out, 3 mín $(sed -n 's/^3\..* mín \([0-9.]*\) %.*/\1 %/p' "$l") ($(grep '^3\.' "$l" | awk '{print $NF}'))"
    out="$out, demora $(sed -n 's/.*total \([0-9.]*\) \/ \([0-9.]*\)$/\1 s/p' "$l")"
  fi
  echo "$out"
}

analyze() {
  cd "$T" || return
  local runs1 runs2 anc r
  runs1=$(ls -d "$E"/2026-*_f6d_*_B1_*/ 2>/dev/null)
  runs2=$(ls -d "$E"/2026-*_f6d_*_B2_*/ 2>/dev/null)
  anc=$(ls -d "$E"/2026-*_f6da_*/ 2>/dev/null)
  mkdir -p "$OUT/B1" "$OUT/B2"
  if [ -z "$runs1$runs2$anc" ]; then say "no hay corridas de la 6d para analizar"; return; fi
  git -C $R checkout -q drsir-ajustes 2>/dev/null
  say "análisis: analyze_batch ($(echo $runs1 $runs2 $anc | wc -w) carpetas; ~5 min)"
  $PY -I analyze_batch.py --analyze analyze_run.py --sdn $R/SDNapps_proac --tm $TM --out "$OUT" $runs1 $runs2 $anc \
    > "$OUT/analyze_batch.log" 2>&1 || echo "ATENCIÓN: analyze_batch terminó con error (ver f6d_analisis/analyze_batch.log)"
  [ -f "$OUT/report.txt" ] && sed -n '1,/^$/p' "$OUT/report.txt"
  say "measure_check y loop_check"
  for r in $runs1 $runs2 $anc; do
    [ -d "$r/measure" ] || continue
    $PY -I measure_check.py "$r" --tm $TM > /dev/null 2>&1 || echo "measure_check falló en $r"
  done
  for r in $(ls -d "$E"/2026-*_f6d_ipa_*/ 2>/dev/null); do
    [ -d "$r/online" ] || continue
    $PY -I loop_check.py "$r" --tm $TM > /dev/null 2>&1 || echo "loop_check falló en $r"
  done
  for r in $runs1 $runs2 $anc; do check_line "$r"; done | tee "$OUT/comprobaciones.txt"
  if [ -f "$OUT/per_run.csv" ]; then
    [ -n "$runs1" ] && { say "comparación en B a 1×"; $PY -I night_compare.py --title "6d, B a 1× (con las reglas sin vencimiento)" \
      --per-run "$OUT/per_run.csv" --out "$OUT/B1" --sdn $R/SDNapps_proac $runs1 2> "$OUT/B1/night_compare.err" \
      || echo "ATENCIÓN: night_compare (B a 1×) terminó con error"; }
    [ -n "$runs2" ] && { say "comparación en B a 2×"; $PY -I night_compare.py --title "6d, B a 2× (segunda repetición)" \
      --per-run "$OUT/per_run.csv" --out "$OUT/B2" --sdn $R/SDNapps_proac $runs2 2> "$OUT/B2/night_compare.err" \
      || echo "ATENCIÓN: night_compare (B a 2×) terminó con error"; }
  else
    echo "ATENCIÓN: sin per_run.csv no hay comparación"
  fi
  say "clientes de iperf3 (diag_clientes_b.py)"
  [ -n "$runs1" ] && $PY -I diag_clientes_b.py "$E" 'f6d_*_B1_*' > "$OUT/diag_clientes_B1.txt" 2>&1
  [ -n "$runs2" ] && $PY -I diag_clientes_b.py "$E" 'f6d_*_B2_*' > "$OUT/diag_clientes_B2.txt" 2>&1
  [ -n "$anc" ] && $PY -I diag_clientes_b.py "$E" 'f6da_*' > "$OUT/diag_clientes_ancla.txt" 2>&1
  for f in "$OUT"/diag_clientes_*.txt; do
    [ -f "$f" ] && echo "$(basename "$f" .txt): $(grep -h '^Totales' "$f")"
  done
  say "duración de cada corrida (con la pausa de 30 s y la repetición, si la hubo)"
  $PY -I - "$E" <<'EOF' | tee "$OUT/duraciones.txt"
import datetime as dt, glob, os, re, statistics as st, sys
E = sys.argv[1]
for f in sorted(glob.glob(os.path.join(E, "f6d*_lote.log"))):
    t0, mins, bad = None, [], 0
    for line in open(f, errors="replace"):
        m = re.match(r"inicio: (\S+)", line)
        if m:
            t0 = dt.datetime.fromisoformat(m.group(1))
        m = re.search(r"Fin del lote \S+: (\d+) de (\d+) .*\((\S+)\) ===", line)
        if m and t0:
            mins.append((dt.datetime.fromisoformat(m.group(3)) - t0).total_seconds() / 60)
            bad += int(m.group(2)) - int(m.group(1))
            t0 = None
    if mins:
        print("%-24s %2d corridas: media %.1f min, mín %.1f, máx %.1f; fallaron también al repetirse: %d"
              % (os.path.basename(f)[:-9], len(mins), st.mean(mins), min(mins), max(mins), bad))
EOF
}

pack() {
  say "paquete para el chat (sin las salidas de iperf3, el historial de paths_metrics ni counters.csv)"
  mkdir -p "$OUT"
  cp "$E"/f6d*_lote.log "$OUT"/ 2>/dev/null
  cp "$E"/f6d*_fallos.txt "$OUT"/ 2>/dev/null
  [ -f "$E/f6d_humo.log" ] && cp "$E/f6d_humo.log" "$OUT/"
  [ -f "$E/f6d_noche.log" ] && cp "$E/f6d_noche.log" "$OUT/noche.log"
  (cd "$E" && tar czf "$TAR" --exclude='*/mininet' --exclude='*/history/paths_metrics' --exclude='*/measure/counters.csv' \
      --exclude='*/paths_metrics.json' f6d_analisis $(ls -d 2026-*_f6d_*/ 2026-*_f6da_*/ 2026-*_noche6d_humo/ 2>/dev/null)) \
    || echo "ATENCIÓN: tar terminó con error"
  [ -f "$TAR" ] || { echo "ATENCIÓN: no se creó $TAR"; return; }
  ls -lh "$TAR"
  if [ "$(du -m "$TAR" | cut -f1)" -gt 28 ]; then
    split -b 20M -d "$TAR" "${TAR%.tar.gz}.parte_" && echo "Pesa más de 28 MB: va también en pedazos:" && ls -lh "${TAR%.tar.gz}".parte_*
  fi
}

if [ "$SOLO_ANALISIS" = 1 ]; then analyze; pack; say "listo"; exit 0; fi

# --- Comprobaciones ---
say "comprobaciones"
grep -q "herramientas: v2.14" $T/run_drsir.sh || die "las herramientas no son la v2.14"
[ -f $T/night_compare.py ] && $PY -I $T/night_compare.py --selftest > /dev/null 2>&1 || die "la autoprueba de night_compare falla"
[ -f $T/diag_clientes_b.py ] || die "falta diag_clientes_b.py en las herramientas"
for b in own-env-py3 drsir-ajustes; do git -C $R rev-parse -q --verify $b > /dev/null || die "no existe la rama $b"; done
git -C $R show drsir-ajustes:SDNapps_proac/own_install.py | grep -c "def link_metrics" > /dev/null || die "drsir-ajustes no tiene el parche C2"
git -C $R show drsir-ajustes:SDNapps_proac/own_install.py | grep -c "def idle_timeout" > /dev/null \
  || die "drsir-ajustes no tiene las reglas sin vencimiento: aplica y registra el parche (paso 2 del LEEME_fase6d)"
git -C $R show drsir-ajustes:SDNapps_proac/simple_monitor.py | grep -c "idle_timeout=own_install.idle_timeout(270)" > /dev/null \
  || die "simple_monitor.py de drsir-ajustes no tiene las reglas sin vencimiento (paso 2 del LEEME_fase6d)"
git -C $R show own-env-py3:SDNapps_proac/simple_monitor.py | grep -c "idle_timeout=270" > /dev/null \
  || die "own-env-py3 cambió: DRSIR original tiene que seguir con idle_timeout=270"
[ -z "$(git -C $R status --porcelain)" ] || die "el repositorio tiene cambios sin registrar (git status)"
[ -f $MODEL ] && [ "$(md5sum < $MODEL | cut -d' ' -f1)" = $MODEL_MD5 ] || die "el modelo de la IPA no está o no es el de DD94"
[ -f $TM ] || die "falta $TM"
for h in $HOURS1 $HOURS2; do [ -d $TRAFFIC/IntraTM-2005-01-02-$h-00 ] || die "falta la matriz de la hora $h"; done
charger || die "el equipo no está conectado al cargador"
libre=$(df -BG --output=avail $E | tail -1 | tr -dc 0-9)
[ "${libre:-0}" -ge 10 ] || die "hay ${libre:-?} GB libres en experiments/; la 6d ocupa unos 7 GB y pido 10"
if ls -d "$E"/2026-*_f6d_*/ "$E"/2026-*_f6da_*/ > /dev/null 2>&1; then
  die "ya hay corridas f6d en experiments/ (¿se lanzó dos veces?). Si son de un intento anterior, muévelas a otra carpeta"
fi
pgrep -f ryu-manager > /dev/null && die "hay un ryu-manager corriendo: ¿otra corrida en marcha?"
if grep -q "^Regla de T81: NO" "$VERDICT" 2>/dev/null; then
  echo "ATENCIÓN: $VERDICT dice NO, pero DD101 fijó SKIP_FIRST=1 para la IPA: la 6d va como la 6b (SKIP_FIRST=1)"
fi
echo "todo en orden: herramientas v2.14, ramas, parche C2 y reglas sin vencimiento, repositorio limpio, modelo (md5), matrices, cargador y ${libre} GB libres"
echo "ramas: own-env-py3 $(git -C $R rev-parse --short own-env-py3), drsir-ajustes $(git -C $R rev-parse --short drsir-ajustes) ($(git -C $R log -1 --format=%s drsir-ajustes | cut -c1-60))"
echo "la IPA en línea va con SKIP_FIRST=$SKIP (T81, DD101)"
if [ -n "$DEADLINE" ]; then
  echo "hora límite: HASTA=$HASTA ($(date -d @$DEADLINE '+%d/%m %H:%M')); desde ahora alcanzan $(fit) de las $TOTAL corridas"
fi

if [ "$PLAN" = 1 ]; then
  echo
  echo "Plan: la prueba de humo y $TOTAL corridas; terminarían hacia las $(eta $TOTAL) si arrancaran ahora, y el análisis toma ~${ANALYSIS_MIN} min más."
  n=0
  order | while read -r s sc h pre rep; do
    n=$((n + 1))
    x=""; [ "$pre" = f6d_ipa_B1 ] && [ "$h" = 00 ] && x="  FLOW_DUMP=$GATE_DUMP (comprobación inicial)"
    printf "%3d  %-18s %-17s B a %s×  %-11s %s%s\n" "$n" "${pre}_r${rep}_$h" "$(label $s)" "$sc" "$(branch_of $s)" "$(opts_of $s | sed "s#$HOME#~#g")" "$x"
  done
  echo "Todas con MEASURE=1 y SCENARIO=B (run_batch.sh <prefijo> <repetición> <hora>)."
  exit 0
fi

exec 9> "$E/.f6d_noche.lock"
flock -n 9 || die "ya hay una 6d corriendo"
rm -f "$STOPFILE"
sudo -n true 2>/dev/null || die "sudo pide la contraseña: corre 'sudo -v' justo antes de lanzar (paso 5 del LEEME_fase6d)"
( while true; do sudo -n true; sleep 50; done ) & KEEP=$!
trap 'kill $KEEP 2>/dev/null; git -C $R checkout -q own-env-py3 2>/dev/null' EXIT

START=$(date '+%H:%M')
say "la 6d: prueba de humo y $TOTAL corridas; terminarían hacia las $(eta $TOTAL)"

say "prueba de humo (~2 min): drsir-ajustes, IPA en línea (SKIP_FIRST=$SKIP), sin tráfico ni agente"
STOP=""
git -C $R checkout -q drsir-ajustes || die "no pude pasar a la rama drsir-ajustes"
(cd $T && SMOKE=100 REPO_BRANCH=drsir-ajustes AJUSTE_INSTALL=dir MEASURE=1 POLICY=ipa MODEL=$MODEL SKIP_FIRST=$SKIP \
   ./run_drsir.sh noche6d_humo IntraTM-2005-01-02-09-00) < /dev/null > "$E/f6d_humo.log" 2>&1
grep -h "^prueba de humo:\|PRUEBA DE HUMO\|^ERROR" "$E/f6d_humo.log"
if ! grep -q "^PRUEBA DE HUMO: OK" "$E/f6d_humo.log"; then
  STOP="la prueba de humo falló (ver experiments/f6d_humo.log)"
else
  HUMO=$(ls -d "$E"/2026-*_noche6d_humo/ 2>/dev/null | tail -1)
  if grep -q "reglas con idle_timeout=0 (no vencen" "${HUMO%/}/logs/ryu.log" 2>/dev/null; then
    echo "reglas sin vencimiento en la prueba de humo: SÍ (ryu.log: reglas con idle_timeout=0)"
  else
    STOP="las reglas sin vencimiento no están activas en la prueba de humo (ryu.log sin 'idle_timeout=0')"
  fi
fi

N=0; FAILS=0; BAD=""
run_one() {   # <sistema> <escala> <hora> <prefijo> <repetición>; devuelve 1 si la noche tiene que parar
  local s=$1 sc=$2 h=$3 pre=$4 rep=$5 br extra=""; br=$(branch_of $s)
  N=$((N + 1))
  [ -e "$STOPFILE" ] && { STOP="se pidió parar (experiments/f6d_parar)"; return 1; }
  if [ -n "$DEADLINE" ] && [ $(( $(date +%s) + RUN_S + ANALYSIS_MIN * 60 )) -gt "$DEADLINE" ]; then
    STOP="se llegó a la hora límite (HASTA=$HASTA): la corrida $N terminaría, con el análisis, después de esa hora"
    return 1
  fi
  if ! charger; then
    echo "ATENCIÓN $(date '+%H:%M'): el equipo no está conectado al cargador; espero hasta 15 min"
    local k; for k in $(seq 15); do sleep 60; charger && break; done
    charger || { STOP="15 min sin cargador"; return 1; }
    echo "el cargador volvió a las $(date '+%H:%M')"
  fi
  git -C $R checkout -q $br || { STOP="no pude pasar a la rama $br"; return 1; }
  [ "$pre" = f6d_ipa_B1 ] && [ "$h" = 00 ] && extra="FLOW_DUMP=$GATE_DUMP"
  say "[$N/$TOTAL] ${pre}_r${rep}_$h: $(label $s), B a ${sc}×, hora $h, $br${extra:+, $extra} (terminarían hacia las $(eta $((TOTAL - N + 1))))"
  if (cd $T && env REPO_BRANCH=$br MEASURE=1 SCENARIO=B SCALE=$sc REP_FROM=$rep $(opts_of $s) $extra ./run_batch.sh $pre $rep $h \
        < /dev/null > /dev/null 2>&1); then
    FAILS=0
    echo "   terminó bien ($(date '+%H:%M'))"
  else
    FAILS=$((FAILS + 1)); BAD="$BAD ${pre}_r${rep}_$h"
    echo "   ATENCIÓN: falló también al repetirse ($FAILS seguidas; ver experiments/${pre}_lote.log)"
    [ $FAILS -ge 3 ] && { STOP="3 corridas seguidas fallaron también al repetirse"; return 1; }
    [ "$pre" = f6da_sp_B1 ] && { STOP="el ancla falló también al repetirse"; return 1; }
  fi
  if [ -n "$extra" ]; then gate || return 1; fi
  return 0
}

if [ -z "$STOP" ]; then
  while read -r s sc h pre rep <&3; do
    run_one $s $sc $h $pre $rep || break
  done 3< <(order)
fi

echo
if [ -n "$STOP" ]; then
  say "LA NOCHE SE DETUVO ANTES: $STOP. Se analiza lo que hay."
else
  say "las $TOTAL corridas terminaron (desde las $START)"
fi
[ -n "$BAD" ] && echo "corridas que fallaron también al repetirse:$BAD" || echo "ninguna corrida falló dos veces"
analyze
pack
say "listo"
