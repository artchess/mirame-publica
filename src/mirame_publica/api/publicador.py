"""La API de quien publica. Todas las rutas exigen la clave de publicador, y cada uno solo ve lo suyo."""

from fastapi import APIRouter, Response, status

from mirame_publica.api.dependencias import PublicadorDep, ServiciosDep
from mirame_publica.api.esquemas import (
    CrearPublicacion,
    IniciarSubida,
    LimitesSalida,
    ListaPublicaciones,
    ModificarPublicacion,
    PlanSalida,
    PublicacionCreada,
    PublicacionSalida,
)
from mirame_publica.dominio.modelos import Publicacion
from mirame_publica.principal import Servicios

enrutador = APIRouter(prefix="/api/v1/publicaciones", tags=["Publicaciones"])
enrutador_limites = APIRouter(prefix="/api/v1", tags=["Publicaciones"])


@enrutador_limites.get("/limites", summary="Qué acepta el servicio: tiempos, tamaños y archivos")
async def limites(publicador: PublicadorDep, servicios: ServiciosDep) -> LimitesSalida:
    return LimitesSalida(**servicios.publicaciones.limites(publicador))


def _salida(publicacion: Publicacion, servicios: Servicios) -> PublicacionSalida:
    return PublicacionSalida.desde(publicacion, servicios.reglas, servicios.reloj)


@enrutador.post("", status_code=status.HTTP_201_CREATED, summary="Crea una publicación y da el plan de su subida")
async def crear(datos: CrearPublicacion, publicador: PublicadorDep, servicios: ServiciosDep) -> PublicacionCreada:
    publicacion, plan = await servicios.publicaciones.crear(
        publicador,
        titulo=datos.titulo,
        contrasena=datos.contrasena,
        archivos=[archivo.declarado() for archivo in datos.archivos],
        caducidad_dias=datos.caducidad_dias,
        sesion_horas=datos.sesion_horas,
    )
    return PublicacionCreada(publicacion=_salida(publicacion, servicios), plan=PlanSalida.desde(plan))


@enrutador.get("", summary="Lista las publicaciones del publicador")
async def listar(publicador: PublicadorDep, servicios: ServiciosDep) -> ListaPublicaciones:
    publicaciones = await servicios.publicaciones.listar(publicador)
    return ListaPublicaciones(publicaciones=[_salida(publicacion, servicios) for publicacion in publicaciones])


@enrutador.get("/{publicacion_id}", summary="Estado, enlace y archivos vigentes")
async def obtener(publicacion_id: str, publicador: PublicadorDep, servicios: ServiciosDep) -> PublicacionSalida:
    return _salida(await servicios.publicaciones.obtener(publicador, publicacion_id), servicios)


@enrutador.patch("/{publicacion_id}", summary="Cambia título, contraseña, caducidad o duración de la sesión")
async def modificar(
    publicacion_id: str, datos: ModificarPublicacion, publicador: PublicadorDep, servicios: ServiciosDep
) -> PublicacionSalida:
    publicacion = await servicios.publicaciones.modificar(
        publicador,
        publicacion_id,
        titulo=datos.titulo,
        contrasena=datos.contrasena,
        caducidad_dias=datos.caducidad_dias,
        sesion_horas=datos.sesion_horas,
    )
    return _salida(publicacion, servicios)


@enrutador.delete(
    "/{publicacion_id}", status_code=status.HTTP_204_NO_CONTENT, summary="Despublica y borra los archivos"
)
async def retirar(publicacion_id: str, publicador: PublicadorDep, servicios: ServiciosDep) -> Response:
    await servicios.publicaciones.retirar(publicador, publicacion_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@enrutador.post(
    "/{publicacion_id}/subidas",
    status_code=status.HTTP_201_CREATED,
    summary="Empieza una actualización: da el plan de lo que cambió",
)
async def iniciar_subida(
    publicacion_id: str, datos: IniciarSubida, publicador: PublicadorDep, servicios: ServiciosDep
) -> PlanSalida:
    plan = await servicios.publicaciones.iniciar_subida(
        publicador, publicacion_id, [archivo.declarado() for archivo in datos.archivos]
    )
    return PlanSalida.desde(plan)


@enrutador.get("/{publicacion_id}/subidas/{subida_id}", summary="Para reanudar: qué partes llegaron")
async def plan_de_subida(
    publicacion_id: str, subida_id: str, publicador: PublicadorDep, servicios: ServiciosDep
) -> PlanSalida:
    return PlanSalida.desde(await servicios.publicaciones.plan_de_subida(publicador, publicacion_id, subida_id))


@enrutador.post(
    "/{publicacion_id}/subidas/{subida_id}/confirmar", summary="Une las partes y activa los archivos nuevos"
)
async def confirmar_subida(
    publicacion_id: str, subida_id: str, publicador: PublicadorDep, servicios: ServiciosDep
) -> PublicacionSalida:
    publicacion = await servicios.publicaciones.confirmar_subida(publicador, publicacion_id, subida_id)
    return _salida(publicacion, servicios)
