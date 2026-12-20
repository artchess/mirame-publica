# `tests/`: las pruebas

```bash
uv run pytest            # todo, con las estrategias local
uv run ruff check .      # estilo
```

| Archivo | Qué prueba |
|---|---|
| [`contrato/`](contrato/README.md) | Que cada almacén y cada catálogo cumplen la misma interfaz |
| [`test_api.py`](test_api.py) | El servicio de punta a punta, por HTTP: publicar, ver, actualizar, despublicar, bloqueos y caducidad |
| [`test_azure.py`](test_azure.py) | El servicio completo con los adaptadores de Azure, y la firma con identidad administrada |
| [`test_limpieza.py`](test_limpieza.py) | Lo caducado, lo que quedó a medias y los archivos sueltos |
| [`test_config.py`](test_config.py) | Variables obligatorias, valores por defecto y mensajes cuando falta algo |
| [`test_seguridad.py`](test_seguridad.py) | Huellas, claves de publicador, fichas firmadas y sesiones |
| [`test_cli.py`](test_cli.py) | El comando de administración |

[`conftest.py`](conftest.py) trae un reloj que se puede adelantar y un servicio en marcha con las estrategias `local`. Las pruebas no dependen de las variables de entorno de quien las corre.

## Probar también contra Azure

Las pruebas de Azure corren contra el emulador Azurite y se omiten si no está. Para incluirlas:

```bash
docker compose --profile azurite up -d azurite
export MIRAME_PUBLICA_PRUEBAS_AZURITE='<la cadena de conexión del emulador, está en .env.example>'
uv run pytest
```

Lo único que el emulador no puede probar es el permiso por rol de la identidad administrada. Eso se comprueba en Azure, al desplegar.
