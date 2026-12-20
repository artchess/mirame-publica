# Mírame Publica: arquitectura

Arquitectura del servicio de publicaciones del [issue #10](https://github.com/jacomv/mirame/issues/10): publicar un análisis de Mírame y compartirlo con un enlace y una contraseña.

**Estado: implementado y desplegado en Azure.** El resumen de las decisiones está en la [sección 16](#16-decisiones). Lo que se comprobó y lo que queda pendiente está en la [sección 17](#17-qué-se-verificó-y-qué-falta). Para usarlo, empieza por el [README](../README.md).

## 1. En corto

- **Qué es.** Un servicio pequeño en la nube que recibe un análisis desde la app de escritorio, lo guarda en un almacén de archivos y lo muestra en cualquier navegador a quien tenga el enlace y la contraseña.
- **Con qué se hace.** FastAPI en un contenedor ligero, desplegado en Azure Container Apps. Los archivos van en Azure Blob Storage y las fichas en tablas de la misma cuenta.
- **Solo se enciende cuando hay tráfico.** El servicio escala a 0 réplicas cuando nadie lo usa. Puede hacerlo porque no guarda nada en memoria ni en disco.
- **Solo entra quien tiene el enlace y la contraseña.** Van por separado: la contraseña nunca forma parte del enlace.
- **Los archivos grandes no pasan por el servicio.** La app sube directo al almacén y el navegador ve el video directo desde el almacén. En ambos casos con enlaces temporales, que el servicio da solo a quien corresponde.
- **El almacenamiento es intercambiable.** Hay dos estrategias, cada una elegida por una variable de entorno: dónde van los archivos (`azure_blob` o `local`) y dónde van las fichas (`azure_tablas` o `local`). El resto del código no sabe cuál está usando.
- **Nada fijo en el código.** Toda la configuración entra por variables de entorno `MIRAME_PUBLICA_*`, leídas en un solo lugar.
- **Proyecto aparte.** Vive en su propio repositorio, `mirame-publica`, con su propio `pyproject.toml`; la app de escritorio está en [Mírame](https://github.com/artchess/mirame). La app de escritorio no gana ninguna dependencia.

## 2. Alcance y decisiones tomadas

| Tema | Decisión |
|---|---|
| Qué se construyó | El servicio de publicaciones, el almacén de archivos, el catálogo de fichas y, en la app de escritorio, los comandos `mirame publicar`, `actualizar` y `despublicar`, la sección «Publicar análisis» de Ajustes y los botones de la Biblioteca |
| Nombre del proyecto | `mirame-publica`: repositorio `mirame-publica`, paquete `mirame_publica`, variables `MIRAME_PUBLICA_*` |
| Marco web | FastAPI |
| Dónde corre | Azure Container Apps, con escala a cero |
| Dónde se guardan los archivos | Azure Blob Storage: solo el reporte y el video |
| Dónde se guardan las fichas | Azure Table Storage, en la misma cuenta: publicadores, publicaciones, intentos y subidas en curso |
| Estrategias intercambiables | Dos, cada una con su variable de entorno: el almacén de archivos (`azure_blob`, `local`) y el catálogo de fichas (`azure_tablas`, `local`). S3 queda como punto de extensión |
| Desarrollo local | Dos caminos, a elegir por variables de entorno. Con las implementaciones `local` (carpeta y archivos JSON), sin depender de Azure ni del emulador. O con los adaptadores de Azure contra el emulador Azurite, para probar el mismo código que corre en la nube |
| Por qué existen las implementaciones `local` | Para que alguien que no usa Azure pueda correr el servicio, y como prueba de que las interfaces no dependen de Azure. Un despliegue en AWS queda fuera de este alcance, pero el diseño lo deja posible |
| Base de datos | Ningún servidor que administrar: las tablas son parte de la cuenta de almacenamiento |
| Claves de publicador | Una fila por publicador en una tabla, administrada con el comando `mirame-publica publicadores` ([sección 9](#9-claves-de-publicador)) |
| Qué se publica | Solo `reporte.html` y `video.mp4` |
| Cómo se entrega el video | Con un enlace temporal directo al almacén, que el servicio da solo a quien tiene sesión y que vence con ella. Entregarlo a través del servicio queda como mejora propuesta, fuera de este alcance ([sección 20](#20-mejoras-propuestas-fuera-de-este-alcance)) |
| Enlace y contraseña | Van por separado: la contraseña nunca forma parte del enlace |
| Registro de imágenes | GHCR, con la imagen pública. La imagen lleva solo código: ninguna configuración ni secreto |
| Acceso a Azure Storage | Con identidad administrada, sin llaves. Ninguna variable de entorno lleva llaves de almacenamiento |
| Secretos | Uno solo: la clave que firma las sesiones. En la nube vive en Azure Key Vault y llega al contenedor como variable de entorno cuando se crea. En local sale de un archivo `.env` que no se sube. Nunca está en la imagen ni en el repositorio |
| Tiempo de acceso | Lo decide quien publica, en cada publicación. Caducidad: hasta cuándo funciona el enlace. Sesión: cuánto dura el acceso después de abrir el enlace y escribir la contraseña. Ambas dentro de los máximos del servicio |

## 3. Vista general

![Vista general: quién habla con quién](img/01-vista-general.svg)

Hay tres personas y tres piezas en la nube:

| Quién | Qué usa | Qué hace |
|---|---|---|
| Quien publica | La app Mírame de escritorio | Sube un análisis, lo actualiza o lo retira |
| Quien evalúa | Cualquier navegador | Abre el enlace, escribe la contraseña y ve el reporte con su video |
| Quien administra | El comando `mirame-publica` | Da de alta y revoca publicadores, y limpia lo caducado |

| Pieza | Qué hace | Qué no hace |
|---|---|---|
| Servicio de publicaciones | Comprueba claves y contraseñas, lleva las fichas, entrega el reporte y firma los enlaces temporales | No guarda archivos, no transmite el video y no recuerda nada entre peticiones |
| Almacén de archivos | Guarda el reporte y el video. Recibe las subidas y entrega el video | No decide quién puede entrar: solo acepta al servicio y los enlaces que el servicio firma |
| Catálogo | Guarda las fichas: publicadores, publicaciones, intentos de contraseña y subidas en curso | No se alcanza desde internet con enlaces: solo lo usan el servicio y el comando de administración |

El almacén y el catálogo viven en la misma cuenta de almacenamiento de Azure: el primero en blobs y el segundo en tablas.

Sobre los nombres: llamo «fichas» a esos datos y «catálogo» al lugar donde se guardan. Evito «registro» porque aquí ya significa otras dos cosas: el registro de imágenes del contenedor y los registros de actividad.

## 4. El servicio solo se enciende cuando hay tráfico

![Escala a cero: el servicio solo está encendido mientras hay tráfico](img/07-escala-a-cero.svg)

Container Apps escala el servicio según las peticiones HTTP, con un mínimo de 0 réplicas:

- **Sin visitas, 0 réplicas.** Mientras está en cero no se cobra cómputo.
- **Con la primera petición arranca solo.** Esa primera visita espera a que el contenedor inicie: 23 segundos en la prueba. Las siguientes responden en décimas de segundo.
- **Cuando dejan de llegar peticiones, se apaga solo** después de un periodo de enfriamiento.
- **El video no lo mantiene encendido.** El navegador lo pide directo al almacén. Una persona puede ver un sermón de una hora con el servicio ya apagado.

Para que esto funcione el servicio no puede guardar estado propio. Por eso:

| Qué | Dónde vive | Por qué |
|---|---|---|
| Sesión de quien evalúa | En una cookie firmada, en su navegador | Cualquier réplica la valida sin consultar nada |
| Intentos fallidos de contraseña | En el catálogo | Sobreviven a un apagado y valen para todas las réplicas |
| Fichas y archivos | En el catálogo y en el almacén | El disco del contenedor se pierde al apagarse |

El mínimo y el máximo de réplicas, las peticiones simultáneas por réplica y el enfriamiento son parámetros del despliegue (`infra/`). Si algún día molesta la espera de la primera visita, se sube el mínimo a 1 y el servicio queda siempre encendido, con costo fijo.

## 5. Cómo está hecho por dentro

![Capas del paquete mirame_publica](img/02-componentes.svg)

El código se separa en capas, y cada capa solo conoce a la de abajo:

| Capa | Qué contiene | Regla |
|---|---|---|
| `api/` | Las rutas de FastAPI: traducen HTTP a llamadas de servicio | Sin lógica: valida la entrada y delega |
| `servicios/` | Los casos de uso: publicar, confirmar, dar acceso, limpiar | No sabe de HTTP ni de Azure |
| `dominio/` | Los modelos y las interfaces (`Almacen` y `Catalogo`) | No importa nada externo |
| Adaptadores | `almacen/`, `catalogo/` y `seguridad/`: lo que toca el mundo exterior | Implementan las interfaces del dominio |
| `config.py` | La clase `Ajustes` | Único lugar que lee variables de entorno |
| `principal.py` | Arma la aplicación | Crea `Ajustes`, elige almacén y catálogo, y los inyecta |
| `cli.py` | El comando de administración | Usa los mismos servicios que la API |

Así se puede probar toda la lógica con las implementaciones `local`, sin Azure, y cambiar de almacén o de catálogo no toca ni las rutas ni los servicios.

### Estructura de carpetas

```
mirame-publica/
├── .github/workflows/        el flujo que prueba, construye y publica la imagen
├── pyproject.toml            proyecto propio, con sus dependencias
├── uv.lock
├── Dockerfile
├── compose.yaml              desarrollo local: el servicio en un contenedor, y el emulador de Azure
├── .env.example              todas las variables, documentadas
├── README.md
├── docs/
│   ├── arquitectura.md       este documento
│   └── img/                  los diagramas y el script que los genera
├── infra/                    Bicep: todo lo de Azure
├── src/mirame_publica/
│   ├── principal.py          arma la aplicación
│   ├── config.py             la clase Ajustes
│   ├── cli.py                el comando mirame-publica
│   ├── azure_comun.py        la credencial de los dos adaptadores de Azure
│   ├── api/                  publicador.py, visitante.py, almacen_local.py, salud.py,
│   │                         esquemas.py, dependencias.py, errores.py
│   ├── servicios/            publicaciones.py, acceso.py, publicadores.py, limpieza.py, fichas.py
│   ├── dominio/              modelos.py, puertos.py, reglas.py, errores.py
│   ├── almacen/              fabrica.py, azure_blob.py, local.py
│   ├── catalogo/             fabrica.py, azure_tablas.py, local.py
│   ├── seguridad/            huellas.py, firmas.py, sesiones.py
│   └── plantillas/           la página que pide la contraseña
└── tests/                    con contrato/, las pruebas que comparten las implementaciones
```

Cada carpeta tiene un `README.md` que explica lo suyo. El flujo que construye y publica la imagen está en `.github/workflows/mirame-publica.yml`, en la raíz del repositorio.

Los nombres van en español, como en el resto de Mírame.

## 6. Almacenamiento intercambiable

Hay dos cosas que guardar, y cada una tiene su propia estrategia:

| | Qué guarda | Interfaz | Variable | Con Azure | Sin Azure |
|---|---|---|---|---|---|
| **Almacén** | Los archivos: el reporte y el video | `Almacen` | `MIRAME_PUBLICA_ALMACEN` | `azure_blob` | `local` |
| **Catálogo** | Las fichas: publicadores, publicaciones, intentos y subidas en curso | `Catalogo` | `MIRAME_PUBLICA_CATALOGO` | `azure_tablas` | `local` |

Los servicios trabajan solo contra las dos interfaces, que no mencionan a Azure. Las dos estrategias son independientes entre sí: se desarrolla con todo en `local`, se prueba contra el emulador y se despliega en Azure cambiando variables de entorno, sin tocar código.

Las dependencias de cada implementación son opcionales (`mirame-publica[azure]`), y la fábrica de cada estrategia solo importa la implementación elegida.

### El almacén: los archivos

La interfaz `Almacen` tiene tres grupos de operaciones:

| Grupo | Operaciones | Para qué |
|---|---|---|
| Objetos | Saber si existe y cuánto pesa, listar por prefijo, borrar, leer como flujo | Comprobar lo subido, entregar `reporte.html`, despublicar |
| Subidas | Preparar un plan de subida en partes y confirmarlo | Que la app suba directo al almacén |
| Enlaces | Dar un enlace temporal de lectura | Que el navegador vea el video directo |

**El plan de subida es la pieza clave.** El servicio le devuelve a la app una lista de instrucciones: «envía estos bytes con `PUT` a esta dirección». La app no sabe si detrás hay Azure, una carpeta o S3: solo sigue la lista. Por eso el cliente de escritorio se escribe una vez y sirve para cualquier almacén.

| | `azure_blob` | `local` | `s3` (futuro) |
|---|---|---|---|
| Para qué | Producción | Desarrollo, pruebas y servidor propio con un disco | AWS S3, Cloudflare R2, MinIO |
| Dónde | Blobs en un contenedor privado | Archivos en una carpeta | Objetos en un bucket |
| Subida en partes | Bloques de Blob Storage, cada uno con su enlace SAS | Rutas del propio servicio, firmadas | Subida multiparte con direcciones prefirmadas |
| Enlace de lectura | Enlace SAS de solo lectura | Ruta del propio servicio, firmada | Dirección prefirmada |
| Credencial | Identidad administrada, o cadena de conexión para el emulador | Ninguna | Claves de acceso |
| Dependencias | `azure-storage-blob` | Ninguna | SDK de AWS |

Con el almacén `local` las partes sí pasan por el servicio, porque no hay otro lugar a donde subirlas. Cada parte es una petición corta, así que no choca con el límite de 240 segundos por petición.

### El catálogo: las fichas

La interfaz `Catalogo` tiene cinco operaciones sobre fichas:

| Operación | Para qué |
|---|---|
| Leer una ficha por su clave | Buscar a un publicador o una publicación |
| Crear, si la clave no está en uso | Dar de alta sin pisar una ficha que ya existe |
| Reemplazar, con la condición de que nadie la haya cambiado | Que dos peticiones a la vez no se pisen, por ejemplo al contar intentos |
| Borrar | Despublicar, limpiar |
| Consultar por un campo | Las publicaciones de un publicador, las caducadas, las subidas abandonadas |

Hay cuatro tipos de ficha:

| Ficha | Clave | Qué lleva |
|---|---|---|
| Publicador | Su identificador | Nombre, huella de la clave, fecha de alta, límites y si está revocado |
| Publicación | Su identificador | Título, dueño, huella de la contraseña, estado, fechas, caducidad y la lista de archivos vigentes |
| Intentos | El identificador de la publicación | Contraseñas fallidas y hasta cuándo está bloqueada |
| Subida | Publicación e identificador de la subida | El plan, las partes esperadas y cuándo empezó |

| | `azure_tablas` | `local` |
|---|---|---|
| Para qué | Producción | Desarrollo, pruebas y servidor propio |
| Dónde | Una tabla por tipo de ficha, en la misma cuenta de almacenamiento | Un archivo JSON por ficha, en una carpeta |
| Condición al guardar | La etiqueta de versión que Table Storage da a cada fila | Un número de versión dentro del archivo |
| Consultas | Filtros de Table Storage | Recorrer la carpeta |
| Credencial | Identidad administrada, o cadena de conexión para el emulador | Ninguna |
| Dependencias | `azure-data-tables` | Ninguna |

### Por qué estos dos servicios de Azure

Para los archivos pediste Blob Storage «o similar, el que sea más adecuado». Es el adecuado:

| Opción | Sirve | Por qué |
|---|---|---|
| **Azure Blob Storage** | Sí | Da enlaces temporales para subir y leer sin pasar por el servicio, atiende el video por rangos y cobra por lo guardado |
| Azure Files | No | Es un disco de red para montar en el contenedor. No da enlaces directos: las subidas y el video tendrían que pasar por el servicio, que quedaría encendido durante cada reproducción |
| Disco del contenedor | No | Se pierde cuando la réplica se apaga |

Para las fichas pediste tablas de la misma cuenta, en lugar de archivos JSON en blobs:

| Opción | Sirve | Por qué |
|---|---|---|
| **Azure Table Storage** | Sí | Busca por clave, permite consultas y guarda con condición de versión. No agrega un recurso ni un costo fijo: es parte de la cuenta de almacenamiento |
| Fichas JSON en blobs | Sí, pero peor | Listar obliga a recorrer archivos y a mantener marcas vacías como índice |
| Servidor de base de datos | No hace falta | Costo fijo y algo más que administrar, para unos cientos de fichas |

### Dónde queda cada cosa

```
Catálogo (tablas)                       una fila por ficha
  <prefijo>publicadores
  <prefijo>publicaciones
  <prefijo>intentos
  <prefijo>subidas

Almacén (blobs)                         solo archivos
  publicaciones/<id>/objetos/<sha256>.<ext>
```

Los archivos se nombran por su huella SHA-256. La ficha de la publicación dice qué objeto corresponde hoy a `reporte.html` y cuál a `video.mp4`. Eso da dos cosas:

- **Actualizar sin que nadie vea un reporte a medias.** Los archivos nuevos se suben con otro nombre y la ficha se cambia en una sola escritura.
- **Actualizar sin volver a subir el video.** Si solo cambió el reporte, la huella del video es la misma y no se sube de nuevo. Son 0,9 MB en lugar de 280 MB.

Como fichas y archivos viven en lugares distintos, borrar una publicación se hace en orden: primero se marca la ficha como retirada, después se borran los archivos y al final las fichas. Si el proceso se corta a la mitad, `mirame-publica limpiar` termina el trabajo.

## 7. Los flujos

### Publicar

![Secuencia para publicar un análisis](img/03-publicar.svg)

1. La app pide crear la publicación y manda la lista de archivos con su tamaño y su huella.
2. El servicio valida la clave de publicador y los límites, guarda la ficha como «pendiente» y responde con el plan de subida.
3. La app sube cada parte directo al almacén. Si se corta, pregunta qué partes llegaron y sigue desde ahí.
4. La app avisa que terminó. El servicio une las partes, comprueba tamaños y que estén los archivos obligatorios, y activa la publicación.
5. La app anota `publicacion.json` en la carpeta del análisis: enlace, identificador y huellas de lo subido.

### Actualizar

El mismo camino, con una diferencia: la app manda las huellas de los archivos actuales y el servicio solo pide subir los que cambiaron. El enlace y la contraseña no cambian.

### Ver

![Secuencia para ver un análisis publicado](img/04-ver.svg)

1. El visitante abre el enlace. Sin sesión, recibe la página que pide la contraseña. La respuesta es la misma si el enlace no existe, para no revelar cuáles existen.
2. Escribe la contraseña. El servicio la compara con la huella guardada. Si falla, anota el intento; al pasar el máximo, bloquea la publicación por unos minutos.
3. Si coincide, el servicio entrega una cookie de sesión firmada, que vale solo para esa publicación y dura unas horas.
4. Con la sesión, el servicio entrega `reporte.html`.
5. El reporte pide `video.mp4`. El servicio comprueba la sesión y responde con una redirección a un enlace temporal del almacén. El navegador baja el video directo de ahí.

El reporte no se modifica al publicarlo. Ya pide el video con una dirección relativa, `video.mp4`, que el servicio atiende en `/p/<id>/video.mp4`. Por eso el reporte se sirve en `/p/<id>/`, con barra final: `/p/<id>` redirige ahí.

**Enlace y contraseña van por separado.** El enlace no lleva la contraseña, y no hay forma de pasarla en la dirección: siempre se escribe en la página. La app muestra el enlace al publicar; la contraseña la entrega quien publica por otro medio.

**El enlace temporal del video.** Solo lo recibe quien tiene sesión, vale únicamente para ese archivo y vence cuando vence la sesión. Mientras no vence abre el video sin pedir sesión; por eso dura poco y nunca es el enlace que se comparte. Al despublicar, el video se borra y ese enlace deja de servir al instante.

### Cambiar la contraseña, despublicar y caducar

- **Tiempo de acceso.** Quien publica elige dos cosas. La caducidad: hasta cuándo funciona el enlace de la publicación. La sesión: cuánto dura el acceso después de abrir el enlace y escribir la contraseña; al vencer, hay que escribirla de nuevo.
- **Cambiar la contraseña.** Se guarda la huella nueva y se invalidan las sesiones abiertas. Un enlace de video ya entregado sigue sirviendo hasta que vence.
- **Despublicar.** El servicio marca la ficha como retirada, borra los archivos y después las fichas. El enlace deja de funcionar desde el primer paso, y el análisis local no se toca.
- **Caducar.** Si la ficha tiene fecha de caducidad, pasada esa fecha el servicio responde como si no existiera. `mirame-publica limpiar` borra los archivos de las caducadas y los restos de subidas abandonadas. Se puede correr a mano o como trabajo programado.

## 8. La API

**Para quien publica.** Todas exigen la cabecera `Authorization: Bearer <clave de publicador>`, y cada publicador solo ve y toca lo suyo.

| Método y ruta | Qué hace |
|---|---|
| `POST /api/v1/publicaciones` | Crea la publicación y devuelve el plan de la primera subida |
| `GET /api/v1/publicaciones` | Lista las publicaciones del publicador |
| `GET /api/v1/publicaciones/{id}` | Estado, enlace y archivos vigentes |
| `PATCH /api/v1/publicaciones/{id}` | Cambia título, contraseña, caducidad o duración de la sesión |
| `DELETE /api/v1/publicaciones/{id}` | Despublica y borra los archivos |
| `POST /api/v1/publicaciones/{id}/subidas` | Empieza una actualización: devuelve el plan de lo que cambió |
| `GET /api/v1/publicaciones/{id}/subidas/{subida}` | Para reanudar: qué partes llegaron, con enlaces nuevos |
| `POST /api/v1/publicaciones/{id}/subidas/{subida}/confirmar` | Une las partes y activa los archivos nuevos |
| `GET /api/v1/limites` | Dice qué acepta el servicio: contraseña mínima, tiempos y tamaños. La app lo usa para avisar antes de enviar |

**Para quien evalúa.**

| Método y ruta | Qué hace |
|---|---|
| `GET /p/{id}` | Redirige a `/p/{id}/` |
| `GET /p/{id}/` | Sin sesión, la página de contraseña. Con sesión, el reporte |
| `POST /p/{id}/entrar` | Comprueba la contraseña y abre la sesión |
| `POST /p/{id}/salir` | Cierra la sesión |
| `GET /p/{id}/video.mp4` | Redirige al enlace temporal del video. Exige sesión |

**Otras.** `GET /salud` para las sondas de Container Apps. FastAPI genera la documentación de la API en `/docs`; está apagada por defecto y se enciende con una variable.

Los ejemplos de cada ruta están en [`src/mirame_publica/api/README.md`](../src/mirame_publica/api/README.md).

## 9. Claves de publicador

**Decidido: opción A, con una fila por publicador en una tabla.** Aquí queda la idea y las opciones que se compararon.

### La idea

**El problema.** El servicio está en internet. Sin control, cualquiera podría subirle videos. Hace falta una forma de decir «esta persona sí puede publicar».

**La solución del issue.** Una clave de publicador: una contraseña larga y al azar que el administrador le da a cada persona que va a publicar. No es una cuenta: no hay registro, ni correo, ni inicio de sesión. La app la manda en cada petición y el servicio la comprueba.

**Lo que hay que decidir.** Para comprobarla, el servicio necesita una lista de las claves válidas. La pregunta es dónde vive esa lista y cómo se le agregan y quitan personas.

**Una regla que vale para cualquier opción.** El servicio nunca guarda la clave, solo su huella. La huella permite comprobar una clave pero no reconstruirla. Si alguien llegara a leer la lista, no podría publicar con ella.

![Clave de publicador: alta y uso](img/06-claves-de-publicador.svg)

La clave tiene dos partes, por ejemplo `mp_k3f9a2_Xr7Lq0…9Qw`:

- `k3f9a2` es el identificador del publicador. No es secreto: le dice al servicio qué ficha buscar.
- `Xr7Lq0…9Qw` es el secreto. Es lo que se compara contra la huella.

### Las opciones

| Opción | Cómo se da de alta a alguien | Cómo se revoca | A favor | En contra |
|---|---|---|---|---|
| **A. Fila en una tabla + comando (elegida)** | `mirame-publica publicadores crear "Ana"` | `publicadores revocar`, con efecto inmediato | Sin recursos nuevos y sin redesplegar. Permite límites por persona. Funciona igual con cualquier catálogo | Quien administra necesita acceso a la cuenta de almacenamiento desde su computadora |
| B. Lista en una variable de entorno | Se agrega la huella a la variable y se despliega | Se quita y se despliega | Lo más simple: no hay nada que administrar fuera del contenedor | Cada alta o baja es una revisión nueva del contenedor. Incómodo con más de unas pocas personas |
| C. API de administración | Una petición a `/admin`, con una clave maestra | Otra petición | Se administra desde cualquier lugar y se puede automatizar | Una puerta más abierta a internet, y una clave maestra que si se filtra lo compromete todo |
| D. Una sola clave para todo el grupo | Se comparte la misma clave | Hay que cambiarla para todos | Trivial | No se puede retirar a una sola persona, y todos pueden borrar las publicaciones de todos |
| E. Azure Key Vault | Un secreto por publicador | Se borra el secreto | Auditoría y rotación de Azure | Solo sirve en Azure y agrega una consulta por petición. Key Vault es para secretos que hay que leer; aquí solo hacen falta huellas |
| F. Cuentas con inicio de sesión | El publicador entra con Google o Microsoft | Se le quita el permiso | Sin claves que repartir. Es la base para «invitados» | Trae cuentas, registro y base de datos: lo que el issue deja para una etapa posterior |

En realidad son dos preguntas distintas: **dónde vive la lista** (tabla, variable, Key Vault) y **cómo se administra** (comando, API, portal). La opción C, por ejemplo, también guarda la lista en la tabla; solo cambia la forma de administrarla.

### Lo que se eligió

**La opción A**, por tres razones:

- **No agrega recursos.** Usa una tabla de la cuenta de almacenamiento que ya existe.
- **Revocar es inmediato.** El servicio lee la ficha en cada petición, sin esperar un despliegue.
- **Deja la puerta abierta.** El dueño de cada publicación es el identificador del publicador. El día que haya cuentas (opción F), ese identificador se asocia a la cuenta y las publicaciones no se mueven.

El comando se corre desde tu computadora, con tu sesión de Azure (`az login`) y las mismas variables del servicio. No hace falta entrar al contenedor.

Los publicadores se leen a través del catálogo, igual que las demás fichas. Si más adelante quieres administrar desde otro lugar, la opción C se puede agregar encima sin rehacer nada.

## 10. Seguridad

| Riesgo | Medida |
|---|---|
| Adivinar un enlace | El identificador es aleatorio y largo (128 bits por defecto). No hay lista pública de publicaciones |
| Adivinar una contraseña | Intentos limitados por publicación, con bloqueo temporal. El contador vive en el catálogo, así que no se reinicia al apagarse el servicio |
| Robo de las fichas | Las contraseñas se guardan como huella Argon2id; las claves de publicador, como huella SHA-256 de un secreto aleatorio largo |
| Que cualquiera suba videos | Clave de publicador obligatoria, y límites por publicador: tamaño por publicación y número de publicaciones |
| Robo de una sesión | Cookie firmada, `HttpOnly`, `Secure`, limitada a la ruta de esa publicación y con caducidad |
| Ver sin contraseña | El reporte solo se entrega con sesión. El enlace temporal del video solo lo recibe quien tiene sesión, vale para ese archivo y vence con ella |
| Contraseña dentro del enlace | No se acepta en la dirección: solo en el formulario. Enlace y contraseña viajan por separado |
| Enlaces de subida filtrados | Duran poco, valen para un solo archivo y solo permiten subir |
| Acceso al almacén y al catálogo | Contenedor y tablas privados, sin acceso anónimo. El servicio entra con identidad administrada: no hay clave de la cuenta que se pueda filtrar |
| Fuga del enlace por el navegador | Cabeceras para no enviar la dirección como referencia, no guardar en caché y no indexar en buscadores |
| Tráfico en claro | Todo por HTTPS: lo da la entrada de Container Apps |
| Secreto del servicio expuesto | Hay uno solo, la clave de sesiones. En la nube vive en Key Vault y llega al contenedor al crearlo. No está en la imagen, en el repositorio ni en la plantilla de despliegue |
| Publicaciones olvidadas | Caducidad opcional y comando de limpieza |

Dos límites que conviene tener claros:

- **Quien tiene el enlace y la contraseña puede pasarlos a otro**, y no se sabe quién vio el reporte. Lo dice el issue; se resuelve con «invitados», en una etapa posterior.
- **Quien puede ver el video puede guardarlo**, con las herramientas del navegador o grabando la pantalla. Ninguna forma de entrega lo impide.
- **El reporte es HTML que sube el publicador y se sirve desde el dominio del servicio.** Un publicador malintencionado podría subir una página con otro contenido. Se acepta porque los publicadores son personas a las que se les dio una clave, y porque las cookies no son legibles desde la página y están limitadas a cada publicación.

## 11. Configuración: nada fijo en el código

Todo sale de variables de entorno con el prefijo `MIRAME_PUBLICA_`, leídas por la clase `Ajustes` de `config.py`. Ningún otro módulo lee el entorno ni lleva valores escritos.

El servicio no lee archivos `.env` por su cuenta. Quien lo lanza llena el entorno: `uv run --env-file .env`, Docker Compose o Container Apps.

Hay dos tipos de variable:

- **Obligatorias:** secretos y datos propios de cada despliegue. No tienen valor por defecto: si faltan, el servicio no arranca y dice cuál falta.
- **Ajustables:** tienen un valor por defecto razonable, declarado en `config.py` y documentado en `.env.example`. Los valores de la tabla están acordados.

Al arrancar, el servicio escribe en el registro todos los valores efectivos que no son secretos. Así ningún valor por defecto queda activo sin que se vea. `mirame-publica configuracion` muestra lo mismo.

| Variable | Tipo | Por defecto | Para qué |
|---|---|---|---|
| `MIRAME_PUBLICA_URL_PUBLICA` | Obligatoria | | Dirección pública del servicio, para armar los enlaces |
| `MIRAME_PUBLICA_CLAVE_SESIONES` | Obligatoria, secreto | | Clave con que se firman las sesiones. En la nube llega desde Key Vault; en local, desde `.env` |
| `MIRAME_PUBLICA_ALMACEN` | Obligatoria | | Estrategia para los archivos: `azure_blob` o `local` |
| `MIRAME_PUBLICA_ALMACEN_AZURE_URL` | Obligatoria con `azure_blob` e identidad | | Dirección del servicio de blobs de la cuenta. Con cadena de conexión no hace falta |
| `MIRAME_PUBLICA_ALMACEN_AZURE_CONTENEDOR` | Obligatoria con `azure_blob` | | Contenedor de blobs |
| `MIRAME_PUBLICA_ALMACEN_LOCAL_CARPETA` | Obligatoria con `local` | | Carpeta donde se guardan los archivos |
| `MIRAME_PUBLICA_CATALOGO` | Obligatoria | | Estrategia para las fichas: `azure_tablas` o `local` |
| `MIRAME_PUBLICA_CATALOGO_AZURE_URL` | Obligatoria con `azure_tablas` e identidad | | Dirección del servicio de tablas de la cuenta. Con cadena de conexión no hace falta |
| `MIRAME_PUBLICA_CATALOGO_AZURE_PREFIJO` | Obligatoria con `azure_tablas` | | Prefijo del nombre de las tablas |
| `MIRAME_PUBLICA_CATALOGO_LOCAL_CARPETA` | Obligatoria con `local` | | Carpeta donde se guardan las fichas |
| `MIRAME_PUBLICA_AZURE_CREDENCIAL` | Ajustable | `identidad` | Para blobs y tablas: `identidad` (administrada) o `cadena` (cadena de conexión) |
| `MIRAME_PUBLICA_AZURE_CADENA_CONEXION` | Solo con `cadena` | | Solo para el emulador Azurite en desarrollo. En Azure no se usa: la cuenta tiene desactivadas las llaves |
| `MIRAME_PUBLICA_AZURE_ID_CLIENTE` | Obligatoria en Azure | | Identificador de la identidad administrada del servicio. No es un secreto. Sin valor, se usa la sesión de quien ejecuta (`az login`): así entra quien administra desde su computadora |
| `MIRAME_PUBLICA_ANFITRION` | Ajustable | `127.0.0.1` | Dirección en que escucha. La imagen de Docker lo pone en `0.0.0.0` |
| `MIRAME_PUBLICA_PUERTO` | Ajustable | `8000` | Puerto en que escucha |
| `MIRAME_PUBLICA_NIVEL_REGISTRO` | Ajustable | `INFO` | Detalle de los registros |
| `MIRAME_PUBLICA_REGISTRO_ACCESOS` | Ajustable | `true` | Anota cada petición en el registro |
| `MIRAME_PUBLICA_DOCUMENTACION` | Ajustable | `false` | Enciende `/docs` |
| `MIRAME_PUBLICA_SESION_HORAS` | Ajustable | `8` | Duración de la sesión cuando quien publica no elige una |
| `MIRAME_PUBLICA_SESION_HORAS_MAXIMO` | Ajustable | `24` | Tope de la duración que puede elegir quien publica. Con `azure_blob` e identidad no puede pasar de 168: Azure no firma enlaces por más de 7 días |
| `MIRAME_PUBLICA_INTENTOS_MAXIMOS` | Ajustable | `5` | Contraseñas fallidas antes del bloqueo |
| `MIRAME_PUBLICA_BLOQUEO_MINUTOS` | Ajustable | `15` | Duración del bloqueo |
| `MIRAME_PUBLICA_CONTRASENA_MINIMA` | Ajustable | `8` | Longitud mínima de la contraseña |
| `MIRAME_PUBLICA_ID_BYTES` | Ajustable | `16` | Largo del identificador aleatorio del enlace |
| `MIRAME_PUBLICA_PUBLICADOR_ID_BYTES`, `_SECRETO_BYTES` | Ajustables | `6`, `32` | Largo del identificador y del secreto de una clave de publicador |
| `MIRAME_PUBLICA_ARGON2_MEMORIA_KIB`, `_ITERACIONES`, `_PARALELISMO` | Ajustables | Los recomendados por la biblioteca | Costo de calcular la huella de la contraseña |
| `MIRAME_PUBLICA_PARTE_MB` | Ajustable | `8` | Tamaño de cada parte de una subida |
| `MIRAME_PUBLICA_ENLACE_SUBIDA_MINUTOS` | Ajustable | `60` | Vigencia de los enlaces de subida |
| `MIRAME_PUBLICA_ENLACE_LECTURA_MINUTOS` | Ajustable | Lo que dure la sesión | Vigencia máxima del enlace del video. Nunca dura más que la sesión |
| `MIRAME_PUBLICA_ARCHIVOS_OBLIGATORIOS` | Ajustable | `reporte.html,video.mp4` | Sin ellos la publicación no se activa |
| `MIRAME_PUBLICA_ARCHIVOS_PERMITIDOS` | Ajustable | `reporte.html,video.mp4` | Cualquier otro nombre se rechaza |
| `MIRAME_PUBLICA_ARCHIVO_PRINCIPAL` | Ajustable | `reporte.html` | El archivo que se muestra al abrir el enlace. Los demás se entregan con enlace temporal |
| `MIRAME_PUBLICA_MAX_MB_POR_PUBLICACION` | Ajustable | `600` | Tope de tamaño por publicación |
| `MIRAME_PUBLICA_MAX_PUBLICACIONES` | Ajustable | `50` | Tope de publicaciones por publicador |
| `MIRAME_PUBLICA_CADUCIDAD_DIAS` | Ajustable | `90` | Caducidad del enlace cuando quien publica no elige una |
| `MIRAME_PUBLICA_CADUCIDAD_DIAS_MAXIMO` | Ajustable | `365` | Tope de la caducidad que puede elegir quien publica |
| `MIRAME_PUBLICA_SUBIDA_ABANDONADA_HORAS` | Ajustable | `24` | Cuándo una subida a medias se considera abandonada |

### De dónde sale el secreto

El servicio tiene un solo secreto, la clave que firma las sesiones, y siempre lo lee de la misma variable. Lo que cambia es quién llena esa variable:

| Entorno | De dónde sale `MIRAME_PUBLICA_CLAVE_SESIONES` |
|---|---|
| Nube, por defecto | De Azure Key Vault. Container Apps la lee con la identidad administrada cuando crea el contenedor y se la entrega como variable de entorno |
| Local | De un archivo `.env` que no se sube al repositorio, con un valor de desarrollo generado en tu computadora |

El servicio solo lee la variable y no sabe de dónde vino. Por eso no cambia de código entre local y nube, ni necesita el SDK de Key Vault. El valor no está en la imagen, ni en el repositorio, ni en la plantilla de despliegue.

Si la clave se cambia en Key Vault, Container Apps toma el valor nuevo en un máximo de 30 minutos y reinicia el servicio. Las sesiones abiertas dejan de valer y hay que volver a escribir la contraseña.

### Tres combinaciones de ejemplo

Las dos estrategias se eligen por separado. El código es el mismo en los tres casos.

```
# Desarrollo, sin Azure ni emulador
MIRAME_PUBLICA_ALMACEN=local
MIRAME_PUBLICA_ALMACEN_LOCAL_CARPETA=./datos/archivos
MIRAME_PUBLICA_CATALOGO=local
MIRAME_PUBLICA_CATALOGO_LOCAL_CARPETA=./datos/fichas
MIRAME_PUBLICA_CLAVE_SESIONES=<valor de desarrollo, en .env>

# Desarrollo, contra el emulador Azurite
MIRAME_PUBLICA_ALMACEN=azure_blob
MIRAME_PUBLICA_ALMACEN_AZURE_CONTENEDOR=publicaciones
MIRAME_PUBLICA_CATALOGO=azure_tablas
MIRAME_PUBLICA_CATALOGO_AZURE_PREFIJO=mirame
MIRAME_PUBLICA_AZURE_CREDENCIAL=cadena
MIRAME_PUBLICA_AZURE_CADENA_CONEXION=<la del emulador>

# Producción en Azure
MIRAME_PUBLICA_ALMACEN=azure_blob
MIRAME_PUBLICA_ALMACEN_AZURE_URL=https://<cuenta>.blob.core.windows.net
MIRAME_PUBLICA_ALMACEN_AZURE_CONTENEDOR=<contenedor>
MIRAME_PUBLICA_CATALOGO=azure_tablas
MIRAME_PUBLICA_CATALOGO_AZURE_URL=https://<cuenta>.table.core.windows.net
MIRAME_PUBLICA_CATALOGO_AZURE_PREFIJO=<prefijo>
MIRAME_PUBLICA_AZURE_CREDENCIAL=identidad
MIRAME_PUBLICA_AZURE_ID_CLIENTE=<id de la identidad administrada>
# MIRAME_PUBLICA_CLAVE_SESIONES la entrega Container Apps desde Key Vault
```

También se pueden mezclar, por ejemplo archivos en Azure y fichas en `local`, aunque no tiene mucho uso fuera de las pruebas.

Lo que es del despliegue y no de la aplicación va como parámetro de `infra/`: región, nombres de los recursos, CPU, memoria, réplicas mínimas y máximas, y la referencia de la imagen. Las variables ajustables también se pueden cambiar desde ahí, con el parámetro `ajustes`.

La lista completa, con comentarios, está en [`.env.example`](../.env.example).

## 12. El contenedor

- **Dos etapas.** La primera instala las dependencias con `uv` a partir de `uv.lock`. La segunda solo copia el entorno ya instalado y el código. La imagen final no lleva compiladores ni `uv`.
- **Imagen base pequeña.** `python:3.15-alpine`: 19,7 MB comprimida, contra 44,3 MB de `python:3.15-slim`. Todas las dependencias compiladas publican paquetes para Alpine y Python 3.15, así que no hay que compilar nada. La imagen base es un argumento de construcción: si una dependencia diera problemas, cambiar a `slim` es una línea.
- **Tamaño medido.** La imagen final pesa 41 MB comprimida y unos 118 MB en disco. Lo más pesado es `cryptography` (16 MB) y el SDK de Azure (11 MB).
- **Revisión de vulnerabilidades, hecha.** El 27 de noviembre de 2026 la imagen dio 0 vulnerabilidades conocidas con Trivy, y las dependencias de Python, 0 con `uv audit`. Para llegar ahí hicieron falta dos cosas, que quedaron en el `Dockerfile`: tomar los arreglos de seguridad de Alpine publicados después de la imagen base, y quitar `pip`, que el servicio no usa y que trae copias propias de bibliotecas con vulnerabilidades. El flujo de GitHub Actions repite la revisión en cada cambio y falla si aparece una alta o crítica que ya tenga arreglo.
- **Sin privilegios.** Corre con un usuario que no es administrador. Con Azure no escribe en disco.
- **Nada fijo.** La versión de Python y la imagen base son argumentos de construcción. El puerto y todo lo demás llegan por variables de entorno.
- **Sin configuración dentro.** La imagen es pública y lleva solo el código y sus dependencias. No incluye `.env`, llaves ni datos de ningún despliegue; `.dockerignore` los deja fuera.
- **Se construye en GitHub.** Un flujo de GitHub Actions construye la imagen y la sube a GHCR con el token temporal del propio flujo. GitHub no despliega ni guarda credenciales de Azure.
- **Una sola imagen para todo.** El servicio web, el comando de administración y el trabajo de limpieza son la misma imagen con distinto comando.
- **Desarrollo local.** Un `compose.yaml` levanta el servicio en un contenedor con almacén y catálogo `local`. También levanta Azurite, que emula blobs y tablas, para probar los adaptadores de Azure sin gastar; en ese caso el servicio se lanza en la computadora, para que el servicio y la app lleguen al emulador por la misma dirección.

## 13. Despliegue en Azure

![Recursos de Azure y cómo se conectan](img/05-azure.svg)

| Recurso | Para qué | Configuración |
|---|---|---|
| Grupo de recursos | Agrupar todo | |
| Entorno de Container Apps | Donde corre el contenedor | Plan de consumo |
| Identidad administrada | Con qué entra el servicio a Storage y a Key Vault | Asignada por el usuario: se crea antes que la Container App, para darle los permisos primero |
| Container App | El servicio | Entrada HTTPS pública, de 0 a N réplicas, con esa identidad |
| Key Vault | Guardar la clave que firma las sesiones | Nivel Standard, con permisos por rol. Sin costo fijo: se cobra por operación |
| Cuenta de almacenamiento | Los archivos y las fichas | Un contenedor de blobs privado y las tablas del catálogo. Sin acceso anónimo y sin claves de cuenta |
| Asignaciones de rol | Que el servicio entre al almacén, al catálogo y al secreto | `Storage Blob Data Contributor`, `Storage Table Data Contributor` y `Key Vault Secrets User`, para la identidad del servicio |
| Registro de imágenes | De donde se toma la imagen | GHCR, con la imagen pública. No es un recurso de Azure ni necesita credenciales |
| Log Analytics | Registros | El entorno los envía por Azure Monitor, sin la llave del área de trabajo |
| Trabajo programado (opcional) | Correr `limpiar` una vez al día | La misma imagen con otro comando |

**Sin llaves de almacenamiento.** El servicio entra a los blobs y a las tablas con su identidad administrada. Con ella pide a Azure una clave de delegación y firma los enlaces temporales. La cuenta tiene desactivado el acceso con llaves de cuenta, así que una llave no serviría ni por error. No hay cadena de conexión ni clave de cuenta guardada en ningún lado.

**Un solo secreto, en Key Vault.** La clave que firma las sesiones se genera una vez al desplegar y se guarda directo en Key Vault. Container Apps la lee con la identidad administrada cuando crea el contenedor y la entrega como variable de entorno.

**Todo desde `infra/`.** Una plantilla Bicep crea los recursos de la tabla. Bicep es la herramienta propia de Azure y no necesita guardar estado aparte.

Quien administra necesita los mismos dos roles de Storage para su usuario, para correr el comando desde su computadora. La plantilla se los asigna.

No se necesitan servidor de base de datos, Azure Files ni colas.

Los nombres de los recursos, los pasos para desplegar y el costo estimado están en [`infra/README.md`](../infra/README.md).

## 14. El cliente en la app de escritorio

Vive en un módulo nuevo de [Mírame](https://github.com/artchess/mirame), `src/mirame/publicar.py` en su repositorio, hecho solo con la biblioteca estándar. Instalar Mírame sigue siendo un comando y sin dependencias nuevas.

| Dónde | Qué hay |
|---|---|
| Ajustes de `mirame app` | La sección «Publicar análisis»: dirección del servicio, clave de publicador y el botón «Probar» |
| Biblioteca de `mirame app` | En cada análisis: «Publicar», y una vez publicado, el enlace con «Copiar enlace», «Actualizar publicación» y «Despublicar» |
| `mirame publicar <análisis>` | Pide una contraseña, sube el análisis y muestra el enlace. Con `--caduca` y `--sesion` se elige el tiempo de acceso |
| `mirame actualizar <análisis>` | Sube lo que cambió. Con `--contrasena` cambia la contraseña; con `--caduca` y `--sesion`, el tiempo de acceso |
| `mirame despublicar <análisis>` | Retira la publicación |

- **Apagado por defecto.** Sin dirección de servicio y clave configuradas, Mírame se comporta como siempre.
- **Configuración.** Dos campos nuevos en `configuracion.json`: `publicar_url` y `publicar_clave`. Como las demás claves, se pueden dar por variable de entorno: `MIRAME_PUBLICAR_URL` y `MIRAME_PUBLICAR_CLAVE`. La clave se muestra enmascarada.
- **Estado.** `publicacion.json` en la carpeta del análisis, con el enlace, el identificador y las huellas de lo subido.
- **Sin datos de la computadora.** Al publicar, la app genera el reporte en un archivo temporal, con la carpeta del análisis reducida a su nombre y la ruta de un video local reducida al nombre del archivo. Es un parámetro nuevo de `reporte.generar`; el reporte local no cambia.
- **Enlace y contraseña, por separado.** La app muestra solo el enlace. La contraseña se escribe sin que aparezca en pantalla y no se guarda en la carpeta del análisis.
- **Avisa antes de enviar.** La app le pregunta al servicio sus límites, los muestra en el diálogo de publicar y, si la contraseña es corta o un tiempo se pasa del máximo, lo dice ahí mismo, sin lanzar la subida.
- **La Biblioteca muestra hasta cuándo funciona el enlace y cuánto dura cada acceso.** Cambiar la duración vale para quien entre de ahora en adelante; quien ya entró conserva la suya.
- **Una subida cortada se retoma.** Las partes que ya llegaron no se envían otra vez. Si un enlace de subida vence a la mitad, la app pide el plan de nuevo y sigue.
- **El reporte se adapta al teléfono.** En pantallas angostas el video se queda fijo arriba mientras se recorre lo demás, se puede ocultar para leer solo el análisis (queda fija una barra con reproducir, el reloj y «Mostrar video») y los controles tienen altura para el dedo. Es un cambio de la plantilla del reporte: vale para los publicados y para los locales.
- **Un análisis publicado no se borra sin despublicarlo antes.** Si no, el enlace seguiría funcionando y ya no se podría retirar desde la app.
- **Sin servicio preconfigurado**, como propone el issue.

## 15. Donde cuestiono tu propuesta

Pediste que te cuestione. Estos son los puntos donde propongo algo distinto de lo que dice el issue o de lo que pediste.

### Enlaces directos al almacén con la contraseña del usuario

Preguntaste si los enlaces podrían ser directos de Azure Storage, protegidos con la contraseña que eligió el usuario.

**No se puede tal cual: Azure Storage no tiene contraseñas.** Un blob solo se abre de tres formas: siendo público, con una identidad de Microsoft, o con un enlace firmado (SAS). Ninguna admite una contraseña elegida por una persona.

Revisé las alternativas que más se acercan:

| Alternativa | Cómo sería | Por qué no la recomiendo |
|---|---|---|
| El enlace firmado es el enlace que se comparte | Sin servicio para ver: el enlace mismo da acceso | No hay contraseña: quien tiene el enlace entra. Con identidad administrada caduca a los 7 días como máximo. Para retirarlo hay que borrar el archivo. Además el reporte pide `video.mp4` con dirección relativa, que pierde la firma: habría que reescribir el reporte |
| Cifrar los archivos con la contraseña | Los archivos son públicos pero están cifrados; una página los descifra en el navegador | Sin servicio no hay límite de intentos: cualquiera baja el archivo y prueba contraseñas sin tope. Cambiar la contraseña obliga a volver a subir 280 MB. Y un video cifrado necesita un reproductor a medida |
| **Portero + enlace temporal al video (lo elegido)** | El servicio comprueba la contraseña y entrega un enlace temporal; el video va directo del almacén | |
| Todo por el servicio | El video también se entrega solo con sesión, pedazo a pedazo | Queda como mejora propuesta. Cierra del todo el video, pero el servicio queda encendido durante cada reproducción |

**Lo que se decidió.** El portero con enlace temporal. El servicio atiende tres o cuatro peticiones pequeñas por visita y se apaga; el video, que es el 99 % de los bytes, sale directo de Azure Storage. A cambio se acepta que el enlace temporal del video sirve sin sesión hasta que vence.

### Los demás puntos

| Tema | Lo que dice el issue o pediste | Lo que propongo | Por qué |
|---|---|---|---|
| Qué archivos se suben | `reporte.html`, el video, `resumen.json`, `estructura.json` y los CSV | Solo `reporte.html` y `video.mp4`. La lista es configurable | El reporte ya lleva todos los datos dentro: quien evalúa no necesita los demás. Pesan muy poco, pero serían datos en la nube que nadie usa |
| Ruta local dentro del reporte | No se menciona | Que la app genere para publicar una copia del reporte sin ella (decidido) | `reporte.html` lleva hoy la ruta de la carpeta del análisis, por ejemplo `/Users/<usuario>/Mirame/...`. Publicado tal cual, deja ver el nombre de usuario de quien publica |
| «El servicio puede hacerse con la biblioteca estándar» | El issue lo ofrece como ventaja | FastAPI, como pediste | Es mejor opción: valida la entrada y documenta la API sola. No afecta a la app de escritorio, porque es un proyecto aparte. Conviene corregir esa frase del issue |
| «Sin base de datos» | Fichas JSON junto a los archivos | Fichas en tablas de la misma cuenta, como pediste | Buscar por clave y consultar sale de fábrica, sin agregar un servidor ni un costo fijo. Conviene ajustar esa frase del issue: sigue sin haber una base de datos que administrar |
| «Nada hardcoded» | Todo por variables de entorno | Secretos y datos del despliegue, obligatorios; lo ajustable, con valor por defecto en un solo archivo | Sin ningún valor por defecto harían falta unas 30 variables para arrancar. El principio se cumple igual: nada está repartido por el código |
| Contenedor ligero | Lo más ligero posible | Usar el SDK oficial de Azure aunque pese | La alternativa es firmar los enlaces a mano. Es código delicado de seguridad y no vale la pena por ahorrar megabytes |
| Botón «Capturar» del reporte | No se menciona | El servicio responde con un mensaje claro; ocultar el botón queda como mejora | Publicado, el botón intenta capturar en el servidor, que no tiene navegador. El reporte ya muestra el error que reciba, así que no hay que modificarlo |
| Dirección del enlace | `https://<servicio>/p/<id>` | Se comparte igual, pero redirige a `/p/<id>/` | Con la barra final, el reporte encuentra su video sin modificarlo |

## 16. Decisiones

Las siete están cerradas: seis el 26 de noviembre de 2026 y la séptima al desplegar, el 28.

| # | Decisión | Resultado |
|---|---|---|
| 1 | **Claves de publicador y fichas** | **Decidida.** Opción A: una fila por publicador y comando de administración. Todas las fichas van en tablas y los blobs quedan solo para archivos. Almacén y catálogo se eligen por variable de entorno |
| 2 | **Qué archivos se publican** | **Decidida.** Solo `reporte.html` y `video.mp4`. El video se entrega con un enlace temporal directo. Enlace y contraseña van por separado. Quien publica elige la caducidad del enlace y la duración de la sesión |
| 3 | **Ruta local en el reporte** | **Decidida.** Al publicar, la app genera una copia del reporte sin la carpeta local ni la ruta del video. El reporte local no cambia |
| 4 | **Registro de imágenes** | **Decidida.** GHCR con la imagen pública, sin configuración ni secretos dentro. El servicio entra a Azure Storage con identidad administrada, sin llaves. El único secreto, la clave de sesiones, vive en Key Vault en la nube y en `.env` en local. Azure Container Registry queda como mejora propuesta |
| 5 | **Imagen base** | **Decidida.** `python:3.15-alpine`. La revisión de vulnerabilidades se hizo al construir: 0 conocidas ([sección 12](#12-el-contenedor)) |
| 6 | **Valores por defecto** de las variables ajustables ([sección 11](#11-configuración-nada-fijo-en-el-código)) | **Decidida.** Secretos y datos del despliegue, obligatorios y sin valor por defecto. Lo ajustable, con los valores de la tabla, declarados en un solo archivo |
| 7 | **Región y nombres en Azure** | **Decidida.** Mexico Central, con todos los recursos en el grupo `mirame-publica`. Se comparó el precio con South Central US: la diferencia es de centavos al mes |

## 17. Qué se verificó y qué falta

**Verificado el 26 de noviembre de 2026.**

En la documentación de Microsoft:

- El rol `Storage Blob Data Contributor` permite pedir la clave de delegación con que se firman los enlaces temporales, y una identidad administrada puede tenerlo.
- Esa clave y los enlaces firmados con ella duran 7 días como máximo.
- Un bloque se puede subir con un enlace SAS con permiso de escritura. Cada bloque admite hasta 4000 MiB, y un blob hasta 50 000 bloques.
- Los bloques sin confirmar se borran solos más o menos a la semana.
- La entrada de Container Apps corta cada petición a los 240 segundos.
- Una Container App con escalamiento HTTP puede bajar a 0 réplicas, y en cero no se cobra uso.
- Container Apps descarga imágenes de registros públicos sin credenciales, y de Azure Container Registry con identidad administrada y el rol `AcrPull`.
- Azure Container Registry en nivel Basic cuesta 0,1666 USD por día e incluye 10 GB, según la lista de precios públicos de Azure.
- Un secreto de Container Apps puede apuntar a Key Vault y llegar al contenedor como variable de entorno. La identidad necesita el rol `Key Vault Secrets User`, y al crear la app no puede ser la asignada por el sistema: por eso se usa una asignada por el usuario.
- Si el secreto cambia en Key Vault, Container Apps toma la versión nueva en un máximo de 30 minutos y reinicia las revisiones que lo usan.
- Key Vault en nivel Standard cuesta 0,033 USD por cada 10 000 operaciones en México Central, sin cuota fija.

En la documentación de GitHub:

- Los paquetes públicos son gratis, y el almacenamiento y el tráfico del registro de contenedores son gratis por ahora.

En el código de Mírame 0.5.1:

- El reporte pide el video con la dirección relativa `video.mp4`.
- El reporte lleva incrustada la ruta local de la carpeta del análisis.
- En un análisis real, `reporte.html` pesa 0,9 MB y `video.mp4` 284 MB.

En PyPI: las versiones de la [sección 18](#18-versiones), y que las dependencias compiladas publican paquetes para Python 3.15 y para Alpine.

En Docker Hub: que existen `python:3.15-alpine` (19,7 MB comprimida) y `python:3.15-slim` (44,3 MB).

**Verificado al implementar y desplegar, el 27 y 28 de noviembre de 2026.**

Con pruebas automáticas (133 en el servicio, 101 en la app):

- Las implementaciones `local` y las de Azure pasan las mismas pruebas de contrato. Las de Azure, contra el emulador Azurite.
- El servicio confirma los bloques que la app subió con un enlace SAS: no hizo falta que la app confirme.
- El flujo completo por HTTP: publicar, ver, actualizar, despublicar, reanudar una subida cortada, bloqueo por intentos, caducidad y limpieza.

En la imagen:

- 0 vulnerabilidades conocidas con Trivy, y 0 en las dependencias con `uv audit`.
- 41 MB comprimida y unos 118 MB en disco. Corre sin privilegios y sin `pip`.
- El SDK de Azure, `cryptography` y Argon2 funcionan en Alpine con Python 3.15.

En Azure, en Mexico Central:

- La plantilla Bicep crea todo en el grupo `mirame-publica`. El primer despliegue tardó 15 minutos, casi todo en crear el entorno de Container Apps.
- Container Apps descarga la imagen pública de GHCR sin credenciales y lee la clave de sesiones de Key Vault con la identidad administrada.
- El comando de administración entra a las tablas desde una computadora con `az login` y el rol `Storage Table Data Contributor`, sin llaves.
- La app sube directo a Blob Storage con enlaces firmados con la clave de delegación. La cuenta tiene desactivadas las llaves.
- Un análisis real (reporte de 0,6 MB y video de 162 MB) se publicó desde la Biblioteca de Mírame en 3 minutos y se vio en el navegador, con el video servido directo desde Blob Storage y saltos de reproducción.
- Actualizar sube solo lo que cambió: con el reporte corregido y el mismo video, subió 0,6 MB y tardó 2 segundos. El enlace y la sesión abierta siguieron valiendo.
- Despublicar borra los archivos, y el enlace del video que ya se había entregado deja de servir.
- El servicio se apaga solo a los 5 minutos sin tráfico. La primera visita en frío tardó 23 segundos; las siguientes, 0,2.
- El trabajo de limpieza, lanzado a mano, terminó bien y no tocó la publicación vigente.
- El reporte publicado se probó en pantalla de teléfono, de pie y acostado.
- Con el tope de sesión en 168 horas (`MIRAME_PUBLICA_SESION_HORAS_MAXIMO`, puesto por el parámetro `ajustes` del despliegue), una publicación con sesión de 7 días entrega el video con un enlace que vence a los 7 días menos 15 minutos. Ese margen evita pedirle a Azure una clave de delegación de más de 7 días si los relojes no coinciden.

**Queda pendiente.**

- Ver el trabajo de limpieza correr solo, a su hora.
- La cuota gratis mensual de Container Apps: no se verificó, y la estimación de costo no la descuenta.

## 18. Versiones

Las más recientes publicadas al 26 de noviembre de 2026. Se fijan en `uv.lock`.

| Componente | Versión | Para qué |
|---|---|---|
| Python | 3.15 | |
| FastAPI | 0.165.0 | Marco web |
| Uvicorn | 0.54.0 | Servidor |
| Pydantic | 2.14.4 | Modelos y validación |
| pydantic-settings | 2.16.3 | Leer la configuración del entorno |
| azure-storage-blob | 12.31.1 | Almacén `azure_blob` |
| azure-data-tables | 12.7.0 | Catálogo `azure_tablas` |
| azure-identity | 1.27.0 | Identidad administrada |
| aiohttp | 3.14.5 | Transporte asíncrono del SDK de Azure |
| argon2-cffi | 25.1.0 | Huella de las contraseñas |
| PyJWT | 2.15.1 | Firma de las sesiones |
| Jinja2 | 3.1.6 | Página de la contraseña |
| python-multipart | 0.0.34 | Formulario de la contraseña |
| pytest | 9.2.0 | Pruebas |
| httpx | 0.29.0 | Cliente de pruebas |
| Ruff | 0.17.6 | Estilo |

## 19. Etapas

Las ocho etapas del plan están hechas.

| # | Etapa | Qué quedó funcionando |
|---|---|---|
| 1 | Esqueleto | Proyecto, `Ajustes`, modelos, las interfaces `Almacen` y `Catalogo` y sus implementaciones `local`, con pruebas de contrato |
| 2 | Adaptadores de Azure | Blob Storage y Table Storage, pasando las mismas pruebas de contrato contra Azurite |
| 3 | Publicar | La API de publicador, la subida en partes y el comando de administración |
| 4 | Ver | La página de contraseña, la sesión, el reporte y el enlace del video |
| 5 | Contenedor | `Dockerfile`, `compose.yaml`, la medición del tamaño de la imagen y la revisión de vulnerabilidades |
| 6 | Cliente | `mirame publicar`, `actualizar` y `despublicar`, la sección de Ajustes y los botones de la Biblioteca |
| 7 | Azure | `infra/` y el despliegue en la suscripción, en Mexico Central |
| 8 | Prueba completa | Un análisis real publicado desde la app y visto en el navegador |

Las pruebas de contrato son un mismo conjunto de pruebas que corre contra cada implementación. Así se comprueba que las `local` y las de Azure se comportan igual, y que una tercera que se agregue después también.

## 20. Mejoras propuestas, fuera de este alcance

No se construyen ahora. El diseño las deja posibles sin rehacer lo anterior.

| Mejora | Qué daría | Qué cuesta |
|---|---|---|
| Entregar el video a través del servicio | El video solo se entregaría con sesión, pedazo a pedazo, igual que el reporte. No existiría ningún enlace que lo abra sin sesión, y cambiar la contraseña lo cortaría al instante | El servicio queda encendido durante cada reproducción, y el video pasa por el contenedor. Hay que entregarlo en pedazos cortos por el límite de 240 segundos por petición |
| Azure Container Registry | La imagen quedaría dentro de Azure, en la misma región. Arrancar no dependería de GitHub, y Container Apps la descargaría con su identidad administrada y el rol `AcrPull`, sin credenciales guardadas | Unos 5 USD al mes fijos en el nivel Basic (0,1666 USD por día, con 10 GB incluidos). Para que otros usen la imagen haría falta el nivel Standard |
| Almacén `s3` | Desplegar fuera de Azure: AWS S3, Cloudflare R2, MinIO | Una tercera implementación del almacén, con sus pruebas |
| API de administración | Dar de alta y revocar publicadores sin `az login` | Una ruta más expuesta a internet y una clave maestra que cuidar |
| Invitados con inicio de sesión | Saber quién vio cada reporte y retirar el acceso a una sola persona | Cuentas, registro y más infraestructura |
| Ocultar en el reporte publicado lo que solo sirve en la app | Que el botón «Capturar» no aparezca | Tocar la plantilla del reporte |
| Comprobar la huella de lo subido | Hoy el servicio comprueba el tamaño de cada archivo, no su contenido. Comprobar la huella detectaría una subida dañada | Leer el archivo completo en el servicio: 280 MB por video |
