"""Traduce los errores del dominio a respuestas HTTP. Las rutas no llevan `try`."""

from fastapi import FastAPI, Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from mirame_publica.dominio.errores import (
    AccesoDenegado,
    Conflicto,
    DatosInvalidos,
    ErrorDominio,
    LimiteExcedido,
    NoAutorizado,
    NoEncontrado,
    SubidaIncompleta,
)

ESTADOS: dict[type[ErrorDominio], int] = {
    NoAutorizado: status.HTTP_401_UNAUTHORIZED,
    AccesoDenegado: status.HTTP_401_UNAUTHORIZED,
    NoEncontrado: status.HTTP_404_NOT_FOUND,
    DatosInvalidos: status.HTTP_422_UNPROCESSABLE_CONTENT,
    LimiteExcedido: status.HTTP_403_FORBIDDEN,
    SubidaIncompleta: status.HTTP_409_CONFLICT,
    Conflicto: status.HTTP_409_CONFLICT,
}
ESQUEMA_AUTENTICACION = "Bearer"


def cuerpo_error(codigo: str, mensaje: str, detalles: list[str] | None = None) -> dict[str, object]:
    error: dict[str, object] = {"codigo": codigo, "mensaje": mensaje}
    if detalles:
        error["detalles"] = detalles
    return {"error": error}


def registrar_errores(app: FastAPI) -> None:
    @app.exception_handler(ErrorDominio)
    async def error_dominio(request: Request, error: ErrorDominio) -> JSONResponse:
        estado = ESTADOS.get(type(error), status.HTTP_400_BAD_REQUEST)
        cabeceras = {"WWW-Authenticate": ESQUEMA_AUTENTICACION} if isinstance(error, NoAutorizado) else None
        return JSONResponse(cuerpo_error(error.codigo, error.mensaje), status_code=estado, headers=cabeceras)

    @app.exception_handler(RequestValidationError)
    async def error_validacion(request: Request, error: RequestValidationError) -> JSONResponse:
        detalles = [
            f"{'.'.join(str(parte) for parte in detalle['loc'] if parte != 'body')}: {detalle['msg']}"
            for detalle in error.errors()
        ]
        return JSONResponse(
            cuerpo_error(DatosInvalidos.codigo, "Los datos enviados no son válidos.", detalles),
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
        )
