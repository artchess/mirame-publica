"""Publicaciones: crear, subir, actualizar, cambiar y retirar. Lo que hace quien publica."""

import asyncio
from collections.abc import Callable, Sequence
from datetime import datetime, timedelta

from mirame_publica.dominio.errores import (
    Conflicto,
    ConflictoDeVersion,
    DatosInvalidos,
    FichaYaExiste,
    LimiteExcedido,
    NoEncontrado,
    SubidaIncompleta,
)
from mirame_publica.dominio.modelos import (
    PATRON_CLAVE_FICHA,
    PATRON_SHA256,
    Archivo,
    ArchivoDeclarado,
    ArchivoEnSubida,
    ArchivoPlan,
    EstadoPublicacion,
    PartePlan,
    PlanSubida,
    Publicacion,
    Publicador,
    Reloj,
    Subida,
    ahora_utc,
    dividir_en_partes,
    nombre_objeto,
    prefijo_objetos,
    tipo_contenido,
)
from mirame_publica.dominio.puertos import Almacen
from mirame_publica.dominio.reglas import Reglas
from mirame_publica.seguridad.huellas import HuellasContrasena, nuevo_id
from mirame_publica.servicios.fichas import GRUPO_UNICO, Fichas

BYTES_POR_MB = 1024 * 1024
INTENTOS_ID_UNICO = 5
MENSAJE_NO_ENCONTRADA = "No hay una publicación tuya con ese identificador."
MENSAJE_SUBIDA_NO_ENCONTRADA = "No hay una subida en curso con ese identificador."


async def borrar_publicacion(fichas: Fichas, almacen: Almacen, publicacion_id: str) -> None:
    """Borra todo lo de una publicación: primero los archivos y al final las fichas.

    Si se corta a la mitad, la ficha de la publicación sigue ahí y se puede repetir.
    """
    subidas = [guardada.valor async for guardada in fichas.subidas.consultar(grupo=publicacion_id)]
    for subida in subidas:
        for archivo in subida.archivos:
            if archivo.subir:
                await almacen.descartar_subida(archivo.objeto)
    objetos = [info.objeto async for info in almacen.listar(prefijo_objetos(publicacion_id))]
    for objeto in objetos:
        await almacen.borrar(objeto)
    for subida in subidas:
        await fichas.subidas.borrar(publicacion_id, subida.id)
    await fichas.intentos.borrar(GRUPO_UNICO, publicacion_id)
    await fichas.publicaciones.borrar(GRUPO_UNICO, publicacion_id)


class ServicioPublicaciones:
    def __init__(
        self,
        fichas: Fichas,
        almacen: Almacen,
        huellas: HuellasContrasena,
        reglas: Reglas,
        reloj: Reloj = ahora_utc,
    ) -> None:
        self._fichas = fichas
        self._almacen = almacen
        self._huellas = huellas
        self._reglas = reglas
        self._reloj = reloj

    # --- Crear, consultar, cambiar, retirar -------------------------------------------

    async def crear(
        self,
        publicador: Publicador,
        *,
        titulo: str,
        contrasena: str,
        archivos: Sequence[ArchivoDeclarado],
        caducidad_dias: int | None = None,
        sesion_horas: int | None = None,
    ) -> tuple[Publicacion, PlanSubida]:
        """Crea la publicación como «pendiente» y devuelve el plan de su primera subida."""
        titulo = self._titulo(titulo)
        self._validar_contrasena(contrasena)
        self._validar_archivos(publicador, archivos)
        await self._validar_cupo(publicador)

        ahora = self._reloj()
        huella = await asyncio.to_thread(self._huellas.calcular, contrasena)
        publicacion = None
        for _ in range(INTENTOS_ID_UNICO):
            candidata = Publicacion(
                id=nuevo_id(self._reglas.id_bytes),
                publicador=publicador.id,
                titulo=titulo,
                huella_contrasena=huella,
                estado=EstadoPublicacion.PENDIENTE,
                creada=ahora,
                actualizada=ahora,
                caduca=self._caduca(ahora, caducidad_dias),
                sesion_horas=self._sesion_horas(sesion_horas),
            )
            try:
                await self._fichas.publicaciones.crear(candidata)
            except FichaYaExiste:
                continue
            publicacion = candidata
            break
        if publicacion is None:
            raise Conflicto("No se pudo generar un identificador libre. Intenta de nuevo.")

        subida = await self._crear_subida(publicacion, archivos)
        return publicacion, await self._plan(subida)

    async def listar(self, publicador: Publicador) -> list[Publicacion]:
        publicaciones = [
            guardada.valor
            async for guardada in self._fichas.publicaciones.consultar(publicador=publicador.id)
            if guardada.valor.estado is not EstadoPublicacion.RETIRADA
        ]
        return sorted(publicaciones, key=lambda publicacion: publicacion.creada, reverse=True)

    async def obtener(self, publicador: Publicador, publicacion_id: str) -> Publicacion:
        """La publicación, si es de ese publicador. Si es de otro, responde igual que si no existiera."""
        if not PATRON_CLAVE_FICHA.fullmatch(publicacion_id):
            raise NoEncontrado(MENSAJE_NO_ENCONTRADA)
        guardada = await self._fichas.publicaciones.leer(GRUPO_UNICO, publicacion_id)
        if (
            guardada is None
            or guardada.valor.publicador != publicador.id
            or guardada.valor.estado is EstadoPublicacion.RETIRADA
        ):
            raise NoEncontrado(MENSAJE_NO_ENCONTRADA)
        return guardada.valor

    async def modificar(
        self,
        publicador: Publicador,
        publicacion_id: str,
        *,
        titulo: str | None = None,
        contrasena: str | None = None,
        caducidad_dias: int | None = None,
        sesion_horas: int | None = None,
    ) -> Publicacion:
        """Cambia el título, la contraseña, la caducidad o la duración de la sesión. El enlace no cambia."""
        await self.obtener(publicador, publicacion_id)
        ahora = self._reloj()
        cambios: dict[str, object] = {"actualizada": ahora}
        if titulo is not None:
            cambios["titulo"] = self._titulo(titulo)
        if caducidad_dias is not None:
            cambios["caduca"] = self._caduca(ahora, caducidad_dias)
        if sesion_horas is not None:
            cambios["sesion_horas"] = self._sesion_horas(sesion_horas)
        if contrasena is not None:
            self._validar_contrasena(contrasena)
            cambios["huella_contrasena"] = await asyncio.to_thread(self._huellas.calcular, contrasena)

        def aplicar(actual: Publicacion) -> Publicacion:
            if actual.estado is EstadoPublicacion.RETIRADA:
                raise NoEncontrado(MENSAJE_NO_ENCONTRADA)
            extra = {"version_sesiones": actual.version_sesiones + 1} if contrasena is not None else {}
            return actual.model_copy(update={**cambios, **extra})

        publicacion = await self._cambiar(publicacion_id, aplicar)
        if contrasena is not None:
            # Contraseña nueva: el bloqueo por intentos fallidos con la anterior ya no aplica.
            await self._fichas.intentos.borrar(GRUPO_UNICO, publicacion_id)
        return publicacion

    async def retirar(self, publicador: Publicador, publicacion_id: str) -> None:
        """Despublica: el enlace deja de funcionar desde el primer paso, y después se borra todo."""
        await self.obtener(publicador, publicacion_id)
        await self._cambiar(
            publicacion_id,
            lambda actual: actual.model_copy(update={"estado": EstadoPublicacion.RETIRADA}),
        )
        await borrar_publicacion(self._fichas, self._almacen, publicacion_id)

    def limites(self, publicador: Publicador) -> dict[str, object]:
        """Lo que el servicio acepta de este publicador: tiempos, tamaños y archivos."""
        reglas = self._reglas
        return {
            "contrasena_minima": reglas.contrasena_minima,
            "caducidad_dias": reglas.caducidad.days,
            "caducidad_dias_maximo": reglas.caducidad_maxima.days,
            "sesion_horas": int(reglas.sesion / timedelta(hours=1)),
            "sesion_horas_maximo": int(reglas.sesion_maxima / timedelta(hours=1)),
            "max_mb_por_publicacion": self._tope_bytes(publicador) // BYTES_POR_MB,
            "max_publicaciones": publicador.max_publicaciones or reglas.max_publicaciones,
            "archivos_obligatorios": sorted(reglas.archivos_obligatorios),
            "archivos_permitidos": sorted(reglas.archivos_permitidos),
        }

    def _tope_bytes(self, publicador: Publicador) -> int:
        if publicador.max_mb_por_publicacion is not None:
            return publicador.max_mb_por_publicacion * BYTES_POR_MB
        return self._reglas.max_bytes_por_publicacion

    # --- Subidas ----------------------------------------------------------------------

    async def iniciar_subida(
        self, publicador: Publicador, publicacion_id: str, archivos: Sequence[ArchivoDeclarado]
    ) -> PlanSubida:
        """Empieza una actualización. El plan solo pide subir los archivos que cambiaron."""
        publicacion = await self.obtener(publicador, publicacion_id)
        self._validar_archivos(publicador, archivos)
        subida = await self._crear_subida(publicacion, archivos)
        return await self._plan(subida)

    async def plan_de_subida(self, publicador: Publicador, publicacion_id: str, subida_id: str) -> PlanSubida:
        """Para reanudar: qué partes ya llegaron, y enlaces nuevos para las que faltan."""
        publicacion = await self.obtener(publicador, publicacion_id)
        return await self._plan(await self._subida(publicacion.id, subida_id))

    async def confirmar_subida(self, publicador: Publicador, publicacion_id: str, subida_id: str) -> Publicacion:
        """Une las partes, comprueba tamaños y pone los archivos nuevos como vigentes, en una sola escritura."""
        publicacion = await self.obtener(publicador, publicacion_id)
        subida = await self._subida(publicacion.id, subida_id)

        for archivo in subida.archivos:
            existente = await self._almacen.info(archivo.objeto)
            if existente is not None and existente.tamano == archivo.tamano:
                continue
            if not archivo.subir:
                raise Conflicto("La publicación cambió mientras subías. Empieza la actualización de nuevo.")
            partes = dividir_en_partes(archivo.tamano, self._reglas.tamano_parte)
            info = await self._almacen.confirmar_subida(archivo.objeto, partes, tipo_contenido(archivo.nombre))
            if info.tamano != archivo.tamano:
                raise SubidaIncompleta(f"«{archivo.nombre}» mide {info.tamano} bytes y se declararon {archivo.tamano}.")

        vigentes = {
            archivo.nombre: Archivo(
                nombre=archivo.nombre, sha256=archivo.sha256, tamano=archivo.tamano, objeto=archivo.objeto
            )
            for archivo in subida.archivos
        }
        ahora = self._reloj()
        anteriores: set[str] = set()

        def aplicar(actual: Publicacion) -> Publicacion:
            if actual.estado is EstadoPublicacion.RETIRADA:
                raise NoEncontrado(MENSAJE_NO_ENCONTRADA)
            anteriores.clear()
            anteriores.update(archivo.objeto for archivo in actual.archivos.values())
            return actual.model_copy(
                update={"archivos": vigentes, "estado": EstadoPublicacion.ACTIVA, "actualizada": ahora}
            )

        publicacion = await self._cambiar(publicacion_id, aplicar)

        for objeto in anteriores - {archivo.objeto for archivo in vigentes.values()}:
            await self._almacen.borrar(objeto)
        await self._fichas.subidas.borrar(publicacion.id, subida.id)
        return publicacion

    # --- Piezas internas --------------------------------------------------------------

    async def _cambiar(self, publicacion_id: str, cambio: Callable[[Publicacion], Publicacion | None]) -> Publicacion:
        try:
            publicacion = await self._fichas.publicaciones.cambiar(GRUPO_UNICO, publicacion_id, cambio)
        except ConflictoDeVersion:
            raise Conflicto("Otra operación cambió la publicación al mismo tiempo. Intenta de nuevo.") from None
        if publicacion is None:
            raise NoEncontrado(MENSAJE_NO_ENCONTRADA)
        return publicacion

    async def _subida(self, publicacion_id: str, subida_id: str) -> Subida:
        if not PATRON_CLAVE_FICHA.fullmatch(subida_id):
            raise NoEncontrado(MENSAJE_SUBIDA_NO_ENCONTRADA)
        guardada = await self._fichas.subidas.leer(publicacion_id, subida_id)
        if guardada is None:
            raise NoEncontrado(MENSAJE_SUBIDA_NO_ENCONTRADA)
        return guardada.valor

    async def _crear_subida(self, publicacion: Publicacion, archivos: Sequence[ArchivoDeclarado]) -> Subida:
        en_subida = []
        for archivo in archivos:
            vigente = publicacion.archivos.get(archivo.nombre)
            igual = vigente is not None and vigente.sha256 == archivo.sha256 and vigente.tamano == archivo.tamano
            en_subida.append(
                ArchivoEnSubida(
                    nombre=archivo.nombre,
                    sha256=archivo.sha256,
                    tamano=archivo.tamano,
                    objeto=nombre_objeto(publicacion.id, archivo.sha256, archivo.nombre),
                    subir=not igual,
                )
            )
        subida = Subida(
            id=nuevo_id(self._reglas.id_bytes),
            publicacion=publicacion.id,
            creada=self._reloj(),
            archivos=tuple(en_subida),
        )
        await self._fichas.subidas.crear(subida)
        return subida

    async def _plan(self, subida: Subida) -> PlanSubida:
        vigencia = self._reglas.vigencia_enlace_subida
        planes = []
        for archivo in subida.archivos:
            if not archivo.subir:
                continue
            rangos = dividir_en_partes(archivo.tamano, self._reglas.tamano_parte)
            existente = await self._almacen.info(archivo.objeto)
            if existente is not None and existente.tamano == archivo.tamano:
                pendientes = []  # ya está completo en el almacén
            else:
                recibidas = await self._almacen.partes_recibidas(archivo.objeto)
                pendientes = [rango for rango in rangos if recibidas.get(rango.numero) != rango.tamano]
            enlaces = await self._almacen.enlaces_subida(archivo.objeto, pendientes, vigencia) if pendientes else {}
            planes.append(
                ArchivoPlan(
                    nombre=archivo.nombre,
                    tamano=archivo.tamano,
                    sha256=archivo.sha256,
                    partes=tuple(
                        PartePlan(
                            rango=rango, recibida=rango.numero not in enlaces, instruccion=enlaces.get(rango.numero)
                        )
                        for rango in rangos
                    ),
                )
            )
        return PlanSubida(
            subida=subida.id,
            vence=self._reloj() + vigencia,
            archivos=tuple(planes),
            conservados=tuple(archivo.nombre for archivo in subida.archivos if not archivo.subir),
        )

    # --- Reglas -----------------------------------------------------------------------

    @staticmethod
    def _titulo(titulo: str) -> str:
        titulo = titulo.strip()
        if not titulo:
            raise DatosInvalidos("La publicación necesita un título.")
        return titulo

    def _validar_contrasena(self, contrasena: str) -> None:
        if len(contrasena) < self._reglas.contrasena_minima:
            raise DatosInvalidos(f"La contraseña debe tener al menos {self._reglas.contrasena_minima} caracteres.")

    def _caduca(self, ahora: datetime, dias: int | None) -> datetime:
        if dias is None:
            return ahora + self._reglas.caducidad
        maximo = self._reglas.caducidad_maxima
        if dias < 1 or timedelta(days=dias) > maximo:
            raise DatosInvalidos(f"La caducidad debe estar entre 1 y {maximo.days} días.")
        return ahora + timedelta(days=dias)

    def _sesion_horas(self, horas: int | None) -> int:
        maximo = int(self._reglas.sesion_maxima / timedelta(hours=1))
        if horas is None:
            return int(self._reglas.sesion / timedelta(hours=1))
        if horas < 1 or horas > maximo:
            raise DatosInvalidos(f"La sesión debe durar entre 1 y {maximo} horas.")
        return horas

    def _validar_archivos(self, publicador: Publicador, archivos: Sequence[ArchivoDeclarado]) -> None:
        nombres = [archivo.nombre for archivo in archivos]
        if len(set(nombres)) != len(nombres):
            raise DatosInvalidos("Hay nombres de archivo repetidos.")
        sobran = sorted(set(nombres) - self._reglas.archivos_permitidos)
        if sobran:
            permitidos = ", ".join(sorted(self._reglas.archivos_permitidos))
            raise DatosInvalidos(f"No se admiten estos archivos: {', '.join(sobran)}. Se admiten: {permitidos}.")
        faltan = sorted(self._reglas.archivos_obligatorios - set(nombres))
        if faltan:
            raise DatosInvalidos(f"Faltan archivos obligatorios: {', '.join(faltan)}.")
        for archivo in archivos:
            if archivo.tamano <= 0:
                raise DatosInvalidos(f"«{archivo.nombre}» está vacío.")
            if not PATRON_SHA256.fullmatch(archivo.sha256):
                raise DatosInvalidos(f"La huella SHA-256 de «{archivo.nombre}» no es válida.")
        tope = self._tope_bytes(publicador)
        total = sum(archivo.tamano for archivo in archivos)
        if total > tope:
            raise LimiteExcedido(
                f"La publicación pesa {total / BYTES_POR_MB:.0f} MB y el tope es de {tope / BYTES_POR_MB:.0f} MB."
            )

    async def _validar_cupo(self, publicador: Publicador) -> None:
        tope = publicador.max_publicaciones or self._reglas.max_publicaciones
        if len(await self.listar(publicador)) >= tope:
            raise LimiteExcedido(f"Ya tienes {tope} publicaciones, que es el tope. Despublica alguna para seguir.")
