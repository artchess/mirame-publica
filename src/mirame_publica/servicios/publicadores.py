"""Publicadores: quién puede publicar.

Una clave de publicador es `mp_<id>_<secreto>`. El servicio guarda solo la huella
del secreto: sirve para comprobar una clave, no para reconstruirla.
"""

from mirame_publica.dominio.errores import DatosInvalidos, FichaYaExiste, NoAutorizado, NoEncontrado
from mirame_publica.dominio.modelos import PATRON_CLAVE_FICHA, Publicador, Reloj, ahora_utc
from mirame_publica.dominio.reglas import Reglas
from mirame_publica.seguridad.huellas import ClavePublicador, misma_huella
from mirame_publica.servicios.fichas import GRUPO_UNICO, Fichas

MENSAJE_NO_AUTORIZADO = "La clave de publicador falta, no es válida o fue revocada."
INTENTOS_ID_UNICO = 5


class ServicioPublicadores:
    def __init__(self, fichas: Fichas, reglas: Reglas, reloj: Reloj = ahora_utc) -> None:
        self._fichas = fichas
        self._reglas = reglas
        self._reloj = reloj

    async def crear(
        self,
        nombre: str,
        *,
        max_publicaciones: int | None = None,
        max_mb_por_publicacion: int | None = None,
    ) -> tuple[Publicador, str]:
        """Da de alta a un publicador. Devuelve su ficha y la clave, que no se puede volver a ver."""
        nombre = nombre.strip()
        if not nombre:
            raise DatosInvalidos("El publicador necesita un nombre.")
        for _ in range(INTENTOS_ID_UNICO):
            clave = ClavePublicador.nueva(self._reglas.publicador_id_bytes, self._reglas.publicador_secreto_bytes)
            publicador = Publicador(
                id=clave.id,
                nombre=nombre,
                huella_clave=clave.huella(),
                creado=self._reloj(),
                max_publicaciones=max_publicaciones,
                max_mb_por_publicacion=max_mb_por_publicacion,
            )
            try:
                await self._fichas.publicadores.crear(publicador)
            except FichaYaExiste:
                continue  # el identificador aleatorio ya estaba en uso: se genera otro
            return publicador, str(clave)
        raise DatosInvalidos("No se pudo generar un identificador libre. Sube MIRAME_PUBLICA_PUBLICADOR_ID_BYTES.")

    async def listar(self) -> list[Publicador]:
        publicadores = [guardada.valor async for guardada in self._fichas.publicadores.consultar()]
        return sorted(publicadores, key=lambda publicador: publicador.creado)

    async def revocar(self, publicador_id: str) -> Publicador:
        """Revoca la clave. Vale desde la siguiente petición: el servicio lee la ficha cada vez."""
        if not PATRON_CLAVE_FICHA.fullmatch(publicador_id):
            raise NoEncontrado("No hay un publicador con ese identificador.")
        ahora = self._reloj()
        publicador = await self._fichas.publicadores.cambiar(
            GRUPO_UNICO,
            publicador_id,
            lambda actual: None if actual.revocado else actual.model_copy(update={"revocado": ahora}),
        )
        if publicador is None:
            raise NoEncontrado("No hay un publicador con ese identificador.")
        return publicador

    async def autenticar(self, clave_presentada: str | None) -> Publicador:
        """El publicador dueño de la clave. Lanza `NoAutorizado` sin decir qué falló."""
        clave = ClavePublicador.leer(clave_presentada or "")
        if clave is None or not PATRON_CLAVE_FICHA.fullmatch(clave.id):
            raise NoAutorizado(MENSAJE_NO_AUTORIZADO)
        guardada = await self._fichas.publicadores.leer(GRUPO_UNICO, clave.id)
        if guardada is None:
            raise NoAutorizado(MENSAJE_NO_AUTORIZADO)
        publicador = guardada.valor
        if not misma_huella(publicador.huella_clave, clave.huella()) or publicador.revocado is not None:
            raise NoAutorizado(MENSAJE_NO_AUTORIZADO)
        return publicador
