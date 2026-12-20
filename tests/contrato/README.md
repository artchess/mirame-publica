# `tests/contrato/`: las pruebas de contrato

Un mismo conjunto de pruebas que corre contra cada implementación. Comprueban que `local` y Azure se comportan igual, y que una tercera que se agregue después también.

| Archivo | Interfaz | Implementaciones |
|---|---|---|
| [`test_almacen.py`](test_almacen.py) | `Almacen` | `local`, `azure_blob` |
| [`test_catalogo.py`](test_catalogo.py) | `Catalogo` | `local`, `azure_tablas` |

[`conftest.py`](conftest.py) arma cada implementación. Las de Azure usan el emulador Azurite y se omiten si no está disponible (ver [`../README.md`](../README.md)).

Para agregar una implementación, se suma a `IMPLEMENTACIONES` en `conftest.py` y se le enseña a las dos piezas auxiliares, `subir` y `descargar`, cómo seguir sus enlaces.
