"""La configuración: obligatorias, ajustables y mensajes claros cuando falta algo."""

from datetime import timedelta

import pytest

from mirame_publica.config import Ajustes, ConfiguracionInvalida, cargar_ajustes

MINIMAS_LOCAL = {
    "MIRAME_PUBLICA_URL_PUBLICA": "https://publica.ejemplo/",
    "MIRAME_PUBLICA_CLAVE_SESIONES": "s" * 40,
    "MIRAME_PUBLICA_ALMACEN": "local",
    "MIRAME_PUBLICA_ALMACEN_LOCAL_CARPETA": "./datos/archivos",
    "MIRAME_PUBLICA_CATALOGO": "local",
    "MIRAME_PUBLICA_CATALOGO_LOCAL_CARPETA": "./datos/fichas",
}
MINIMAS_AZURE = {
    "MIRAME_PUBLICA_URL_PUBLICA": "https://publica.ejemplo",
    "MIRAME_PUBLICA_CLAVE_SESIONES": "s" * 40,
    "MIRAME_PUBLICA_ALMACEN": "azure_blob",
    "MIRAME_PUBLICA_ALMACEN_AZURE_URL": "https://cuenta.blob.core.windows.net",
    "MIRAME_PUBLICA_ALMACEN_AZURE_CONTENEDOR": "publicaciones",
    "MIRAME_PUBLICA_CATALOGO": "azure_tablas",
    "MIRAME_PUBLICA_CATALOGO_AZURE_URL": "https://cuenta.table.core.windows.net",
    "MIRAME_PUBLICA_CATALOGO_AZURE_PREFIJO": "mirame",
}


def cargar(monkeypatch: pytest.MonkeyPatch, variables: dict[str, str], **cambios: str | None) -> Ajustes:
    for nombre, valor in {**variables, **cambios}.items():
        if valor is not None:
            monkeypatch.setenv(nombre, valor)
    return cargar_ajustes()


def test_sin_variables_dice_cuales_faltan() -> None:
    with pytest.raises(ConfiguracionInvalida) as error:
        cargar_ajustes()
    for nombre in ("URL_PUBLICA", "CLAVE_SESIONES", "ALMACEN", "CATALOGO"):
        assert f"MIRAME_PUBLICA_{nombre}: falta" in str(error.value)


def test_minimas_con_estrategias_locales_y_valores_por_defecto(monkeypatch: pytest.MonkeyPatch) -> None:
    ajustes = cargar(monkeypatch, MINIMAS_LOCAL)
    assert ajustes.url_publica == "https://publica.ejemplo", "sin la barra final"
    assert ajustes.conexion_segura and not ajustes.usa_azure
    assert (ajustes.puerto, ajustes.documentacion, ajustes.azure_credencial) == (8000, False, "identidad")
    assert ajustes.archivos_permitidos == ("reporte.html", "video.mp4")
    reglas = ajustes.reglas()
    assert (reglas.sesion, reglas.sesion_maxima) == (timedelta(hours=8), timedelta(hours=24))
    assert (reglas.caducidad, reglas.caducidad_maxima) == (timedelta(days=90), timedelta(days=365))
    assert (reglas.intentos_maximos, reglas.bloqueo) == (5, timedelta(minutes=15))
    assert reglas.tamano_parte == 8 * 1024 * 1024
    assert reglas.max_bytes_por_publicacion == 600 * 1024 * 1024
    assert reglas.vigencia_enlace_lectura is None, "sin valor: dura lo que la sesión"
    assert reglas.enlace("abc") == "https://publica.ejemplo/p/abc"


def test_las_listas_se_escriben_separadas_por_comas(monkeypatch: pytest.MonkeyPatch) -> None:
    ajustes = cargar(
        monkeypatch,
        MINIMAS_LOCAL,
        MIRAME_PUBLICA_ARCHIVOS_PERMITIDOS="reporte.html, video.mp4 ,resumen.json",
        MIRAME_PUBLICA_ARCHIVOS_OBLIGATORIOS="reporte.html",
    )
    assert ajustes.archivos_permitidos == ("reporte.html", "video.mp4", "resumen.json")
    assert ajustes.reglas().archivos_obligatorios == frozenset({"reporte.html"})


def test_azure_con_identidad_no_lleva_llaves(monkeypatch: pytest.MonkeyPatch) -> None:
    ajustes = cargar(monkeypatch, MINIMAS_AZURE, MIRAME_PUBLICA_AZURE_ID_CLIENTE="0000-1111")
    assert ajustes.usa_azure and ajustes.azure_cadena_conexion is None


def test_azurite_con_cadena_no_exige_direcciones(monkeypatch: pytest.MonkeyPatch) -> None:
    ajustes = cargar(
        monkeypatch,
        MINIMAS_AZURE,
        MIRAME_PUBLICA_ALMACEN_AZURE_URL=None,
        MIRAME_PUBLICA_CATALOGO_AZURE_URL=None,
        MIRAME_PUBLICA_AZURE_CREDENCIAL="cadena",
        MIRAME_PUBLICA_AZURE_CADENA_CONEXION="UseDevelopmentStorage=true",
    )
    assert ajustes.azure_credencial == "cadena"


@pytest.mark.parametrize(
    ("base", "cambios", "fragmento"),
    [
        (MINIMAS_LOCAL, {"MIRAME_PUBLICA_ALMACEN_LOCAL_CARPETA": None}, "MIRAME_PUBLICA_ALMACEN_LOCAL_CARPETA"),
        (MINIMAS_LOCAL, {"MIRAME_PUBLICA_CATALOGO_LOCAL_CARPETA": None}, "MIRAME_PUBLICA_CATALOGO_LOCAL_CARPETA"),
        (MINIMAS_AZURE, {"MIRAME_PUBLICA_ALMACEN_AZURE_URL": None}, "MIRAME_PUBLICA_ALMACEN_AZURE_URL"),
        (MINIMAS_AZURE, {"MIRAME_PUBLICA_ALMACEN_AZURE_CONTENEDOR": None}, "MIRAME_PUBLICA_ALMACEN_AZURE_CONTENEDOR"),
        (MINIMAS_AZURE, {"MIRAME_PUBLICA_CATALOGO_AZURE_PREFIJO": None}, "MIRAME_PUBLICA_CATALOGO_AZURE_PREFIJO"),
        (MINIMAS_AZURE, {"MIRAME_PUBLICA_AZURE_CREDENCIAL": "cadena"}, "MIRAME_PUBLICA_AZURE_CADENA_CONEXION"),
        (MINIMAS_AZURE, {"MIRAME_PUBLICA_CATALOGO_AZURE_PREFIJO": "con-guion"}, "letras y números"),
        (MINIMAS_AZURE, {"MIRAME_PUBLICA_SESION_HORAS_MAXIMO": "200"}, "168"),
        (MINIMAS_LOCAL, {"MIRAME_PUBLICA_ALMACEN": "s3"}, "'azure_blob' o 'local'"),
        (MINIMAS_LOCAL, {"MIRAME_PUBLICA_CLAVE_SESIONES": "corta"}, "al menos 32"),
        (MINIMAS_LOCAL, {"MIRAME_PUBLICA_URL_PUBLICA": "publica.ejemplo"}, "http o https"),
        (MINIMAS_LOCAL, {"MIRAME_PUBLICA_PUERTO": "ochenta"}, "número entero"),
        (MINIMAS_LOCAL, {"MIRAME_PUBLICA_INTENTOS_MAXIMOS": "0"}, "mayor que 0"),
        (MINIMAS_LOCAL, {"MIRAME_PUBLICA_SESION_HORAS": "30"}, "MIRAME_PUBLICA_SESION_HORAS_MAXIMO"),
        (MINIMAS_LOCAL, {"MIRAME_PUBLICA_CADUCIDAD_DIAS": "400"}, "MIRAME_PUBLICA_CADUCIDAD_DIAS_MAXIMO"),
        (MINIMAS_LOCAL, {"MIRAME_PUBLICA_ARCHIVOS_OBLIGATORIOS": "reporte.html,otro.txt"}, "ARCHIVOS_PERMITIDOS"),
        (MINIMAS_LOCAL, {"MIRAME_PUBLICA_ARCHIVO_PRINCIPAL": "indice.html"}, "ARCHIVO_PRINCIPAL"),
        (MINIMAS_LOCAL, {"MIRAME_PUBLICA_ARCHIVOS_PERMITIDOS": "../secreto"}, "no es un nombre de archivo válido"),
    ],
)
def test_configuracion_invalida(
    monkeypatch: pytest.MonkeyPatch, base: dict[str, str], cambios: dict[str, str | None], fragmento: str
) -> None:
    variables = {nombre: valor for nombre, valor in base.items() if cambios.get(nombre, "") is not None}
    with pytest.raises(ConfiguracionInvalida) as error:
        cargar(monkeypatch, variables, **{nombre: valor for nombre, valor in cambios.items() if valor is not None})
    assert fragmento in str(error.value)


def test_describir_oculta_los_secretos(monkeypatch: pytest.MonkeyPatch) -> None:
    ajustes = cargar(
        monkeypatch,
        MINIMAS_AZURE,
        MIRAME_PUBLICA_AZURE_CREDENCIAL="cadena",
        MIRAME_PUBLICA_AZURE_CADENA_CONEXION="AccountKey=muy-secreta",
    )
    descripcion = ajustes.describir()
    assert descripcion["MIRAME_PUBLICA_CLAVE_SESIONES"] == "(secreto)"
    assert descripcion["MIRAME_PUBLICA_AZURE_CADENA_CONEXION"] == "(secreto)"
    assert descripcion["MIRAME_PUBLICA_CADUCIDAD_DIAS"] == "90"
    assert descripcion["MIRAME_PUBLICA_ARCHIVOS_PERMITIDOS"] == "reporte.html,video.mp4"
    assert "muy-secreta" not in str(descripcion) and "ssss" not in str(descripcion)
    assert "muy-secreta" not in repr(ajustes)
