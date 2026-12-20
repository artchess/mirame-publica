# `catalogo/`: dónde van las fichas

Implementaciones de la interfaz `Catalogo` ([`dominio/puertos.py`](../dominio/puertos.py)). Guardan los cuatro tipos de ficha: publicadores, publicaciones, intentos y subidas.

| | [`azure_tablas.py`](azure_tablas.py) | [`local.py`](local.py) |
|---|---|---|
| Para qué | Producción | Desarrollo, pruebas y un servidor propio |
| Dónde | Una tabla por tipo de ficha, en la misma cuenta de almacenamiento | Un archivo JSON por ficha, en una carpeta |
| Condición al guardar | La etiqueta de versión (ETag) que Azure da a cada fila | Un número de versión dentro del archivo |
| Consultas | Filtros de Table Storage | Recorrer la carpeta |
| Credencial | Identidad administrada; cadena de conexión solo para el emulador | Ninguna |
| Dependencias | El extra `mirame-publica[azure]` | Ninguna |

[`fabrica.py`](fabrica.py) elige una según `MIRAME_PUBLICA_CATALOGO` e importa solo esa.

## Cómo queda una ficha

En Azure, cada ficha es una fila: `PartitionKey` es el grupo y `RowKey` la clave. Los datos van como JSON en la columna `datos`, y los campos por los que se consulta (por ejemplo `publicador` y `estado`), cada uno en su columna. Las tablas se llaman `<prefijo><tipo>`: con el prefijo `mirame`, `miramepublicaciones`.

En local, cada ficha es `<carpeta>/<tipo>/<grupo>/<clave>.json`. Un candado de archivo deja escribir a uno a la vez, también entre el servicio y el comando de administración.
