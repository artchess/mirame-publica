"""Acceso: lo que hace quien evalúa. Entrar con la contraseña y ver el reporte y el video.

El servicio nunca dice por qué no dejó entrar: enlace que no existe, publicación
caducada, contraseña equivocada o bloqueo por intentos responden lo mismo.
"""

import asyncio
from dataclasses import dataclass
from datetime import datetime, timedelta

from mirame_publica.dominio.errores import AccesoDenegado, ConflictoDeVersion, FichaYaExiste, NoEncontrado
from mirame_publica.dominio.modelos import PATRON_CLAVE_FICHA, Archivo, Intentos, Publicacion, Reloj, ahora_utc
from mirame_publica.dominio.puertos import Almacen, Lectura
from mirame_publica.dominio.reglas import Reglas
from mirame_publica.seguridad.huellas import HuellasContrasena
from mirame_publica.seguridad.sesiones import Sesion, Sesiones
from mirame_publica.servicios.fichas import GRUPO_UNICO, REINTENTOS_POR_CONFLICTO, Fichas

MENSAJE_DENEGADO = (
    "No se pudo entrar. Revisa el enlace y la contraseña. "
    "Después de varios intentos fallidos, el acceso se bloquea unos minutos."
)
MENSAJE_ARCHIVO_NO_ENCONTRADO = "Ese archivo no forma parte de este análisis."


@dataclass(frozen=True)
class SesionAbierta:
    ficha: str  # lo que va en la cookie
    duracion: timedelta


@dataclass(frozen=True)
class Visita:
    """Una sesión válida y la publicación a la que da acceso."""

    publicacion: Publicacion
    sesion: Sesion


class ServicioAcceso:
    def __init__(
        self,
        fichas: Fichas,
        almacen: Almacen,
        huellas: HuellasContrasena,
        sesiones: Sesiones,
        reglas: Reglas,
        reloj: Reloj = ahora_utc,
    ) -> None:
        self._fichas = fichas
        self._almacen = almacen
        self._huellas = huellas
        self._sesiones = sesiones
        self._reglas = reglas
        self._reloj = reloj

    async def _visible(self, publicacion_id: str) -> Publicacion | None:
        """La publicación, solo si está activa y no ha caducado."""
        if not PATRON_CLAVE_FICHA.fullmatch(publicacion_id):
            return None
        guardada = await self._fichas.publicaciones.leer(GRUPO_UNICO, publicacion_id)
        if guardada is None or not guardada.valor.visible(self._reloj()):
            return None
        return guardada.valor

    # --- Entrar -----------------------------------------------------------------------

    async def entrar(self, publicacion_id: str, contrasena: str) -> SesionAbierta:
        """Comprueba la contraseña y abre una sesión. Lanza `AccesoDenegado` sin decir el motivo."""
        publicacion = await self._visible(publicacion_id)
        if publicacion is None:
            # Gasta lo mismo que una comprobación real: la demora no delata qué enlaces existen.
            await asyncio.to_thread(self._huellas.simular, contrasena)
            raise AccesoDenegado(MENSAJE_DENEGADO)

        ahora = self._reloj()
        intentos = await self._fichas.intentos.leer(GRUPO_UNICO, publicacion.id)
        if intentos is not None and intentos.valor.bloqueada(ahora):
            await asyncio.to_thread(self._huellas.simular, contrasena)
            raise AccesoDenegado(MENSAJE_DENEGADO)

        correcta = await asyncio.to_thread(self._huellas.verificar, publicacion.huella_contrasena, contrasena)
        if not correcta:
            await self._anotar_fallo(publicacion.id)
            raise AccesoDenegado(MENSAJE_DENEGADO)

        if intentos is not None:
            await self._fichas.intentos.borrar(GRUPO_UNICO, publicacion.id)
        # La sesión nunca dura más que la publicación.
        vence = min(ahora + timedelta(hours=publicacion.sesion_horas), publicacion.caduca)
        sesion = Sesion(publicacion=publicacion.id, version=publicacion.version_sesiones, vence=vence)
        return SesionAbierta(ficha=self._sesiones.emitir(sesion), duracion=vence - ahora)

    async def _anotar_fallo(self, publicacion_id: str) -> None:
        """Suma un intento fallido; al llegar al máximo, bloquea la publicación por un rato.

        El contador vive en el catálogo: no se reinicia cuando el servicio se apaga
        y vale para todas las réplicas.
        """
        for _ in range(REINTENTOS_POR_CONFLICTO):
            ahora = self._reloj()
            guardada = await self._fichas.intentos.leer(GRUPO_UNICO, publicacion_id)
            fallidos = (guardada.valor.fallidos if guardada is not None else 0) + 1
            if fallidos >= self._reglas.intentos_maximos:
                nuevo = Intentos(publicacion=publicacion_id, fallidos=0, bloqueada_hasta=ahora + self._reglas.bloqueo)
            else:
                nuevo = Intentos(publicacion=publicacion_id, fallidos=fallidos)
            try:
                if guardada is None:
                    await self._fichas.intentos.crear(nuevo)
                else:
                    await self._fichas.intentos.reemplazar(guardada, nuevo)
            except FichaYaExiste, ConflictoDeVersion:
                continue  # otra petición anotó a la vez: se lee de nuevo y se suma sobre eso
            return

    # --- Ver --------------------------------------------------------------------------

    async def visita(self, publicacion_id: str, ficha_sesion: str | None) -> Visita | None:
        """La visita, si la cookie trae una sesión vigente para esa publicación."""
        sesion = self._sesiones.leer(ficha_sesion)
        if sesion is None or sesion.publicacion != publicacion_id:
            return None
        publicacion = await self._visible(publicacion_id)
        # Si la contraseña cambió, las sesiones anteriores dejan de valer.
        if publicacion is None or publicacion.version_sesiones != sesion.version:
            return None
        return Visita(publicacion=publicacion, sesion=sesion)

    def _archivo(self, visita: Visita, nombre: str) -> Archivo:
        archivo = visita.publicacion.archivos.get(nombre)
        if archivo is None:
            raise NoEncontrado(MENSAJE_ARCHIVO_NO_ENCONTRADO)
        return archivo

    async def abrir_principal(self, visita: Visita) -> Lectura:
        """El reporte, para entregarlo a través del servicio."""
        return await self._almacen.leer(self._archivo(visita, self._reglas.archivo_principal).objeto)

    def es_principal(self, nombre: str) -> bool:
        return nombre == self._reglas.archivo_principal

    async def enlace_temporal(self, visita: Visita, nombre: str) -> str:
        """Un enlace directo al almacén para ese archivo. Vence, como mucho, cuando vence la sesión."""
        archivo = self._archivo(visita, nombre)
        vigencia = self._vigencia_enlace(visita.sesion.vence)
        return await self._almacen.enlace_lectura(archivo.objeto, vigencia)

    def _vigencia_enlace(self, vence_sesion: datetime) -> timedelta:
        restante = vence_sesion - self._reloj()
        tope = self._reglas.vigencia_enlace_lectura
        return min(restante, tope) if tope is not None else restante
