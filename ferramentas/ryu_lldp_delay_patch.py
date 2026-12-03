"""Aplica a la Ryu del entorno drsir-ryu la modificación que tenía la Ryu de la máquina de Daniela
para medir el retardo de los enlaces por LLDP.

Fuente [Salida, 19 de noviembre de 2026]: diff entre Ryu 4.7 original y
~/masters/originals/ryu_vm_extra/ryu_pkg/ryu/topology/switches.py (archivo del 17-09-2019):
  1. PortData.__init__: agrega `self.delay = 0`.
  2. Switches.lldp_packet_in_handler: antes de `src = self._get_port(...)`, guarda en
     self.ports[port].delay el tiempo entre el envío del LLDP (PortData.timestamp) y su llegada.
simple_delay.py:172 lee ese campo (`self.sw_module.ports[port].delay`); sin él falla con
AttributeError y el controlador no calcula el retardo de los enlaces.

Uso (con el Python del entorno drsir-ryu):
  python ryu_lldp_delay_patch.py --check     # dice si está aplicada
  python ryu_lldp_delay_patch.py --apply     # la aplica (guarda una copia switches.py.orig_drsir)
  python ryu_lldp_delay_patch.py --revert    # restaura la copia original
"""
import difflib
import os
import shutil
import sys

MARK = "# DRSIR (Daniela)"

A_OLD = "        self.timestamp = None\n        self.sent = 0\n"
A_NEW = ("        self.timestamp = None\n        self.sent = 0\n"
         "        self.delay = 0  " + MARK + ": retardo LLDP del puerto\n")

B_OLD = ("        src = self._get_port(src_dpid, src_port_no)\n"
         "        if not src or src.dpid == dst_dpid:\n")
B_NEW = ("        " + MARK + ": get the lldp delay, and save it into port_data.\n"
         "        recv_timestamp = time.time()\n"
         "        for port in self.ports.keys():\n"
         "            if src_dpid == port.dpid and src_port_no == port.port_no:\n"
         "                send_timestamp = self.ports[port].timestamp\n"
         "                if send_timestamp:\n"
         "                    self.ports[port].delay = recv_timestamp - send_timestamp\n"
         "\n" + B_OLD)


def target():
    import ryu.topology.switches as sw
    return os.path.abspath(sw.__file__.replace(".pyc", ".py"))


def main():
    if len(sys.argv) != 2 or sys.argv[1] not in ("--check", "--apply", "--revert"):
        sys.exit(__doc__)
    path = target()
    backup = path + ".orig_drsir"
    src = open(path).read()
    applied = MARK in src
    print("archivo:", path)
    if sys.argv[1] == "--check":
        print("modificación LLDP de DRSIR:", "APLICADA" if applied else "NO aplicada")
        sys.exit(0 if applied else 1)
    if sys.argv[1] == "--revert":
        if not os.path.exists(backup):
            sys.exit("no hay copia original (%s)" % backup)
        shutil.copy2(backup, path)
        print("restaurado desde", backup)
        return
    if applied:
        print("ya estaba aplicada; no se cambia nada")
        return
    if "import time" not in src:
        sys.exit("ERROR: switches.py no importa time; revisar a mano")
    for old, name in ((A_OLD, "PortData.__init__"), (B_OLD, "lldp_packet_in_handler")):
        n = src.count(old)
        if n != 1:
            sys.exit("ERROR: el punto de inserción en %s aparece %d veces (se esperaba 1)" % (name, n))
    new = src.replace(A_OLD, A_NEW).replace(B_OLD, B_NEW)
    compile(new, path, "exec")  # que siga siendo Python válido
    if not os.path.exists(backup):
        shutil.copy2(path, backup)
    with open(path, "w") as fh:
        fh.write(new)
    sys.stdout.writelines(difflib.unified_diff(src.splitlines(True), new.splitlines(True),
                                               "switches.py (original)", "switches.py (DRSIR)"))
    print("\naplicada. Copia original en", backup)


if __name__ == "__main__":
    main()
