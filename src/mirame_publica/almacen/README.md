# `almacen/`: dónde van los archivos

Implementaciones de la interfaz `Almacen` ([`dominio/puertos.py`](../dominio/puertos.py)). Solo guardan `reporte.html` y `video.mp4`, con este nombre:

```
publicaciones/<id de la publicación>/objetos/<sha256>.<extensión>
```

| | [`azure_blob.py`](azure_blob.py) | [`local.py`](local.py) |
|---|---|---|
| Para qué | Producción | Desarrollo, pruebas y un servidor propio con un disco |
| Dónde | Blobs en un contenedor privado | Archivos en una carpeta |
| Subida en partes | Bloques de Blob Storage, con un enlace SAS de solo escritura | Rutas del propio servicio, firmadas con su clave |
| Enlace de lectura | Enlace SAS de solo lectura, para ese archivo | Ruta del propio servicio, firmada |
| Credencial | Identidad administrada; cadena de conexión solo para el emulador | Ninguna |
| Dependencias | El extra `mirame-publica[azure]` | Ninguna |

[`fabrica.py`](fabrica.py) elige una según `MIRAME_PUBLICA_ALMACEN` e importa solo esa.

## Sin llaves en Azure

Con identidad administrada, el almacén le pide a Azure una **clave de delegación** y con ella firma los enlaces temporales. No hay llave de la cuenta en ningún lado. La clave de delegación se guarda en memoria y se reutiliza mientras alcance; Azure no la da por más de 7 días.

## Con el almacén `local`

No hay otro lugar a donde subir, así que los enlaces apuntan a rutas del propio servicio ([`api/almacen_local.py`](../api/almacen_local.py)). Cada parte es una petición corta. Las partes esperan en `<carpeta>/partes/` y al confirmar se unen en `<carpeta>/objetos/`.
