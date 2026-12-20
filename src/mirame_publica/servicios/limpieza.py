"""Limpieza: borra lo caducado, lo retirado a medias y los restos de subidas abandonadas.

Se corre con `mirame-publica limpiar`, a mano o como trabajo programado. Se puede
repetir sin riesgo: cada paso deja las cosas en un estado que el siguiente entiende.
"""

from dataclasses import dataclass

from mirame_publica.dominio.modelos import (
    PATRON_CLAVE_FICHA,
    PREFIJO_PUBLICACIONES,
    EstadoPublicacion,
    Publicacion,
    Reloj,
    ahora_utc,
    publicacion_de_objeto,
)
from mirame_publica.dominio.puertos import Almacen
from mirame_publica.dominio.reglas import Reglas
from mirame_publica.servicios.fichas import GRUPO_UNICO, Fichas
from mirame_publica.servicios.publicaciones import borrar_publicacion


@dataclass
class ResumenLimpieza:
    publicaciones_borradas: int = 0
    subidas_borradas: int = 0
    objetos_borrados: int = 0


class ServicioLimpieza:
    def __init__(self, fichas: Fichas, almacen: Almacen, reglas: Reglas, reloj: Reloj = ahora_utc) -> None:
        self._fichas = fichas
        self._almacen = almacen
        self._reglas = reglas
        self._reloj = reloj

    async def limpiar(self) -> ResumenLimpieza:
        resumen = ResumenLimpieza()
        vivas = await self._borrar_publicaciones_vencidas(resumen)
        en_subida = await self._borrar_subidas_abandonadas(vivas, resumen)
        await self._borrar_objetos_sueltos(vivas, en_subida, resumen)
        return resumen

    def _sobra(self, publicacion: Publicacion) -> bool:
        ahora = self._reloj()
        if publicacion.estado is EstadoPublicacion.RETIRADA or publicacion.caducada(ahora):
            return True
        # Se creó pero nunca terminó su primera subida.
        abandonada = ahora - publicacion.creada > self._reglas.subida_abandonada
        return publicacion.estado is EstadoPublicacion.PENDIENTE and abandonada

    async def _borrar_publicaciones_vencidas(self, resumen: ResumenLimpieza) -> dict[str, Publicacion]:
        """Borra las que sobran y devuelve las que quedan, por identificador."""
        todas = [guardada.valor async for guardada in self._fichas.publicaciones.consultar()]
        vivas = {}
        for publicacion in todas:
            if self._sobra(publicacion):
                await borrar_publicacion(self._fichas, self._almacen, publicacion.id)
                resumen.publicaciones_borradas += 1
            else:
                vivas[publicacion.id] = publicacion
        return vivas

    async def _borrar_subidas_abandonadas(self, vivas: dict[str, Publicacion], resumen: ResumenLimpieza) -> set[str]:
        """Borra las subidas viejas o sin publicación. Devuelve los objetos de las subidas que siguen en curso."""
        ahora = self._reloj()
        en_subida: set[str] = set()
        subidas = [guardada.valor async for guardada in self._fichas.subidas.consultar()]
        for subida in subidas:
            vieja = ahora - subida.creada > self._reglas.subida_abandonada
            if subida.publicacion in vivas and not vieja:
                en_subida.update(archivo.objeto for archivo in subida.archivos)
                continue
            for archivo in subida.archivos:
                if archivo.subir:
                    await self._almacen.descartar_subida(archivo.objeto)
            await self._fichas.subidas.borrar(subida.publicacion, subida.id)
            resumen.subidas_borradas += 1
        return en_subida

    async def _borrar_objetos_sueltos(
        self, vivas: dict[str, Publicacion], en_subida: set[str], resumen: ResumenLimpieza
    ) -> None:
        """Borra los archivos que ninguna publicación ni subida en curso reclama."""
        reclamados = set(en_subida)
        for publicacion in vivas.values():
            reclamados.update(archivo.objeto for archivo in publicacion.archivos.values())
        objetos = [info.objeto async for info in self._almacen.listar(f"{PREFIJO_PUBLICACIONES}/")]
        for objeto in objetos:
            if objeto in reclamados:
                continue
            publicacion_id = publicacion_de_objeto(objeto)
            if publicacion_id is None or not PATRON_CLAVE_FICHA.fullmatch(publicacion_id):
                continue  # no es de este servicio: no se toca
            if await self._reclamado_ahora(publicacion_id, objeto):
                continue  # alguien lo confirmó mientras corría la limpieza
            await self._almacen.borrar(objeto)
            resumen.objetos_borrados += 1

    async def _reclamado_ahora(self, publicacion_id: str, objeto: str) -> bool:
        """Vuelve a leer las fichas: la lista de arriba pudo quedar vieja durante la limpieza."""
        guardada = await self._fichas.publicaciones.leer(GRUPO_UNICO, publicacion_id)
        if guardada is None:
            return False
        if any(archivo.objeto == objeto for archivo in guardada.valor.archivos.values()):
            return True
        async for subida in self._fichas.subidas.consultar(grupo=publicacion_id):
            if any(archivo.objeto == objeto for archivo in subida.valor.archivos):
                return True
        return False
