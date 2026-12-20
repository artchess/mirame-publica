"""Mírame Publica: servicio para compartir un análisis de Mírame con un enlace y una contraseña."""

from importlib.metadata import PackageNotFoundError, version

NOMBRE_PAQUETE = "mirame-publica"

try:
    __version__ = version(NOMBRE_PAQUETE)
except PackageNotFoundError:  # se ejecuta desde el código fuente, sin instalar
    __version__ = "0+desconocida"
