# `dominio/`: los modelos, las reglas y las interfaces

El centro del servicio. No importa nada de HTTP ni de un proveedor de nube.

| Módulo | Qué contiene |
|---|---|
| [`modelos.py`](modelos.py) | Las fichas (`Publicador`, `Publicacion`, `Intentos`, `Subida`), el plan de subida y las funciones puras: cortar un archivo en partes y nombrar un objeto por su huella |
| [`puertos.py`](puertos.py) | Las dos interfaces de almacenamiento: `Almacen` (archivos) y `Catalogo` (fichas) |
| [`reglas.py`](reglas.py) | `Reglas`: los límites y tiempos que aplican los servicios. Sus valores llegan de la configuración |
| [`errores.py`](errores.py) | Los errores del dominio. La capa `api/` los traduce a respuestas HTTP |

## Las dos interfaces

**`Almacen`** guarda archivos. Tiene tres grupos de operaciones:

| Grupo | Operaciones | Para qué |
|---|---|---|
| Objetos | `info`, `listar`, `leer`, `borrar` | Comprobar lo subido, entregar el reporte, despublicar |
| Subidas | `enlaces_subida`, `partes_recibidas`, `confirmar_subida`, `descartar_subida` | Que la app suba directo al almacén, en partes, y pueda reanudar |
| Enlaces | `enlace_lectura` | Que el navegador vea el video directo |

**`Catalogo`** guarda fichas. Tiene cinco operaciones: `leer`, `crear`, `reemplazar` (con la condición de que nadie haya cambiado la ficha), `borrar` y `consultar` (por tipo, grupo y campos iguales a un valor).

Las dos interfaces son a propósito pequeñas: lo mínimo que cualquier proveedor puede cumplir.

## Las cuatro fichas

| Ficha | Clave | Qué lleva |
|---|---|---|
| `Publicador` | Su identificador | Nombre, huella de la clave, fecha de alta, límites propios y si está revocado |
| `Publicacion` | Su identificador | Título, dueño, huella de la contraseña, estado, fechas, caducidad y los archivos vigentes |
| `Intentos` | El identificador de la publicación | Contraseñas fallidas y hasta cuándo está bloqueada |
| `Subida` | Publicación e identificador de la subida | Qué archivos se declararon y cuáles hay que subir |

Una publicación pasa por tres estados: `pendiente` (creada, sin archivos confirmados), `activa` y `retirada` (despublicada; falta terminar de borrar).
