#!/usr/bin/env bash
# Fase 6e (T88, DD105): A con carga alta, el último experimento.
# El escenario A (el tráfico del artículo: cada 6 s arranca un origen y sus flujos duran 30 s) a 3,5×. Es la escala en
# que el camino más corto pasa de la capacidad en el simulador en 6 horas, como en B a 2× (la misma regla).
# Las 12 horas son las de B a 2×: en el simulador, son las 12 en que el camino más corto queda más cargado en A a 3,5×
# (DD78). Van en ese orden, de la más cargada a la menos.
# Tres sistemas, los tres en cada hora, en orden rotado: la IPA en línea, la voraz en línea y DRSIR original. Antes,
# la prueba de humo y el ancla de siempre (el camino más corto a las 09, B a 1×). 37 corridas, unas 5 h con el
# análisis.
# La regla de A (DD105) se fijó antes de correr y está en a_compare.py: ventana de 20 a 135 s; uso máximo ponderado
# por el tiempo en vigor de cada enrutamiento (la convención de DD100, al lado); congestión con las fotos de la misma
# ventana. night_compare.py (ventana de B) se corre también, solo como referencia.
# Una comprobación al empezar: la primera corrida de A que termina bien tiene que mostrar en run_info.txt el tráfico de
# A multiplicado por 3,5. Si no, la noche se detiene.
# Lo esperado está en LEEME_fase6e.md, escrito antes de correr (simulador: sim_A_replay.py).
# Se detiene sola, y analiza y empaqueta lo que haya, si la prueba de humo falla o no muestra las reglas sin vencimiento,
# si falla la comprobación del tráfico, si fallan 3 corridas seguidas (también al repetirse), si el ancla falla dos
# veces, si el cargador falta más de 15 min, si aparece experiments/f6e_parar o si se llega a HASTA.
#
# Uso (LEEME_fase6e.md), dos líneas:
#   sudo -v
#   HASTA=08:00 nohup bash ~/Descargas/paquete_fase6e/f6e_noche.sh > ~/masters/drsir/experiments/f6e_noche.log 2>&1 < /dev/null &
# HASTA=hh:mm (opcional): no empieza una corrida que, con el análisis (~15 min), terminaría después de esa hora.
# PLAN=1 bash f6e_noche.sh           solo comprueba y muestra el orden; no corre nada ni pide sudo.
# SOLO_ANALISIS=1 bash f6e_noche.sh  solo analiza y empaqueta las corridas f6e que ya existen.
set -uo pipefail
export LC_NUMERIC=C

HERE="$(cd "$(dirname "$0")" && pwd)"
PY=~/miniforge3/envs/drsir-rl/bin/python
T=~/masters/drsir/tools
E=~/masters/drsir/experiments
R=~/masters/drsir/repo
TM=~/masters/drsir/data/geant23_tm/geant23_tm_from_iperf3.csv
TRAFFIC=~/masters/originals/ryu_vm_assets/scriptsTraffic
MODEL=~/masters/drsir/flowsim/runs/n07/adv_r1_s1/model_ep2.npz
MODEL_MD5=6e25908aa0e4087c31196edb3e5439c4
ACOMP="$HERE/a_compare.py"
SKIP=1                      # T81 (DD101): la IPA y la voraz en línea van con SKIP_FIRST=1
SCALE_A=3.5
HOURS="13 12 11 09 10 17 08 07 15 19 05 21"   # las de B a 2×, de la más cargada a la menos para el camino más corto
ANCHOR_H=09
TOTAL=37                    # 1 ancla + 12 × 3
MIN_RUN=7.5                 # minutos de una corrida a la siguiente, con la pausa (la 6d: 7,5)
RUN_S=450                   # lo mismo, en segundos
ANALYSIS_MIN=15             # el análisis y el paquete
PSU="${PSU:-/sys/class/power_supply/A*/online}"
OUT="$E/f6e_analisis"
TAR="${TAR:-$HOME/Descargas/f6e_resultados.tar.gz}"
STOPFILE="$E/f6e_parar"
HASTA="${HASTA:-}"
PLAN="${PLAN:-0}"
SOLO_ANALISIS="${SOLO_ANALISIS:-0}"

die() { echo "ERROR: $*"; exit 1; }
say() { echo "== $(date '+%H:%M') $*"; }
label() { case $1 in sp) echo "camino más corto";; dr) echo "DRSIR original";; ipa) echo "IPA en línea";; on) echo "voraz en línea";; esac; }
branch_of() { case $1 in sp|dr) echo own-env-py3;; *) echo drsir-ajustes;; esac; }
opts_of() {
  case $1 in
    sp)  echo "POLICY=shortest" ;;
    dr)  echo "POLICY=drsir" ;;
    on)  echo "POLICY=online AJUSTE_INSTALL=dir SKIP_FIRST=$SKIP" ;;
    ipa) echo "POLICY=ipa AJUSTE_INSTALL=dir MODEL=$MODEL SKIP_FIRST=$SKIP" ;;
  esac
}
charger() { [ "$(cat $PSU 2>/dev/null | head -1)" = 1 ]; }
eta() { date -d "+$(awk -v n="$1" -v m="$MIN_RUN" 'BEGIN{printf "%d", n * m + 0.5}') min" '+%H:%M'; }

# El orden: "<sistema> <escenario> <escala> <hora> <prefijo> <repetición>" por línea.
# Los tres sistemas en cada hora, con las 6 permutaciones en rueda (cada una dos veces en las 12 horas).
order() {
  echo "sp B 1 $ANCHOR_H f6ea_sp_B1 1"
  local perms=("ipa on dr" "dr ipa on" "on dr ipa" "ipa dr on" "on ipa dr" "dr on ipa") i=0 h s
  for h in $HOURS; do
    for s in ${perms[$((i % 6))]}; do echo "$s A $SCALE_A $h f6e_${s}_A35 1"; done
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
  exec env DRSIR_INHIBITED=1 systemd-inhibit --what=sleep:idle --who=drsir --why="noche 6e" bash "$0" "$@"
fi
export DRSIR_INHIBITED=1
trap '' HUP

# --- La comprobación del tráfico, sobre la primera corrida de A que termina bien ---
traffic_check() {   # <nombre de la corrida>; devuelve 1 si la noche tiene que parar
  local r line before after
  r=$(ls -d "$E"/2026-*_"$1"/ "$E"/2026-*_"$1"_re/ 2>/dev/null | tail -1); r=${r%/}
  line=$(grep -h "^prepare_traffic: .*escenario A, escala 3.5:" "$r/run_info.txt" 2>/dev/null | head -1)
  if [ -z "$line" ]; then
    echo "   comprobación del tráfico: NO: run_info.txt de $(basename "${r:-$1}") no dice 'escenario A, escala 3.5'"
    STOP="la primera corrida de A no tiene el tráfico de A a 3,5×"; return 1
  fi
  before=$(echo "$line" | sed -n 's/.*pedido \([0-9.]*\) -> \([0-9.]*\) Mbit\/s.*/\1/p')
  after=$(echo "$line" | sed -n 's/.*pedido \([0-9.]*\) -> \([0-9.]*\) Mbit\/s.*/\2/p')
  if awk -v a="$before" -v b="$after" 'BEGIN{exit !(a > 10 && b / a > 3.48 && b / a < 3.52)}'; then
    echo "   comprobación del tráfico: SÍ (${line#prepare_traffic: })"
    return 0
  fi
  echo "   comprobación del tráfico: NO (${line#prepare_traffic: })"
  STOP="el tráfico de la primera corrida de A no es 3,5 veces el original"; return 1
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
    out="$out, demora $(sed -n 's/.*total \([0-9.]*\) \/ \([0-9.]*\)$/\1 s/p' "$l")"
  fi
  echo "$out"
}

analyze() {
  cd "$T" || return
  local runs anc r
  runs=$(ls -d "$E"/2026-*_f6e_*_A35_*/ 2>/dev/null)
  anc=$(ls -d "$E"/2026-*_f6ea_*/ 2>/dev/null | tail -1)
  mkdir -p "$OUT/A" "$OUT/A_ventana_B"
  if [ -z "$runs$anc" ]; then say "no hay corridas de la 6e para analizar"; return; fi
  git -C $R checkout -q drsir-ajustes 2>/dev/null
  say "análisis: analyze_batch ($(echo $runs $anc | wc -w) carpetas; ~5 min)"
  $PY -I analyze_batch.py --analyze analyze_run.py --sdn $R/SDNapps_proac --tm $TM --out "$OUT" $runs $anc \
    > "$OUT/analyze_batch.log" 2>&1 || echo "ATENCIÓN: analyze_batch terminó con error (ver f6e_analisis/analyze_batch.log)"
  [ -f "$OUT/report.txt" ] && sed -n '1,/^$/p' "$OUT/report.txt"
  say "measure_check y loop_check"
  for r in $runs $anc; do
    [ -d "$r/measure" ] || continue
    $PY -I measure_check.py "$r" --tm $TM > /dev/null 2>&1 || echo "measure_check falló en $r"
  done
  for r in $(ls -d "$E"/2026-*_f6e_ipa_*/ "$E"/2026-*_f6e_on_*/ 2>/dev/null); do
    [ -d "$r/online" ] || continue
    $PY -I loop_check.py "$r" --tm $TM > /dev/null 2>&1 || echo "loop_check falló en $r"
  done
  for r in $runs $anc; do check_line "$r"; done | tee "$OUT/comprobaciones.txt"
  if [ -f "$OUT/per_run.csv" ] && [ -n "$runs" ]; then
    say "comparación con la regla de A (a_compare.py, DD105)"
    $PY -I "$ACOMP" --tools "$T" --per-run "$OUT/per_run.csv" --out "$OUT/A" --sdn $R/SDNapps_proac \
      --title "6e, A a 3,5× (la regla de A, DD105)" ${anc:+--anchor ${anc%/}} $runs 2> "$OUT/A/a_compare.err" \
      || echo "ATENCIÓN: a_compare terminó con error (ver f6e_analisis/A/a_compare.err)"
    cp "$ACOMP" "$HERE/esperado_A35_simulador.csv" "$OUT/A/" 2>/dev/null   # la regla y lo esperado, junto al resultado
    say "referencia: night_compare con la ventana de B (20 a 270 s), no decide"
    $PY -I night_compare.py --title "6e, A a 3,5×, con la ventana de B (solo referencia)" --per-run "$OUT/per_run.csv" \
      --out "$OUT/A_ventana_B" --sdn $R/SDNapps_proac $runs > "$OUT/A_ventana_B/salida.txt" 2> "$OUT/A_ventana_B/night_compare.err" \
      || echo "ATENCIÓN: night_compare (ventana de B) terminó con error"
  else
    echo "ATENCIÓN: sin per_run.csv o sin corridas de A no hay comparación"
  fi
  say "clientes de iperf3 (diag_clientes_b.py)"
  [ -n "$runs" ] && $PY -I diag_clientes_b.py "$E" 'f6e_*_A35_*' > "$OUT/diag_clientes_A.txt" 2>&1
  [ -n "$anc" ] && $PY -I diag_clientes_b.py "$E" 'f6ea_*' > "$OUT/diag_clientes_ancla.txt" 2>&1
  for f in "$OUT"/diag_clientes_*.txt; do
    [ -f "$f" ] && echo "$(basename "$f" .txt): $(grep -h '^Totales' "$f")"
  done
  say "duración de cada corrida (con la pausa de 30 s y la repetición, si la hubo)"
  $PY -I - "$E" <<'EOF' | tee "$OUT/duraciones.txt"
import datetime as dt, glob, os, re, statistics as st, sys
E = sys.argv[1]
for f in sorted(glob.glob(os.path.join(E, "f6e*_lote.log"))):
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
  cp "$E"/f6e*_lote.log "$OUT"/ 2>/dev/null
  cp "$E"/f6e*_fallos.txt "$OUT"/ 2>/dev/null
  [ -f "$E/f6e_humo.log" ] && cp "$E/f6e_humo.log" "$OUT/"
  [ -f "$E/f6e_noche.log" ] && cp "$E/f6e_noche.log" "$OUT/noche.log"
  (cd "$E" && tar czf "$TAR" --exclude='*/mininet' --exclude='*/history/paths_metrics' --exclude='*/measure/counters.csv' \
      --exclude='*/paths_metrics.json' f6e_analisis $(ls -d 2026-*_f6e_*/ 2026-*_f6ea_*/ 2026-*_noche6e_humo/ 2>/dev/null)) \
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
[ -f "$ACOMP" ] || die "falta a_compare.py junto a este script"
grep -c 'escenario %s, escala %g' $T/prepare_traffic.py > /dev/null || die "prepare_traffic.py no es el de la v2.14"
for b in own-env-py3 drsir-ajustes; do git -C $R rev-parse -q --verify $b > /dev/null || die "no existe la rama $b"; done
git -C $R show drsir-ajustes:SDNapps_proac/own_install.py | grep -c "def link_metrics" > /dev/null || die "drsir-ajustes no tiene el parche C2"
git -C $R show drsir-ajustes:SDNapps_proac/own_install.py | grep -c "def idle_timeout" > /dev/null \
  || die "drsir-ajustes no tiene las reglas sin vencimiento (d6f8c0a)"
git -C $R show own-env-py3:SDNapps_proac/simple_monitor.py | grep -c "idle_timeout=270" > /dev/null \
  || die "own-env-py3 cambió: DRSIR original tiene que seguir con idle_timeout=270"
[ -z "$(git -C $R status --porcelain)" ] || die "el repositorio tiene cambios sin registrar (git status)"
[ -f $MODEL ] && [ "$(md5sum < $MODEL | cut -d' ' -f1)" = $MODEL_MD5 ] || die "el modelo de la IPA no está o no es el de DD94"
[ -f $TM ] || die "falta $TM"
for h in $HOURS $ANCHOR_H; do [ -d $TRAFFIC/IntraTM-2005-01-02-$h-00 ] || die "falta la matriz de la hora $h"; done
charger || die "el equipo no está conectado al cargador"
libre=$(df -BG --output=avail $E | tail -1 | tr -dc 0-9)
[ "${libre:-0}" -ge 10 ] || die "hay ${libre:-?} GB libres en experiments/; la 6e ocupa unos 5 GB y pido 10"
if ls -d "$E"/2026-*_f6e_*/ > /dev/null 2>&1 || ls -d "$E"/2026-*_f6ea_*/ > /dev/null 2>&1; then
  die "ya hay corridas f6e en experiments/ (¿se lanzó dos veces?). Si son de un intento anterior, muévelas a otra carpeta"
fi
pgrep -f ryu-manager > /dev/null && die "hay un ryu-manager corriendo: ¿otra corrida en marcha?"
echo "todo en orden: herramientas v2.14, a_compare.py, ramas, parche C2 y reglas sin vencimiento, repositorio limpio, modelo (md5), matrices, cargador y ${libre} GB libres"
echo "ramas: own-env-py3 $(git -C $R rev-parse --short own-env-py3), drsir-ajustes $(git -C $R rev-parse --short drsir-ajustes) ($(git -C $R log -1 --format=%s drsir-ajustes | cut -c1-60))"
echo "A a ${SCALE_A/./,}×, 12 horas ($HOURS), tres sistemas; la IPA y la voraz en línea con SKIP_FIRST=$SKIP (T81, DD101)"
if [ -n "$DEADLINE" ]; then
  echo "hora límite: HASTA=$HASTA ($(date -d @$DEADLINE '+%d/%m %H:%M')); desde ahora alcanzan $(fit) de las $TOTAL corridas"
fi

if [ "$PLAN" = 1 ]; then
  echo
  echo "Plan: la prueba de humo y $TOTAL corridas; terminarían hacia las $(eta $TOTAL) si arrancaran ahora, y el análisis toma ~${ANALYSIS_MIN} min más."
  n=0
  order | while read -r s sc x h pre rep; do
    n=$((n + 1))
    printf "%3d  %-18s %-17s %s a %s×  %-11s %s\n" "$n" "${pre}_r${rep}_$h" "$(label $s)" "$sc" "${x/./,}" "$(branch_of $s)" "$(opts_of $s | sed "s#$HOME#~#g")"
  done
  echo "Todas con MEASURE=1 (run_batch.sh <prefijo> <repetición> <hora>)."
  exit 0
fi

exec 9> "$E/.f6e_noche.lock"
flock -n 9 || die "ya hay una 6e corriendo"
rm -f "$STOPFILE"
sudo -n true 2>/dev/null || die "sudo pide la contraseña: corre 'sudo -v' justo antes de lanzar (paso 5 del LEEME_fase6e)"
( while true; do sudo -n true; sleep 50; done ) & KEEP=$!
trap 'kill $KEEP 2>/dev/null; git -C $R checkout -q own-env-py3 2>/dev/null' EXIT

START=$(date '+%H:%M')
say "la 6e: prueba de humo y $TOTAL corridas; terminarían hacia las $(eta $TOTAL)"

say "prueba de humo (~2 min): drsir-ajustes, IPA en línea (SKIP_FIRST=$SKIP), sin tráfico ni agente"
STOP=""
git -C $R checkout -q drsir-ajustes || die "no pude pasar a la rama drsir-ajustes"
(cd $T && SMOKE=100 REPO_BRANCH=drsir-ajustes AJUSTE_INSTALL=dir MEASURE=1 POLICY=ipa MODEL=$MODEL SKIP_FIRST=$SKIP \
   ./run_drsir.sh noche6e_humo IntraTM-2005-01-02-09-00) < /dev/null > "$E/f6e_humo.log" 2>&1
grep -h "^prueba de humo:\|PRUEBA DE HUMO\|^ERROR" "$E/f6e_humo.log"
if ! grep -q "^PRUEBA DE HUMO: OK" "$E/f6e_humo.log"; then
  STOP="la prueba de humo falló (ver experiments/f6e_humo.log)"
else
  HUMO=$(ls -d "$E"/2026-*_noche6e_humo/ 2>/dev/null | tail -1)
  if grep -q "reglas con idle_timeout=0 (no vencen" "${HUMO%/}/logs/ryu.log" 2>/dev/null; then
    echo "reglas sin vencimiento en la prueba de humo: SÍ (ryu.log: reglas con idle_timeout=0)"
  else
    STOP="las reglas sin vencimiento no están activas en la prueba de humo (ryu.log sin 'idle_timeout=0')"
  fi
fi

N=0; FAILS=0; BAD=""; CHECKED=0
run_one() {   # <sistema> <escenario> <escala> <hora> <prefijo> <repetición>; devuelve 1 si la noche tiene que parar
  local s=$1 sc=$2 x=$3 h=$4 pre=$5 rep=$6 br; br=$(branch_of $s)
  N=$((N + 1))
  [ -e "$STOPFILE" ] && { STOP="se pidió parar (experiments/f6e_parar)"; return 1; }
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
  say "[$N/$TOTAL] ${pre}_r${rep}_$h: $(label $s), $sc a ${x/./,}×, hora $h, $br (terminarían hacia las $(eta $((TOTAL - N + 1))))"
  if (cd $T && env REPO_BRANCH=$br MEASURE=1 SCENARIO=$sc SCALE=$x REP_FROM=$rep $(opts_of $s) ./run_batch.sh $pre $rep $h \
        < /dev/null > /dev/null 2>&1); then
    FAILS=0
    echo "   terminó bien ($(date '+%H:%M'))"
  else
    FAILS=$((FAILS + 1)); BAD="$BAD ${pre}_r${rep}_$h"
    echo "   ATENCIÓN: falló también al repetirse ($FAILS seguidas; ver experiments/${pre}_lote.log)"
    [ $FAILS -ge 3 ] && { STOP="3 corridas seguidas fallaron también al repetirse"; return 1; }
    [ "$pre" = f6ea_sp_B1 ] && { STOP="el ancla falló también al repetirse"; return 1; }
  fi
  if [ "$sc" = A ] && [ "$CHECKED" = 0 ] && [ $FAILS = 0 ]; then   # si falló dos veces, se mira la siguiente
    CHECKED=1
    traffic_check "${pre}_r${rep}_$h" || return 1
  fi
  return 0
}

if [ -z "$STOP" ]; then
  while read -r s sc x h pre rep <&3; do
    run_one $s $sc $x $h $pre $rep || break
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
