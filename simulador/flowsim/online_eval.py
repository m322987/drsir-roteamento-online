"""Conjuntos de evaluación, puntaje de validación y compuerta C del sistema en línea (flowsim 0.7, 24 nov 2026).

Lo usan train_online.py (validación durante el entrenamiento) y compare_online.py (selección, compuerta C con el
evaluador en NumPy y la prueba, una sola vez). Solo NumPy y biblioteca estándar.

Lo decidido (Decisiones v15):
- Validación, el 9 de enero (DD57, DD79): "misma", las 24 matrices en punto; "15min", los 23 pares cuyo objetivo
  está en punto y cuya matriz anterior es del mismo día; "A" y "pico", a_per_matrix pares por matriz en punto, cada
  tipo con su propia semilla fija (los pares A son los mismos que en la 0.6).
- Prueba, el 2 de enero (las 16 horas de Daniela): lo que llega es la matriz de Daniela de cada hora (lo que se
  emula); en "15min", lo medido es el archivo público de 15 minutos antes (V59: el público de cada hora de Daniela
  es el de hora + 12).
- Puntaje de validación (DD70 y DD90): la media, sobre los grupos de tipo y escala, de ΣJ(DQN) / ΣJ(regla base),
  con J = costo verdadero + castigo × saltos de más y la regla base = la voraz en línea con lo no medido por
  capacidad. Cada grupo pesa igual y, dentro del grupo, cada intervalo pesa según su J (en la 0.6 era la media de
  los cocientes por intervalo, que dejaba mandar a los intervalos casi vacíos). Menor es mejor; 1,000 = la base.
- Compuerta C (DD84), a la escala de carga alta, por tipo de par.
"""
import datetime as dt
import random
import statistics as st

from .online import INSTALL_DELAY, PAIR_TYPES, STEP, OnlineAssignEnv, pair_A, pair_pico, run_pair
from .traffic import load_demands, public_name

HOURS16 = ["00", "01", "03", "05", "07", "08", "09", "10", "11", "12", "13", "15", "17", "19", "21", "23"]
VAL_SEED, TEST_SEED = 20050109, 20050102   # los mismos conjuntos para todas las corridas
FMT = "IntraTM-%Y-%m-%d-%H-%M"
GATE_RATIO = 1.01
GATE_TYPES = ("misma", "15min", "A")   # los tipos de DD84; "pico" se reporta y no decide (DD90)


def build_sets(times, load, day, seed, a_per_matrix, daniela=None, smoke=False, a_delay=INSTALL_DELAY,
               with_hist=False):
    """{tipo: [(id, medido, verdadero)]} de un día. times: {datetime: archivo}; load(t) -> matriz pública.
    Con daniela (la tabla de Daniela), el conjunto de prueba. smoke: solo las dos primeras horas. a_delay: la demora
    entre medir e instalar de los pares A (DD91). with_hist (0.7): cada elemento es (id, medido, verdadero, historia),
    con la historia de las ventanas anteriores en A y None (tráfico estable) en los demás tipos."""
    rng = random.Random(seed)
    rng_pico = random.Random(seed + 1)
    out = {k: [] for k in PAIR_TYPES}
    if daniela is None:
        hours = [t for t in sorted(times) if t.strftime("%Y-%m-%d") == day and t.minute == 0]
        mats = [(t.strftime("%H"), load(t)) for t in hours]
        objs = {t.strftime("%H"): t for t in hours}
    else:
        mats = [(h, load_demands(daniela, "IntraTM-%s-%s-00" % (day, h))) for h in HOURS16]
        objs = {h: dt.datetime.strptime(public_name("IntraTM-%s-%s-00" % (day, h)), FMT) for h in HOURS16}
    if smoke:
        mats = mats[:2]
    for h, m in mats:
        if not m:
            raise ValueError("matriz vacía: %s %s" % (day, h))
        out["misma"].append((h, m, m) + ((None,) if with_hist else ()))
        for j in range(a_per_matrix):
            p = pair_A(m, rng, delay=a_delay, with_hist=with_hist)
            if p is not None:
                out["A"].append(("%s.%d" % (h, j), p[0], p[1]) + ((p[3],) if with_hist else ()))
        for j in range(a_per_matrix):
            pm, pt = pair_pico(m, rng_pico)
            out["pico"].append(("%s.%d" % (h, j), pm, pt) + ((None,) if with_hist else ()))
    md = dict(mats)
    for h, _ in mats:
        t = objs[h]
        prev = t - STEP
        if prev not in times:
            continue
        if daniela is None and prev.strftime("%Y-%m-%d") != day:   # validación: los dos del mismo día
            continue
        out["15min"].append((h, load(prev), md[h] if daniela is not None else load(t)) + ((None,) if with_hist else ()))
    return out


def eval_set(net, sets, scales, pol, lam, oracle=False, background="capacity", **envkw):
    """{(tipo, id, escala): resumen de run_pair}. oracle=True: lo medido es lo verdadero (la voraz-oráculo, o una
    ruta estática aplicada a todos los pares que llegan). background, envkw (control_frac, reward_norm): ver
    OnlineAssignEnv; la DQN se evalúa con las mismas opciones con que se entrenó."""
    res = {}
    for sc in scales:
        env = OnlineAssignEnv(net, scale=sc, hop_penalty=lam, background=background, **envkw)
        for typ, items in sets.items():
            for item in items:
                iid, m, t = item[:3]
                hist = item[3] if len(item) > 3 and not oracle else None
                r = run_pair(env, pol, t if oracle else m, t, hist)
                if r is not None:
                    res[(typ, iid, sc)] = r
    return res


def score(cur, ref):
    """Puntaje de validación (DD90): media, sobre los grupos (tipo, escala), de ΣJ(cur) / ΣJ(ref)."""
    if set(cur) != set(ref):
        raise ValueError("los resultados no tienen los mismos intervalos que la referencia")
    return score_from_J({k: cur[k]["J"] for k in cur}, {k: ref[k]["J"] for k in ref})


def score_from_J(cur, ref):
    """La misma regla con {(tipo, id, escala): J}; la usa compare_online.py con eval_log.csv."""
    num, den = {}, {}
    for k, v in cur.items():
        g = (k[0], k[2])
        num[g] = num.get(g, 0.0) + v
        den[g] = den.get(g, 0.0) + ref[k]
    return st.mean(num[g] / den[g] for g in num)


def medians_by(cur, ref, field="cost"):
    """{(tipo, escala): mediana de cur[field] / ref[field]}."""
    out = {}
    for typ in PAIR_TYPES:
        for sc in sorted({k[2] for k in cur}):
            ks = [k for k in cur if k[0] == typ and k[2] == sc]
            if ks:
                out[(typ, sc)] = st.median(cur[k][field] / ref[k][field] for k in ks)
    return out


def gate_c(cur, ref_g, ref_s, high):
    """Compuerta C (DD84), a la escala high, en cada tipo de par: (1) mediana de costo(DQN)/costo(voraz en línea)
    ≤ 1,01; (2) ningún intervalo con un enlace sobre 1 en la DQN y no en la voraz en línea; (3) la DQN supera al
    camino más corto: costo mediano menor y sin enlaces sobre 1 en los intervalos donde él los tiene.
    Deciden los tipos de DD84 (GATE_TYPES). "pico" se muestra como información: ahí una crecida que nadie midió
    puede pasar de 1 con cualquier política sin conocer el futuro, también con la regla base.
    Devuelve (pasa, {tipo: detalle}, líneas de texto)."""
    det, lines, ok_all = {}, [], True
    for typ in PAIR_TYPES:
        ks = [k for k in cur if k[0] == typ and k[2] == high]
        if not ks:
            continue
        ratio = st.median(cur[k]["cost"] / ref_g[k]["cost"] for k in ks)
        worse = sorted(k[1] for k in ks if cur[k]["links_over_1"] > 0 and ref_g[k]["links_over_1"] == 0)
        sp_cong = [k for k in ks if ref_s[k]["links_over_1"] > 0]
        still = sorted(k[1] for k in sp_cong if cur[k]["links_over_1"] > 0)
        vs_sp = st.median(cur[k]["cost"] / ref_s[k]["cost"] for k in ks)
        ok = ratio <= GATE_RATIO and not worse and not still and vs_sp < 1.0
        decides = typ in GATE_TYPES
        if decides:
            ok_all = ok_all and ok
        det[typ] = {"n": len(ks), "ratio_greedy": ratio, "worse": worse, "sp_congested": len(sp_cong),
                    "dqn_congested_there": still, "ratio_shortest": vs_sp, "pass": ok}
        lines.append("%-6s %-8s%s %3d intervalos | costo DQN/voraz en línea (mediana) %.4f (≤ %.2f) | con enlace sobre 1 "
                     "en la DQN y no en la voraz: %d %s | el camino más corto pasa de 1 en %d; ahí la DQN también: %d %s | "
                     "costo DQN/camino más corto (mediana) %.3f (< 1)" % (
                         typ, "PASA" if ok else "NO PASA", "" if decides else " (informativo)", len(ks), ratio, GATE_RATIO, len(worse), worse[:5],
                         len(sp_cong), len(still), still[:5], vs_sp))
    return ok_all, det, lines


def decisions_per_episode(sets, mix, control_frac=1.0):
    """Decisiones del agente por episodio, en promedio, con la mezcla de tipos (para el decaimiento de epsilon)."""
    def n_dec(m):
        v = sorted((x for x in m.values() if x > 0), reverse=True)
        if control_frac >= 1.0:
            return len(v)
        tot, acc = sum(v), 0.0
        for i, x in enumerate(v):
            acc += x
            if acc >= control_frac * tot * (1 - 1e-12):
                return i + 1
        return len(v)
    tot, wsum = 0.0, 0.0
    for typ, w in zip(PAIR_TYPES, mix):
        if w > 0 and sets[typ]:
            tot += w * st.mean(n_dec(item[1]) for item in sets[typ])
            wsum += w
    return tot / wsum
