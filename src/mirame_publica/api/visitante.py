"""Las páginas de quien evalúa: la contraseña, el reporte y el video.

`/p/<id>/` lleva barra final a propósito: el reporte pide su video con la dirección
relativa `video.mp4`, que así cae en `/p/<id>/video.mp4`.
"""

from typing import Annotated

from fastapi import APIRouter, Cookie, Request, status
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse, Response, StreamingResponse
from jinja2 import Environment, PackageLoader, select_autoescape

from mirame_publica.api.dependencias import ServiciosDep
from mirame_publica.api.esquemas import LARGO_MAXIMO_CONTRASENA
from mirame_publica.dominio.errores import AccesoDenegado, NoEncontrado, ObjetoNoEncontrado
from mirame_publica.dominio.modelos import tipo_contenido
from mirame_publica.seguridad.sesiones import NOMBRE_COOKIE

enrutador = APIRouter(prefix="/p", tags=["Ver"], include_in_schema=False)

plantillas = Environment(loader=PackageLoader("mirame_publica", "plantillas"), autoescape=select_autoescape())

CAMPO_CONTRASENA = "contrasena"
PLANTILLA_ENTRAR = "entrar.html"

# No guardar en caché, no enviar la dirección a otros sitios, no indexar, no incrustar en otras páginas.
CABECERAS_PRIVADAS = {
    "Cache-Control": "no-store",
    "Referrer-Policy": "no-referrer",
    "X-Robots-Tag": "noindex, nofollow",
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
}
# La página de la contraseña no carga nada de fuera ni ejecuta programas.
POLITICA_PAGINA_ENTRAR = (
    "default-src 'none'; style-src 'unsafe-inline'; form-action 'self'; base-uri 'none'; frame-ancestors 'none'"
)
MENSAJE_SIN_SESION = "Hace falta entrar con la contraseña."
MENSAJE_ACCION_NO_DISPONIBLE = "Esta función no está disponible en un análisis publicado."

SesionCookie = Annotated[str | None, Cookie(alias=NOMBRE_COOKIE)]


def _ruta(publicacion_id: str) -> str:
    return f"/p/{publicacion_id}/"


def _pagina_entrar(publicacion_id: str, *, error: str | None = None, estado: int = status.HTTP_200_OK) -> Response:
    html = plantillas.get_template(PLANTILLA_ENTRAR).render(
        accion=f"{_ruta(publicacion_id)}entrar",
        campo=CAMPO_CONTRASENA,
        largo_maximo=LARGO_MAXIMO_CONTRASENA,
        error=error,
    )
    cabeceras = {**CABECERAS_PRIVADAS, "Content-Security-Policy": POLITICA_PAGINA_ENTRAR}
    return HTMLResponse(html, status_code=estado, headers=cabeceras)


def _error(mensaje: str, estado: int) -> JSONResponse:
    # El reporte muestra `error` tal cual cuando una petición suya falla.
    return JSONResponse({"error": mensaje}, status_code=estado, headers=CABECERAS_PRIVADAS)


@enrutador.get("/{publicacion_id}")
async def sin_barra(publicacion_id: str) -> RedirectResponse:
    return RedirectResponse(_ruta(publicacion_id), status_code=status.HTTP_307_TEMPORARY_REDIRECT)


@enrutador.get("/{publicacion_id}/")
async def ver(publicacion_id: str, servicios: ServiciosDep, sesion: SesionCookie = None) -> Response:
    """Con sesión, el reporte. Sin sesión, la página de la contraseña; también si el enlace no existe."""
    visita = await servicios.acceso.visita(publicacion_id, sesion)
    if visita is None:
        return _pagina_entrar(publicacion_id)
    try:
        lectura = await servicios.acceso.abrir_principal(visita)
    except NoEncontrado, ObjetoNoEncontrado:
        return _pagina_entrar(publicacion_id)
    return StreamingResponse(
        lectura.trozos,
        media_type=tipo_contenido(servicios.reglas.archivo_principal),
        headers={**CABECERAS_PRIVADAS, "Content-Length": str(lectura.tamano)},
    )


@enrutador.post("/{publicacion_id}/entrar")
async def entrar(publicacion_id: str, request: Request, servicios: ServiciosDep) -> Response:
    """Comprueba la contraseña. La contraseña solo llega por el formulario, nunca en la dirección."""
    formulario = await request.form()
    contrasena = formulario.get(CAMPO_CONTRASENA)
    if not isinstance(contrasena, str) or len(contrasena) > LARGO_MAXIMO_CONTRASENA:
        contrasena = ""
    try:
        abierta = await servicios.acceso.entrar(publicacion_id, contrasena)
    except AccesoDenegado as error:
        return _pagina_entrar(publicacion_id, error=error.mensaje, estado=status.HTTP_401_UNAUTHORIZED)
    respuesta = RedirectResponse(
        _ruta(publicacion_id), status_code=status.HTTP_303_SEE_OTHER, headers=CABECERAS_PRIVADAS
    )
    respuesta.set_cookie(
        NOMBRE_COOKIE,
        abierta.ficha,
        max_age=int(abierta.duracion.total_seconds()),
        path=_ruta(publicacion_id),  # la cookie solo viaja a esta publicación
        httponly=True,
        secure=servicios.ajustes.conexion_segura,
        samesite="lax",
    )
    return respuesta


@enrutador.post("/{publicacion_id}/salir")
async def salir(publicacion_id: str, servicios: ServiciosDep) -> Response:
    respuesta = RedirectResponse(
        _ruta(publicacion_id), status_code=status.HTTP_303_SEE_OTHER, headers=CABECERAS_PRIVADAS
    )
    respuesta.delete_cookie(
        NOMBRE_COOKIE,
        path=_ruta(publicacion_id),
        httponly=True,
        secure=servicios.ajustes.conexion_segura,
        samesite="lax",
    )
    return respuesta


@enrutador.post("/{publicacion_id}/{accion}")
async def accion_no_disponible(publicacion_id: str, accion: str) -> JSONResponse:
    """El reporte tiene botones que solo funcionan en la app de escritorio, como «Capturar»."""
    return _error(MENSAJE_ACCION_NO_DISPONIBLE, status.HTTP_404_NOT_FOUND)


@enrutador.get("/{publicacion_id}/{nombre}")
async def archivo(publicacion_id: str, nombre: str, servicios: ServiciosDep, sesion: SesionCookie = None) -> Response:
    """El video: con sesión, redirige a un enlace temporal directo al almacén."""
    visita = await servicios.acceso.visita(publicacion_id, sesion)
    if visita is None:
        return _error(MENSAJE_SIN_SESION, status.HTTP_401_UNAUTHORIZED)
    if servicios.acceso.es_principal(nombre):
        return RedirectResponse(_ruta(publicacion_id), status_code=status.HTTP_307_TEMPORARY_REDIRECT)
    try:
        enlace = await servicios.acceso.enlace_temporal(visita, nombre)
    except NoEncontrado as error:
        return _error(error.mensaje, status.HTTP_404_NOT_FOUND)
    return RedirectResponse(enlace, status_code=status.HTTP_307_TEMPORARY_REDIRECT, headers=CABECERAS_PRIVADAS)
