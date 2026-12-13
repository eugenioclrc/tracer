"""Acota los índices del muestreo de trayectorias de NitoMatch e1672544.

Por redondeo, el último tiempo generado puede rebasar el final de la pista.
Se conserva la última observación y se mantiene la búsqueda con «side» del motor.
"""
import sys
import types

import numpy

from nitomatch.sports.football import identify
from nitomatch.sports.football.cli import main


def _searchsorted(a, v, *args, **kwargs):
    found = numpy.searchsorted(a, v, *args, **kwargs)
    if args or "side" in kwargs:
        return found
    return numpy.minimum(found, len(a) - 1)


class _Numpy(types.ModuleType):
    def __getattr__(self, name):
        return getattr(numpy, name)


proxy = _Numpy("numpy_parche")
proxy.searchsorted = _searchsorted
identify.np = proxy

if __name__ == "__main__":
    sys.argv[0] = "football"
    sys.exit(main())
