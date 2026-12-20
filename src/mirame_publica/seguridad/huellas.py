"""Huellas: lo que se guarda en lugar de una contraseña o de una clave.

- Contraseñas de las publicaciones: Argon2id, lenta a propósito, porque las elige una persona.
- Claves de publicador: SHA-256, porque el secreto es aleatorio y largo.
"""

import hashlib
import hmac
import secrets
from dataclasses import dataclass

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError

PREFIJO_CLAVE = "mp"
SEPARADOR_CLAVE = "_"


class HuellasContrasena:
    """Calcula y comprueba huellas Argon2id. Sin parámetros, usa los que recomienda la biblioteca."""

    def __init__(
        self,
        memoria_kib: int | None = None,
        iteraciones: int | None = None,
        paralelismo: int | None = None,
    ) -> None:
        parametros = {
            "memory_cost": memoria_kib,
            "time_cost": iteraciones,
            "parallelism": paralelismo,
        }
        self._argon2 = PasswordHasher(**{nombre: valor for nombre, valor in parametros.items() if valor is not None})
        self._huella_simulada: str | None = None

    def calcular(self, contrasena: str) -> str:
        return self._argon2.hash(contrasena)

    def verificar(self, huella: str, contrasena: str) -> bool:
        try:
            return self._argon2.verify(huella, contrasena)
        except VerificationError, InvalidHashError:
            return False

    def simular(self, contrasena: str) -> None:
        """Gasta lo mismo que una comprobación real, para que la respuesta tarde igual si el enlace no existe."""
        if self._huella_simulada is None:
            self._huella_simulada = self.calcular(secrets.token_urlsafe())
        self.verificar(self._huella_simulada, contrasena)


@dataclass(frozen=True)
class ClavePublicador:
    """Una clave `mp_<id>_<secreto>`. El identificador no es secreto: dice qué ficha buscar."""

    id: str
    secreto: str

    def __str__(self) -> str:
        return SEPARADOR_CLAVE.join((PREFIJO_CLAVE, self.id, self.secreto))

    @classmethod
    def nueva(cls, id_bytes: int, secreto_bytes: int) -> ClavePublicador:
        return cls(id=secrets.token_hex(id_bytes), secreto=secrets.token_urlsafe(secreto_bytes))

    @classmethod
    def leer(cls, texto: str) -> ClavePublicador | None:
        partes = texto.split(SEPARADOR_CLAVE, 2)
        if len(partes) != 3 or partes[0] != PREFIJO_CLAVE or not partes[1] or not partes[2]:
            return None
        return cls(id=partes[1], secreto=partes[2])

    def huella(self) -> str:
        return huella_secreto(self.secreto)


def huella_secreto(secreto: str) -> str:
    return hashlib.sha256(secreto.encode()).hexdigest()


def misma_huella(una: str, otra: str) -> bool:
    """Compara sin revelar, por el tiempo que tarda, en qué carácter difieren."""
    return hmac.compare_digest(una.encode(), otra.encode())


def nuevo_id(numero_bytes: int) -> str:
    """Un identificador aleatorio, apto para una dirección web y para una clave de ficha."""
    return secrets.token_urlsafe(numero_bytes)
