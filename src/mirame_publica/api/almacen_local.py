"""Las rutas del almacén `local`: atienden los enlaces temporales que ese almacén entrega.

Solo se registran cuando `MIRAME_PUBLICA_ALMACEN=local`. Con Azure, estos enlaces
apuntan a Azure Blob Storage y estas rutas no existen.
"""

from fastapi import APIRouter, HTTPException, Request, Response, status
from fastapi.responses import FileResponse

from mirame_publica.almacen.local import RUTA_OBJETOS, RUTA_PARTES, AlmacenLocal
from mirame_publica.api.dependencias import ServiciosDep
from mirame_publica.dominio.errores import ParteRechazada
from mirame_publica.dominio.modelos import tipo_contenido

enrutador = APIRouter(tags=["Almacén local"], include_in_schema=False)


def _almacen(servicios: ServiciosDep) -> AlmacenLocal:
    if not isinstance(servicios.almacen, AlmacenLocal):  # no debería pasar: las rutas no se registran
        raise HTTPException(status.HTTP_404_NOT_FOUND)
    return servicios.almacen


@enrutador.put(
    f"{RUTA_PARTES}/{{ficha}}", status_code=status.HTTP_204_NO_CONTENT, summary="Recibe una parte de una subida"
)
async def recibir_parte(ficha: str, request: Request, servicios: ServiciosDep) -> Response:
    try:
        await _almacen(servicios).recibir_parte(ficha, request.stream())
    except ParteRechazada as error:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(error)) from error
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@enrutador.api_route(
    f"{RUTA_OBJETOS}/{{ficha}}", methods=["GET", "HEAD"], summary="Entrega un archivo con un enlace temporal"
)
async def leer_objeto(ficha: str, servicios: ServiciosDep) -> FileResponse:
    encontrado = _almacen(servicios).ruta_de_lectura(ficha)
    if encontrado is None:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "El enlace no es válido o ya venció.")
    objeto, ruta = encontrado
    return FileResponse(ruta, media_type=tipo_contenido(objeto), headers={"Cache-Control": "private, no-store"})
