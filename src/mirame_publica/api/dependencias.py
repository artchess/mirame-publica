"""Lo que las rutas piden prestado: los servicios ya armados y el publicador de la petición."""

from typing import Annotated

from fastapi import Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from mirame_publica.dominio.modelos import Publicador
from mirame_publica.principal import Servicios

esquema_clave = HTTPBearer(
    auto_error=False,
    scheme_name="Clave de publicador",
    description="La clave `mp_…` que entrega quien administra el servicio.",
)


def obtener_servicios(request: Request) -> Servicios:
    return request.app.state.servicios


ServiciosDep = Annotated[Servicios, Depends(obtener_servicios)]


async def obtener_publicador(
    servicios: ServiciosDep,
    credenciales: Annotated[HTTPAuthorizationCredentials | None, Depends(esquema_clave)],
) -> Publicador:
    return await servicios.publicadores.autenticar(credenciales.credentials if credenciales else None)


PublicadorDep = Annotated[Publicador, Depends(obtener_publicador)]
