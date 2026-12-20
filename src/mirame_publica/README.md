# `mirame_publica`: el código del servicio

El código se separa en capas. Cada capa solo conoce a la de abajo.

![Capas del paquete](../../docs/img/02-componentes.svg)

| Dónde | Qué contiene | Regla |
|---|---|---|
| [`api/`](api/README.md) | Las rutas HTTP de FastAPI | Sin lógica: valida la entrada y delega |
| [`servicios/`](servicios/README.md) | Los casos de uso: publicar, dar acceso, limpiar | No sabe de HTTP ni de Azure |
| [`dominio/`](dominio/README.md) | Los modelos, las reglas y las dos interfaces de almacenamiento | No importa nada de HTTP ni de un proveedor |
| [`almacen/`](almacen/README.md) | Dónde van los archivos: `azure_blob` y `local` | Implementa la interfaz `Almacen` |
| [`catalogo/`](catalogo/README.md) | Dónde van las fichas: `azure_tablas` y `local` | Implementa la interfaz `Catalogo` |
| [`seguridad/`](seguridad/README.md) | Huellas, claves de publicador, fichas firmadas y sesiones | |
| [`plantillas/`](plantillas/README.md) | La página que pide la contraseña | |

Y cuatro módulos sueltos:

| Módulo | Qué hace |
|---|---|
| [`config.py`](config.py) | La clase `Ajustes`. Es el único lugar que lee variables de entorno y el único con valores por defecto |
| [`principal.py`](principal.py) | Arma la aplicación: lee `Ajustes`, elige almacén y catálogo, y se los entrega a los servicios |
| [`cli.py`](cli.py) | El comando `mirame-publica`. Usa los mismos servicios que la API |
| [`azure_comun.py`](azure_comun.py) | Con qué credencial entran los dos adaptadores de Azure |

## Cómo viaja una petición

`POST /api/v1/publicaciones`, por ejemplo:

1. [`api/publicador.py`](api/publicador.py) valida el JSON y pide el publicador de la petición.
2. [`servicios/publicadores.py`](servicios/publicadores.py) comprueba la clave contra su ficha.
3. [`servicios/publicaciones.py`](servicios/publicaciones.py) aplica las reglas, guarda la ficha y arma el plan de subida.
4. Para eso usa las interfaces `Catalogo` y `Almacen`, sin saber qué implementación hay detrás.

## Cómo se cambia el almacenamiento

Los servicios trabajan solo contra las interfaces de [`dominio/puertos.py`](dominio/puertos.py). Qué implementación se usa lo deciden dos variables de entorno, y solo se importa la elegida:

| Variable | Fábrica | Implementaciones |
|---|---|---|
| `MIRAME_PUBLICA_ALMACEN` | [`almacen/fabrica.py`](almacen/fabrica.py) | `azure_blob`, `local` |
| `MIRAME_PUBLICA_CATALOGO` | [`catalogo/fabrica.py`](catalogo/fabrica.py) | `azure_tablas`, `local` |

Para agregar otra (por ejemplo `s3`): una clase que implemente la interfaz, un caso en la fábrica, el valor nuevo en `Ajustes` y la implementación en los parámetros de las pruebas de contrato.
