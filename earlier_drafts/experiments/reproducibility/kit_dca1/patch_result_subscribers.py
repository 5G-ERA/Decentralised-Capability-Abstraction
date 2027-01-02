#!/usr/bin/env python3
"""Parche DCA-1: fuga de result_subscribers en era_5g_relay_network_application 1.4.0.

Bug: al suscribirse se hace result_subscribers.add(<data-namespace sid>) pero
disconnect_callback hace discard(<eio_sid>) â€” IDs distintos, el set nunca encoge y
el worker de emisiÃ³n itera entradas muertas para siempre (degradaciÃ³n progresiva
proporcional al nÂº de clientes histÃ³ricos).

Fix: mantener un dict eio_sid -> data_sid al suscribir y usarlo en el disconnect.
Idempotente: si ya estÃ¡ aplicado, sale con cÃ³digo 0 sin tocar nada.
Falla con cÃ³digo 1 si no encuentra los bloques exactos (versiÃ³n inesperada).
"""
import sys

MARKER = "DCA-PATCH-1"

OLD_INIT = "self.result_subscribers = LockedSet()"
NEW_INIT = (
    "self.result_subscribers = LockedSet()\n"
    "        self._result_subscriber_by_eio = {}  # " + MARKER
)

OLD_ADD = (
    "                    sid = self.get_sid_of_data(self.get_eio_sid_of_control(sid))\n"
    "                    self.result_subscribers.add(sid)"
)
NEW_ADD = (
    "                    _eio_sid = self.get_eio_sid_of_control(sid)  # " + MARKER + "\n"
    "                    sid = self.get_sid_of_data(_eio_sid)\n"
    "                    self.result_subscribers.add(sid)\n"
    "                    self._result_subscriber_by_eio[_eio_sid] = sid"
)

OLD_DISC = (
    "    def disconnect_callback(self, eio_sid):\n"
    '        """Removes the client from the list of result subscribers."""\n'
    "        self.result_subscribers.discard(eio_sid)"
)
NEW_DISC = (
    "    def disconnect_callback(self, eio_sid):\n"
    '        """Removes the client from the list of result subscribers."""\n'
    "        _sid = self._result_subscriber_by_eio.pop(eio_sid, None)  # " + MARKER + "\n"
    "        if _sid is not None:\n"
    "            self.result_subscribers.discard(_sid)\n"
    "        self.result_subscribers.discard(eio_sid)"
)


def main(path):
    src = open(path).read()
    if MARKER in src:
        print("ya parcheado (%s presente) â€” nada que hacer" % MARKER)
        return 0
    for old, name in ((OLD_INIT, "init"), (OLD_ADD, "add"), (OLD_DISC, "disconnect")):
        if src.count(old) != 1:
            print("ERROR: bloque '%s' no encontrado exactamente 1 vez (%d) â€” versiÃ³n inesperada, ABORTO"
                  % (name, src.count(old)))
            return 1
    src = src.replace(OLD_INIT, NEW_INIT).replace(OLD_ADD, NEW_ADD).replace(OLD_DISC, NEW_DISC)
    open(path, "w").write(src)
    print("parche %s aplicado sobre %s" % (MARKER, path))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1] if len(sys.argv) > 1 else
                  "/usr/local/lib/python3.10/dist-packages/era_5g_relay_network_application/server.py"))
