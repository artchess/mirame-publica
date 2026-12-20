"""La sesión de quien evalúa: una ficha firmada que viaja en una cookie.

El servicio no guarda sesiones. Cualquier réplica valida la cookie con la clave
del servicio, y por eso puede apagarse cuando no hay tráfico.
"""

from dataclasses import dataclass
from datetime import UTC, datetime

from mirame_publica.seguridad.firmas import Firmante

USO_SESION = "sesion"
NOMBRE_COOKIE = "mirame_publica_sesion"


@dataclass(frozen=True)
class Sesion:
    publicacion: str
    version: int
    vence: datetime


class Sesiones:
    def __init__(self, firmante: Firmante) -> None:
        self._firmante = firmante

    def emitir(self, sesion: Sesion) -> str:
        return self._firmante.firmar(USO_SESION, {"pub": sesion.publicacion, "ver": sesion.version}, sesion.vence)

    def leer(self, ficha: str | None) -> Sesion | None:
        if not ficha:
            return None
        carga = self._firmante.verificar(USO_SESION, ficha)
        if carga is None:
            return None
        try:
            return Sesion(
                publicacion=str(carga["pub"]),
                version=int(carga["ver"]),
                vence=datetime.fromtimestamp(carga["exp"], UTC),
            )
        except KeyError, TypeError, ValueError:
            return None
