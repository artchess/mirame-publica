"""Fichas firmadas (JWT): datos pequeños que el servicio entrega y después reconoce como suyos."""

from datetime import UTC, datetime
from typing import Any

import jwt

from mirame_publica.dominio.modelos import Reloj, ahora_utc

ALGORITMO = "HS256"


class Firmante:
    """Firma y verifica con la clave del servicio. Cada ficha vale para un solo uso."""

    def __init__(self, clave: str, reloj: Reloj = ahora_utc) -> None:
        self._clave = clave
        self._reloj = reloj

    def firmar(self, uso: str, datos: dict[str, Any], vence: datetime) -> str:
        carga = {**datos, "aud": uso, "exp": int(vence.timestamp())}
        return jwt.encode(carga, self._clave, algorithm=ALGORITMO)

    def verificar(self, uso: str, ficha: str) -> dict[str, Any] | None:
        """Los datos firmados, o `None` si la firma no es válida, es de otro uso o venció."""
        try:
            carga = jwt.decode(
                ficha,
                self._clave,
                algorithms=[ALGORITMO],
                audience=uso,
                # El vencimiento se comprueba abajo, con el reloj del servicio.
                options={"require": ["exp", "aud"], "verify_exp": False},
            )
        except jwt.InvalidTokenError:
            return None
        if self._reloj() >= datetime.fromtimestamp(carga["exp"], UTC):
            return None
        return carga
