#!/usr/bin/env bash
# T81: comprobación en emulación del ajuste del arranque (SKIP_FIRST=1), 27 de noviembre de 2026.
# La voraz en línea y la IPA en línea a las 11, 17 y 21, en B a 2× y con medición, como en la noche de carga alta:
# 6 corridas y una prueba de humo, ~50 min. Lo esperado y la regla para decidir si la 6b va con el ajuste están en
# LEEME_T81.md, escritos antes de correr. Al final imprime el veredicto de esa regla.
#
# Uso (LEEME_T81.md), dos líneas:
#   sudo -v
#   nohup bash ~/Descargas/paquete_T81/f6c_lote.sh > ~/masters/drsir/experiments/f6c_lote.log 2>&1 < /dev/null &
# PLAN=1 bash f6c_lote.sh           solo comprueba y muestra el orden.
# SOLO_ANALISIS=1 bash f6c_lote.sh  solo analiza y empaqueta las corridas f6c que ya existen.
set -uo pipefail
export LC_NUMERIC=C

PY=~/miniforge3/envs/drsir-rl/bin/python
T=~/masters/drsir/tools
E=~/masters/drsir/experiments
R=~/masters/drsir/repo
TM=~/masters/drsir/data/geant23_tm/geant23_tm_from_iperf3.csv
MODEL=~/masters/drsir/flowsim/runs/n07/adv_r1_s1/model_ep2.npz
MODEL_MD5=6e25908aa0e4087c31196edb3e5439c4
ORDER="on:11 ipa:11 ipa:17 on:17 on:21 ipa:21"
PSU="${PSU:-/sys/class/power_supply/A*/online}"
OUT="$E/f6c_analisis"
TAR="${TAR:-$HOME/Descargas/f6c_resultados.tar.gz}"
PLAN="${PLAN:-0}"
SOLO_ANALISIS="${SOLO_ANALISIS:-0}"

die() { echo "ERROR: $*"; exit 1; }
say() { echo "== $(date '+%H:%M') $*"; }
charger() { [ "$(cat $PSU 2>/dev/null | head -1)" = 1 ]; }

if [ "$PLAN" != 1 ] && [ "$SOLO_ANALISIS" != 1 ] && [ -z "${DRSIR_INHIBITED:-}" ]; then
  exec env DRSIR_INHIBITED=1 systemd-inhibit --what=sleep:idle --who=drsir --why="T81" bash "$0" "$@"
fi
export DRSIR_INHIBITED=1
trap '' HUP

analyze() {
  cd "$T" || return
  local runs r
  runs=$(ls -d "$E"/2026-*_f6c_*/ 2>/dev/null)
  mkdir -p "$OUT"
  if [ -n "$runs" ]; then
    say "análisis (~5 min)"
    git -C $R checkout -q drsir-ajustes 2>/dev/null
    $PY -I analyze_batch.py --analyze analyze_run.py --sdn $R/SDNapps_proac --tm $TM --out "$OUT" $runs \
      > "$OUT/analyze_batch.log" 2>&1 || echo "ATENCIÓN: analyze_batch terminó con error (ver f6c_analisis/analyze_batch.log)"
    [ -f "$OUT/report.txt" ] && sed -n '1,/^$/p' "$OUT/report.txt"
    for r in $runs; do
      [ -d "$r/measure" ] && { $PY -I measure_check.py "$r" --tm $TM > /dev/null 2>&1 || echo "measure_check falló en $r"; }
      [ -d "$r/online" ] && { $PY -I loop_check.py "$r" --tm $TM > /dev/null 2>&1 || echo "loop_check falló en $r"; }
    done
    [ -f "$OUT/per_run.csv" ] && $PY -I night_compare.py --per-run "$OUT/per_run.csv" --out "$OUT" --sdn $R/SDNapps_proac $runs \
      2> "$OUT/night_compare.err" | sed -n '/^== Por hora/,/^== Prueba de signo/p' | grep -v "^== Prueba de signo"
    say "la regla de T81 (LEEME_T81.md)"
    $PY -I - "$E" "$OUT" <<'EOF' | tee "$OUT/veredicto.txt"
import csv, glob, json, os, re, sys
E, OUT = sys.argv[1:3]
night = {("on", "11"): 0.679, ("ipa", "11"): 0.679, ("on", "17"): 0.661, ("ipa", "17"): 0.661}   # V90
pr = {r["run"]: r for r in csv.DictReader(open(os.path.join(OUT, "per_run.csv")))} if os.path.exists(os.path.join(OUT, "per_run.csv")) else {}
nc = {r["run"]: r for r in csv.DictReader(open(os.path.join(OUT, "noche_por_corrida.csv")))} if os.path.exists(os.path.join(OUT, "noche_por_corrida.csv")) else {}
ok_all, seen = True, set()
for run in sorted(glob.glob(os.path.join(E, "2026-*_f6c_*"))):
    name = os.path.basename(run)
    m = re.search(r"_f6c_(on|ipa)_B2_r\d_(\d\d)(_re)?$", name)
    if not m:
        continue
    s, h = m.group(1), m.group(2)
    try:
        rows = list(csv.DictReader(open(os.path.join(run, "online", "cycles.csv"))))
        dec = [json.load(open(f)) for f in sorted(glob.glob(os.path.join(run, "online", "decisions", "*.json")))]
    except OSError:
        print("%s: sin datos del lazo (¿falló?)" % name)
        continue
    first = next((d["ciclo"] for d in dec if d.get("medidos")), None)
    skipped = [d["ciclo"] for d in dec if "ventana" in d]
    ch = [(int(r["ciclo"]), int(r["pares_distintos"])) for r in rows if r["cambia"] == "1"]
    late = max([n for c, n in ch if c >= 3] or [0])
    u = float(nc[name]["u_med"]) if name in nc and nc[name]["u_med"] else None
    over = int(nc[name]["rounds_over"]) if name in nc and nc[name]["rounds_over"] else None
    lc = open(os.path.join(run, "online", "loop_check.txt")).read() if os.path.exists(os.path.join(run, "online", "loop_check.txt")) else ""
    p3 = "parte 3 (≥ 95 %): SÍ" in lc
    health = pr.get(name, {}).get("health", "?")
    c1 = skipped == [first] and all(c > first for c, _ in ch)
    c2 = late <= 5
    lim = 0.50 if h == "21" else night[(s, h)] + 0.005
    c3 = u is not None and u <= lim
    c4 = p3
    c5 = health.startswith("OK") and over == 0
    ok = c1 and c2 and c3 and c4 and c5
    ok_all &= ok
    seen.add((s, h))
    print("%-34s %s | (1) sin decidir %s, cambios %s: %s | (2) peor desde el ciclo 3 %d: %s | (3) uso %s ≤ %.3f: %s | "
          "(4) parte 3: %s | (5) salud %s, rondas > 1: %s: %s" % (
              name[16:], "SÍ" if ok else "NO", skipped, " ".join("c%d(%dp)" % x for x in ch) or "ninguno",
              "SÍ" if c1 else "NO", late, "SÍ" if c2 else "NO", "%.3f" % u if u is not None else "?", lim,
              "SÍ" if c3 else "NO", "SÍ" if c4 else "NO", health[:24], over, "SÍ" if c5 else "NO"))
missing = 6 - len(seen)
print("Regla de T81: %s%s" % ("SÍ: la 6b va con SKIP_FIRST=1" if ok_all and not missing else "NO: la 6b va sin el ajuste",
                              "" if not missing else " (faltan %d corridas)" % missing))
EOF
  else
    say "no hay corridas f6c para analizar"
  fi
  say "paquete para el chat"
  cp "$E"/f6c_*_lote.log "$OUT"/ 2>/dev/null
  [ -f "$E/f6c_humo.log" ] && cp "$E/f6c_humo.log" "$OUT/"
  [ -f "$E/f6c_lote.log" ] && cp "$E/f6c_lote.log" "$OUT/lote.log"
  (cd "$E" && tar czf "$TAR" --exclude='*/mininet' --exclude='*/history/paths_metrics' --exclude='*/measure/counters.csv' \
      --exclude='*/paths_metrics.json' f6c_analisis $(ls -d 2026-*_f6c_*/ 2026-*_t81_humo/ 2>/dev/null)) || echo "ATENCIÓN: tar terminó con error"
  ls -lh "$TAR"
}

if [ "$SOLO_ANALISIS" = 1 ]; then analyze; say "listo"; exit 0; fi

say "comprobaciones"
grep -q "herramientas: v2.13" $T/run_drsir.sh || die "las herramientas no son la v2.13 (paso 2 del LEEME_T81)"
git -C $R rev-parse -q --verify drsir-ajustes > /dev/null || die "no existe la rama drsir-ajustes"
git -C $R show drsir-ajustes:SDNapps_proac/own_install.py | grep -q "def link_metrics" || die "drsir-ajustes no tiene el parche C2"
[ -z "$(git -C $R status --porcelain)" ] || die "el repositorio tiene cambios sin registrar (git status)"
[ -f $MODEL ] && [ "$(md5sum < $MODEL | cut -d' ' -f1)" = $MODEL_MD5 ] || die "el modelo de la IPA no está o no es el de DD94"
for h in 11 17 21; do [ -d ~/masters/originals/ryu_vm_assets/scriptsTraffic/IntraTM-2005-01-02-$h-00 ] || die "falta la matriz de la hora $h"; done
charger || die "el equipo no está conectado al cargador"
libre=$(df -BG --output=avail $E | tail -1 | tr -dc 0-9)
[ "${libre:-0}" -ge 2 ] || die "hay ${libre:-?} GB libres; pido 2"
ls -d "$E"/2026-*_f6c_*/ > /dev/null 2>&1 && die "ya hay corridas f6c en experiments/; si son de un intento anterior, muévelas"
pgrep -f ryu-manager > /dev/null && die "hay un ryu-manager corriendo: ¿otra corrida en marcha?"
echo "todo en orden: herramientas v2.13, drsir-ajustes $(git -C $R rev-parse --short drsir-ajustes) con C2, repositorio limpio, modelo, matrices, cargador y ${libre} GB libres"

if [ "$PLAN" = 1 ]; then
  n=0
  for x in $ORDER; do n=$((n + 1)); echo "  $n  f6c_${x%%:*}_B2_r1_${x##*:}  SKIP_FIRST=1 POLICY=$([ "${x%%:*}" = on ] && echo online || echo "ipa MODEL=…/model_ep2.npz") AJUSTE_INSTALL=dir"; done
  echo "Todas en drsir-ajustes con MEASURE=1 SCENARIO=B SCALE=2; terminarían hacia las $(date -d '+50 min' '+%H:%M') si arrancaran ahora."
  exit 0
fi

sudo -n true 2>/dev/null || die "sudo pide la contraseña: corre 'sudo -v' justo antes de lanzar"
( while true; do sudo -n true; sleep 50; done ) & KEEP=$!
trap 'kill $KEEP 2>/dev/null; git -C $R checkout -q own-env-py3 2>/dev/null' EXIT
git -C $R checkout -q drsir-ajustes || die "no pude pasar a drsir-ajustes"

say "prueba de humo (~2 min): drsir-ajustes, voraz en línea con SKIP_FIRST=1, sin tráfico ni agente"
(cd $T && SMOKE=100 REPO_BRANCH=drsir-ajustes AJUSTE_INSTALL=dir MEASURE=1 POLICY=online SKIP_FIRST=1 ./run_drsir.sh t81_humo \
   IntraTM-2005-01-02-11-00) < /dev/null > "$E/f6c_humo.log" 2>&1
grep -h "^prueba de humo:\|PRUEBA DE HUMO\|^ERROR" "$E/f6c_humo.log"
if grep -q "^PRUEBA DE HUMO: OK" "$E/f6c_humo.log"; then
  n=0
  for x in $ORDER; do
    s=${x%%:*}; h=${x##*:}; n=$((n + 1))
    charger || { echo "ATENCIÓN: sin cargador; se detiene"; break; }
    say "[$n/6] f6c_${s}_B2_r1_$h"
    if (cd $T && env REPO_BRANCH=drsir-ajustes AJUSTE_INSTALL=dir MEASURE=1 SCENARIO=B SCALE=2 SKIP_FIRST=1 \
          POLICY=$([ "$s" = on ] && echo online || echo ipa) $([ "$s" = ipa ] && echo "MODEL=$MODEL") \
          ./run_batch.sh f6c_${s}_B2 1 $h < /dev/null > /dev/null 2>&1); then
      echo "   terminó bien ($(date '+%H:%M'))"
    else
      echo "   ATENCIÓN: falló también al repetirse (ver experiments/f6c_${s}_B2_lote.log)"
    fi
  done
else
  echo "LA PRUEBA DE HUMO FALLÓ (ver experiments/f6c_humo.log): no se corre nada"
fi
analyze
say "listo"
