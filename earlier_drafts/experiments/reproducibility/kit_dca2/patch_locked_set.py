#!/usr/bin/env python3
"""Parche DCA-2: LockedSet de era_5g_interface (carrera de iteracion + discard que lanza).

Bug 1 (carrera, hallado por edge-B): locked_iter() bloquea solo cada next() â€”
mutaciones ENTRE nexts invalidan el iterador del set subyacente (RuntimeError:
Set changed size during iteration) y matan el WorkerSocketIOServer. dca1 la
des-enmascaro al hacer efectivo el discard.

Bug 2: discard() llama a super().remove() â€” lanza KeyError si el elemento no
existe; un discard verdadero nunca lanza.

Fix: __iter__ devuelve un SNAPSHOT tomado bajo el lock completo; discard usa
super().discard(). No se toca __contains__ (bug latente sin uso en el camino de
campana; anotado para upstream).

Idempotente (marcador DCA-PATCH-2); aborta si los bloques no coinciden.
"""
import sys

MARKER = "DCA-PATCH-2"

OLD_DISCARD = (
    "    def discard(self, elem: Any) -> None:\n"
    "        with self._lock:\n"
    "            return super(LockedSet, self).remove(elem)"
)
NEW_DISCARD = (
    "    def discard(self, elem: Any) -> None:\n"
    "        with self._lock:  # " + MARKER + ": discard verdadero, no lanza\n"
    "            return super(LockedSet, self).discard(elem)"
)

OLD_ITER = (
    "    def __iter__(self) -> Iterator:\n"
    "        return self.locked_iter(super().__iter__())"
)
NEW_ITER = (
    "    def __iter__(self) -> Iterator:\n"
    "        with self._lock:  # " + MARKER + ": snapshot completo bajo lock\n"
    "            snapshot = list(super(LockedSet, self).__iter__())\n"
    "        return iter(snapshot)"
)


def main(path):
    src = open(path).read()
    if MARKER in src:
        print("ya parcheado (%s presente) â€” nada que hacer" % MARKER)
        return 0
    for old, name in ((OLD_DISCARD, "discard"), (OLD_ITER, "__iter__")):
        if src.count(old) != 1:
            print("ERROR: bloque '%s' no encontrado exactamente 1 vez (%d) â€” ABORTO" % (name, src.count(old)))
            return 1
    src = src.replace(OLD_DISCARD, NEW_DISCARD).replace(OLD_ITER, NEW_ITER)
    open(path, "w").write(src)
    print("parche %s aplicado sobre %s" % (MARKER, path))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1] if len(sys.argv) > 1 else
                  "/usr/local/lib/python3.10/dist-packages/era_5g_interface/utils/locked_set.py"))
