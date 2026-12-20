"""Las reglas de negocio que los servicios aplican. Los valores llegan de la configuración."""

from dataclasses import dataclass
from datetime import timedelta


@dataclass(frozen=True)
class Reglas:
    url_publica: str
    archivo_principal: str
    archivos_obligatorios: frozenset[str]
    archivos_permitidos: frozenset[str]
    max_bytes_por_publicacion: int
    max_publicaciones: int
    contrasena_minima: int
    caducidad: timedelta
    caducidad_maxima: timedelta
    sesion: timedelta
    sesion_maxima: timedelta
    intentos_maximos: int
    bloqueo: timedelta
    tamano_parte: int
    vigencia_enlace_subida: timedelta
    vigencia_enlace_lectura: timedelta | None
    subida_abandonada: timedelta
    id_bytes: int
    publicador_id_bytes: int
    publicador_secreto_bytes: int

    def enlace(self, publicacion_id: str) -> str:
        """El enlace que se comparte."""
        return f"{self.url_publica}/p/{publicacion_id}"
