"""Instalar apenas se decide (DD91): opción del sistema propio en la rama drsir-ajustes, apagada por defecto.

INSTALL_NOW=1: simple_monitor.py deja de instalar en su vuelta de MONITOR_PERIOD (10 s). En su lugar, un hilo mira
drl_paths.json cada INSTALL_POLL segundos (0,05) y, apenas cambia, instala todos los pares con el mismo código de
DRSIR (flow_install_monitor, que respeta AJUSTE_INSTALL). La política del sistema propio (online_runner.py) reemplaza
el archivo con un intercambio atómico, así que nunca se lee a medias. La demora entre decidir e instalar pasa a ser
la del cálculo de la instalación, en lugar de esperar la vuelta siguiente (~11 s, V13).
El estado inicial (el camino por capacidad, DD88) se instala apenas la red está lista: los INSTALL_SWITCHES (23)
switches registrados y los enlaces conocidos.
Cada instalación queda en RUN_DIR/installed/NNN.json (los caminos que instaló el controlador, con las horas del
archivo y de la instalación) y en una línea [INSTALL_NOW] de ryu.log.
Con INSTALL_NOW=0 (por defecto), el controlador es el de siempre.
Con INSTALL_NOW=1, quien escriba drl_paths.json debe usar write_json_atomic, para que la instalación inmediata nunca
lea un archivo a medias. El DRSIR original (own-env-py3) no cambia.

Lo que mostró la compuerta B (corridas f3b del 25 nov), corregido aquí:
- Las métricas de enlaces: sin instalar en la vuelta, el controlador las calculaba antes de que llegaran las
  estadísticas de puertos, y nunca las calculaba. La vuelta las espera (wait_port_stats).
- El repaso: las reglas de DRSIR tienen idle_timeout=270 s; al reinstalar una regla igual, OVS conserva su hora de
  último uso, y el controlador de DRSIR no reenvía paquetes IP que lleguen sin regla (solo ARP). En DRSIR, una regla
  que vence vuelve en la vuelta siguiente, porque se reinstala todo en cada vuelta. Instalando solo cuando cambia el
  archivo, una regla vencida no volvía: en B, los 41 flujos cuyo sentido de vuelta no lleva tráfico perdieron la
  conexión de control de iperf3 al final (41 clientes colgados). Ahora, cuando pasan INSTALL_REFRESH segundos (10, la
  vuelta de DRSIR) sin instalar, el hilo reinstala lo instalado con el mismo recorrido de pares. INSTALL_REFRESH=0 lo
  apaga.
Y lo que mostró el paquete C (corridas f3c del 26 nov), resuelto aquí: al calcular las métricas en todas las vueltas,
en las primeras todavía falta el retardo o la pérdida de algún enlace, y la cuenta de DRSIR (manager.write_values)
necesita los de todos. Con INSTALL_NOW=1, la cuenta pasa por link_metrics, que salta esa vuelta y calcula en la
siguiente.
Y lo que mostró la 6b (corridas f6b del 27 nov), resuelto aquí: el repaso no basta. Como un repaso igual no
reinicia la hora de último uso, la regla de un sentido sin paquetes vence a los 270 s aunque se repase. Si vence justo
antes del informe final de iperf3 y el repaso siguiente llega tarde, el cliente pierde la conexión de control: 9 clientes
de flujos diminutos en 6 corridas de la IPA en B a 1×. Con INSTALL_NOW=1, las reglas de send_flow_mod llevan
idle_timeout=INSTALL_IDLE, 0 por defecto: no vencen por inactividad (DD103). La medición por par no cambia, porque lee
los contadores de las mismas reglas. Con INSTALL_NOW=0, el controlador sigue con los 270 s de DRSIR, y el DRSIR
original (own-env-py3) no cambia.
"""
import json
import os
import time
import traceback

ENABLED = os.environ.get("INSTALL_NOW", "0") == "1"
POLL = float(os.environ.get("INSTALL_POLL", "0.05"))
N_SWITCHES = int(os.environ.get("INSTALL_SWITCHES", "23"))
PORT_WAIT = float(os.environ.get("INSTALL_PORT_WAIT", "1.0"))
REFRESH = float(os.environ.get("INSTALL_REFRESH", "10"))
IDLE = int(os.environ.get("INSTALL_IDLE", "0"))


def idle_timeout(drsir):
    """El idle_timeout de las reglas de send_flow_mod (simple_monitor.py). Con INSTALL_NOW=1, IDLE: 0 por defecto, y
    las reglas no vencen por inactividad (DD103). Si no, el de DRSIR (drsir, 270 s)."""
    return IDLE if ENABLED else drsir


def write_json_atomic(path, obj, indent=None):
    """Escribe y renombra: quien lee el archivo nunca lo ve a medias."""
    tmp = path + ".tmp"
    with open(tmp, "w") as fh:
        json.dump(obj, fh, indent=indent)
    os.replace(tmp, path)


def wait_port_stats(monitor, sleep, timeout=None, now=time.time):
    """Con INSTALL_NOW=1, la vuelta de simple_monitor.py ya no instala. En DRSIR, la instalación (~0,5 s, con esperas
    que ceden el control) era lo que daba tiempo a que llegaran las respuestas de estadísticas de puertos antes de
    calcular las métricas de enlaces: Metrics/ y paths_metrics.json, que lee el agente de DRSIR. Sin esa espera, las
    métricas no se calculaban nunca (fase 3, corridas f3b del 25 nov). Aquí se espera a que respondan todos los switches,
    hasta PORT_WAIT segundos (1 por defecto). Devuelve cuántos respondieron."""
    t_end = now() + (PORT_WAIT if timeout is None else timeout)
    while len(monitor.stats['port']) < len(monitor.datapaths) and now() < t_end:
        sleep(0.02)
    return len(monitor.stats['port'])


_KPATH_LINKS = None


def kpath_links(shortest_paths):
    """Los enlaces dirigidos de los k caminos de DRSIR: los que lee manager.get_k_paths_metrics_dic."""
    return {(p[i], p[i + 1]) for s in shortest_paths for d in shortest_paths[s] if s != d
            for p in shortest_paths[s][d] for i in range(len(p) - 1)}


def link_metrics(monitor):
    """Con INSTALL_NOW=1, la cuenta de las métricas de enlaces de la vuelta de simple_monitor.py, con las mismas
    llamadas de DRSIR: get_port_loss, get_link_free_bw, get_link_used_bw, write_values, get_k_paths_metrics_dic y
    show_stat. En las primeras vueltas después de descubrir la topología todavía falta el retardo o la pérdida de algún
    enlace (el módulo de retardo mide cada 8 s), y ese código se cae con KeyError: el hilo de la vuelta muere
    (corridas f3c del 26 nov). Aquí esa vuelta se salta, con una línea en ryu.log, y la siguiente calcula. Solo se
    atrapa KeyError y, en las tres primeras llamadas, el TypeError de indexar el None que da get_sw_dst: cualquier otro
    error sigue a la vista. Devuelve True si calculó."""
    global _KPATH_LINKS
    m = monitor.manager
    try:
        m.get_port_loss()
        m.get_link_free_bw()
        m.get_link_used_bw()
    except (KeyError, TypeError) as e:   # get_sw_dst da None para un puerto cuyo enlace todavía no se conoce
        return _incomplete(monitor, "un puerto sin enlace conocido, %s: %s" % (type(e).__name__, e))
    delay = getattr(getattr(monitor, "delay", None), "link_delay", None)
    if delay is None:
        return _incomplete(monitor, "todavía sin el módulo de retardo")
    have = set(delay) & set(m.link_loss)
    missing = {l for l in m.link_free_bw if l not in have or l not in m.link_used_bw}
    if monitor.shortest_paths:
        if _KPATH_LINKS is None:
            _KPATH_LINKS = kpath_links(monitor.shortest_paths)
        missing |= _KPATH_LINKS - (have & set(m.link_free_bw))
    if missing:
        return _incomplete(monitor, "%d enlaces sin todas sus métricas, por ejemplo %s" % (len(missing), sorted(missing)[0]))
    m.write_values()
    if m.link_free_bw and monitor.shortest_paths:
        m.get_k_paths_metrics_dic(monitor.shortest_paths, m.link_free_bw, delay, m.link_loss)
    monitor.show_stat('link')
    return True


def _incomplete(monitor, why):
    print("[INSTALL_NOW] vuelta %s: métricas de enlaces incompletas (%s); se calculan en la siguiente"
          % (getattr(monitor, "count_monitor", "?"), why))
    return False


def describe():
    if not ENABLED:
        return "[INSTALL_NOW] apagada: se instala en la vuelta del controlador"
    return ("[INSTALL_NOW] encendida: se instala apenas cambia drl_paths.json (DD91); %s; reglas con idle_timeout=%d%s"
            % ("sin cambios, se repasa cada %g s, como la vuelta de DRSIR" % REFRESH if REFRESH > 0 else "sin repaso",
               IDLE, " (no vencen por inactividad, DD103)" if IDLE == 0 else ""))


class Watcher(object):
    def __init__(self, run_dir):
        self.path = os.path.join(run_dir, "drl_paths.json")
        self.out = os.path.join(run_dir, "installed")
        self.last = None     # (inodo, mtime en ns) del último archivo instalado
        self.n = 0
        self.t_end = None    # hora del fin de la última instalación o del último repaso
        self.n_refresh = 0   # repasos completos
        self.n_cut = 0       # repasos cortados por un archivo nuevo

    def stamp(self):
        try:
            st = os.stat(self.path)
        except OSError:
            return None
        return (st.st_ino, st.st_mtime_ns)

    @staticmethod
    def ready(monitor):
        return bool(monitor.awareness.link_to_port) and len(monitor.datapaths) >= N_SWITCHES

    def step(self, monitor, now=time.time, sleep=time.sleep):
        """Una pasada: si el archivo cambió desde la última instalación y la red está lista, instala todos los
        pares. Si no cambió y pasaron REFRESH segundos sin instalar, repasa. Devuelve True si instaló un archivo."""
        st = self.stamp()
        if st is None or not self.ready(monitor):
            return False
        if st == self.last:
            if REFRESH > 0 and self.t_end is not None and now() - self.t_end >= REFRESH:
                self.refresh(monitor, now, sleep)
            return False
        t0 = now()
        monitor.paths = None              # get_path() vuelve a leer el archivo
        monitor.flow_install_monitor()    # el código de instalación de DRSIR, para todos los pares
        t1 = now()
        self.last = st
        self.t_end = t1
        self.n += 1
        rec = {"n": self.n, "t_archivo": st[1] / 1e9, "t_inicio": t0, "t_fin": t1,
               "caminos": {"%d-%d" % (s, d): list(p) for s, row in sorted(monitor.installed_paths.items())
                           for d, p in sorted(row.items())}}
        if not os.path.isdir(self.out):
            os.makedirs(self.out)
        tmp = os.path.join(self.out, "%03d.json.tmp" % self.n)
        with open(tmp, "w") as fh:
            json.dump(rec, fh, sort_keys=True)
        os.replace(tmp, os.path.join(self.out, "%03d.json" % self.n))
        print("[INSTALL_NOW] %d: archivo de las %.3f; instalado de %.3f a %.3f (%.3f s desde el archivo)"
              % (self.n, rec["t_archivo"], t0, t1, t1 - rec["t_archivo"]))
        return True

    def refresh(self, monitor, now=time.time, sleep=time.sleep):
        """El repaso: reinstala lo que está instalado, como hace DRSIR en cada vuelta de su controlador. Es el mismo
        recorrido de flow_install_monitor (forwarding para cada par, con la misma pausa entre pares), pero los caminos
        salen de monitor.paths, la copia del último archivo instalado: un repaso nunca instala una decisión nueva.
        Si llega un archivo nuevo, el repaso se corta al pasar al switch de origen siguiente, y la pasada siguiente lo
        instala. No deja registro en installed/. Devuelve True si terminó."""
        t0 = now()
        self.t_end = t0                   # si el repaso falla, se reintenta dentro de REFRESH s, no en la pasada siguiente
        ids = list(monitor.datapaths)     # en DRSIR, las claves son los dpid, en el orden en que se registraron
        for src in ids:
            if self.stamp() != self.last:
                self.n_cut += 1
                print("[INSTALL_NOW] repaso cortado por un archivo nuevo (%d)" % self.n_cut)
                return False
            for dst in ids:
                if dst != src:
                    monitor.forwarding(src, '10.0.0.' + str(src), '10.0.0.' + str(dst), src, dst)
                    sleep(0.0005)
        t1 = now()
        self.t_end = t1
        self.n_refresh += 1
        print("[INSTALL_NOW] repaso %d: de %.3f a %.3f (%.3f s)" % (self.n_refresh, t0, t1, t1 - t0))
        return True


def watch(monitor, run_dir, sleep):
    """El hilo (hub.spawn) que llama a step cada POLL segundos. Un error queda en ryu.log y el hilo sigue."""
    w = Watcher(run_dir)
    while True:
        try:
            w.step(monitor, sleep=sleep)
        except Exception:
            print("[INSTALL_NOW] ERROR:\n%s" % traceback.format_exc())
        sleep(POLL)
