"""El comando de administración."""

from pathlib import Path

import pytest

from mirame_publica.cli import principal

from .conftest import CLAVE_SESIONES_PRUEBA, URL_PRUEBA


@pytest.fixture
def entorno_local(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    variables = {
        "URL_PUBLICA": URL_PRUEBA,
        "CLAVE_SESIONES": CLAVE_SESIONES_PRUEBA,
        "ALMACEN": "local",
        "ALMACEN_LOCAL_CARPETA": str(tmp_path / "archivos"),
        "CATALOGO": "local",
        "CATALOGO_LOCAL_CARPETA": str(tmp_path / "fichas"),
    }
    for nombre, valor in variables.items():
        monkeypatch.setenv(f"MIRAME_PUBLICA_{nombre}", valor)


def test_generar_clave_no_necesita_configuracion(capsys: pytest.CaptureFixture[str]) -> None:
    assert principal(["generar-clave"]) == 0
    primera = capsys.readouterr().out.strip()
    principal(["generar-clave"])
    assert len(primera) >= 32 and primera != capsys.readouterr().out.strip()


def test_sin_configuracion_explica_que_falta(capsys: pytest.CaptureFixture[str]) -> None:
    assert principal(["publicadores", "listar"]) == 1
    assert "MIRAME_PUBLICA_URL_PUBLICA: falta" in capsys.readouterr().err


def test_alta_lista_y_revocacion_de_publicadores(entorno_local: None, capsys: pytest.CaptureFixture[str]) -> None:
    assert principal(["preparar"]) == 0
    assert principal(["publicadores", "listar"]) == 0
    assert "No hay publicadores" in capsys.readouterr().out

    assert principal(["publicadores", "crear", "Ana Pérez", "--max-publicaciones", "3"]) == 0
    salida = capsys.readouterr().out
    clave = next(linea.split()[-1] for linea in salida.splitlines() if "Clave:" in linea)
    identificador = clave.split("_")[1]
    assert clave.startswith("mp_") and URL_PRUEBA in salida

    principal(["publicadores", "listar"])
    lista = capsys.readouterr().out
    assert identificador in lista and "Ana Pérez" in lista and "activo" in lista
    assert clave not in lista, "la clave solo se ve al crearla"

    assert principal(["publicadores", "revocar", identificador]) == 0
    capsys.readouterr()
    principal(["publicadores", "listar"])
    assert "revocado" in capsys.readouterr().out
    assert principal(["publicadores", "revocar", "no-existe"]) == 1


def test_limpiar_y_configuracion(entorno_local: None, capsys: pytest.CaptureFixture[str]) -> None:
    assert principal(["limpiar"]) == 0
    assert "Limpieza terminada: 0 publicaciones" in capsys.readouterr().out
    assert principal(["configuracion"]) == 0
    salida = capsys.readouterr().out
    assert "MIRAME_PUBLICA_CLAVE_SESIONES=(secreto)" in salida and CLAVE_SESIONES_PRUEBA not in salida
    assert "MIRAME_PUBLICA_CADUCIDAD_DIAS=90" in salida
