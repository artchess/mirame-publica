# `infra/`: el despliegue en Azure

| Archivo | Qué es |
|---|---|
| [`principal.bicep`](principal.bicep) | La plantilla: crea todo lo de Azure en un grupo de recursos |
| [`ejemplo.bicepparam`](ejemplo.bicepparam) | Los parámetros de un despliegue, para copiar y ajustar |

Los parámetros de tu despliegue (`*.bicepparam`) no se suben al repositorio.

## Qué se despliega

![Recursos de Azure](../docs/img/05-azure.svg)

Todo queda en un solo grupo de recursos. Con los nombres por defecto:

| Recurso | Nombre | Para qué |
|---|---|---|
| Container App | `mirame-publica` | El servicio. Entrada HTTPS pública. Escala de 0 a 2 réplicas: se apaga sin tráfico |
| Entorno de Container Apps | `cae-mirame-publica` | Donde corre el contenedor. Plan de consumo |
| Trabajo de Container Apps | `mirame-publica-limpiar` | Corre `mirame-publica limpiar` una vez al día. La misma imagen con otro comando |
| Identidad administrada | `id-mirame-publica` | Con ella entra el servicio a Storage y a Key Vault. Sin llaves |
| Cuenta de almacenamiento | `stmiramepublica<sufijo>` | Los archivos y las fichas. Sin acceso anónimo y con las llaves de cuenta desactivadas |
| ↳ Contenedor de blobs | `publicaciones` | `reporte.html` y `video.mp4` de cada publicación. Privado |
| ↳ Tablas | `miramepublicadores`, `miramepublicaciones`, `mirameintentos`, `miramesubidas` | Una por tipo de ficha |
| Key Vault | `kv-mirame-publi-<sufijo>` | Guarda el único secreto: la clave que firma las sesiones |
| Log Analytics | `log-mirame-publica` | Los registros del servicio |

El sufijo sale del grupo de recursos, porque esos dos nombres deben ser únicos en todo Azure. Para ver los nombres reales:

```bash
az resource list -g mirame-publica -o table
```

### Quién puede qué

La plantilla también asigna los permisos, por rol:

| A quién | Rol | Sobre qué | Para qué |
|---|---|---|---|
| Identidad del servicio | `Storage Blob Data Contributor` | Cuenta de almacenamiento | Leer, escribir y firmar los enlaces temporales |
| Identidad del servicio | `Storage Table Data Contributor` | Cuenta de almacenamiento | Leer y escribir las fichas |
| Identidad del servicio | `Key Vault Secrets User` | Key Vault | Leer la clave de sesiones |
| Quien administra | Los dos roles de Storage | Cuenta de almacenamiento | Correr `mirame-publica publicadores` desde su computadora |

### Cómo llega la configuración al contenedor

- **Sin llaves de almacenamiento.** El servicio recibe las direcciones de blobs y tablas y el identificador de su identidad. Ninguna variable lleva una llave.
- **Un secreto.** `MIRAME_PUBLICA_CLAVE_SESIONES` la toma Container Apps de Key Vault, con la identidad del servicio, cuando crea el contenedor.
- **Lo ajustable**, por el parámetro `ajustes` de la plantilla.

## La imagen: de GitHub a Azure

Container Apps descarga la imagen de GHCR, el registro de GitHub. La imagen es pública y lleva solo código: ninguna configuración ni secreto. Por eso Azure no necesita credenciales de GitHub, ni GitHub de Azure.

### Publicarla con GitHub Actions

El flujo [`.github/workflows/mirame-publica.yml`](../.github/workflows/mirame-publica.yml) corre las pruebas, construye la imagen y la escanea. Falla si encuentra una vulnerabilidad alta o crítica que ya tenga arreglo. La sube a GHCR en dos casos:

- Con una etiqueta de git `mirame-publica-v<versión>`:

  ```bash
  git tag mirame-publica-v0.1.0 && git push origin mirame-publica-v0.1.0
  ```

  Queda como `ghcr.io/<cuenta>/mirame-publica:0.1.0`.
- Al lanzarlo a mano desde la pestaña **Actions** de GitHub.

Usa el permiso temporal del propio flujo. No hay credenciales guardadas en GitHub.

Si el paquete ya existe porque se subió desde una computadora, el flujo no puede escribir en él hasta que le des acceso a este repositorio: en `https://github.com/users/<cuenta>/packages/container/mirame-publica/settings`, en **Manage Actions access**, pulsa **Add Repository**, elige este repositorio y dale el rol **Write**.

### Publicarla desde tu computadora

```bash
gh auth refresh -h github.com -s write:packages          # una vez: da permiso para subir paquetes
gh auth token | docker login ghcr.io -u <cuenta> --password-stdin

cd mirame-publica
docker build --platform linux/amd64 -t ghcr.io/<cuenta>/mirame-publica:0.1.0 .
docker push ghcr.io/<cuenta>/mirame-publica:0.1.0
```

`--platform linux/amd64` hace falta en una Mac con Apple Silicon: Container Apps corre en `amd64`.

### Hacerla pública, una sola vez

GitHub crea los paquetes como privados. En `https://github.com/users/<cuenta>/packages/container/mirame-publica/settings`, en **Danger Zone**, pulsa **Change visibility** y elige **Public**. GitHub no ofrece una API para este paso.

Para comprobar que se descarga sin credenciales:

```bash
docker logout ghcr.io && docker pull ghcr.io/<cuenta>/mirame-publica:0.1.0
```

## Desplegar con Bicep

Hace falta la [CLI de Azure](https://learn.microsoft.com/cli/azure/install-azure-cli) con sesión iniciada (`az login`) y permiso de propietario sobre el grupo de recursos, porque la plantilla asigna roles.

**1. Una vez por suscripción:** registrar los proveedores.

```bash
for proveedor in Microsoft.App Microsoft.KeyVault Microsoft.ManagedIdentity Microsoft.Storage \
                 Microsoft.OperationalInsights Microsoft.Insights; do
  az provider register -n $proveedor
done
```

**2. Crear el grupo de recursos** en la región elegida.

```bash
az group create -n mirame-publica -l mexicocentral
```

**3. Escribir los parámetros.** Copia el ejemplo y ajusta la imagen y tu identificador de administrador.

```bash
cp infra/ejemplo.bicepparam infra/despliegue.bicepparam
az ad signed-in-user show --query id -o tsv          # tu identificador, para `idAdministrador`
```

**4. Desplegar.** La primera vez se pasa la clave de sesiones en la línea de comandos: va directo a Key Vault y no queda en ningún archivo.

```bash
az deployment group create -g mirame-publica \
  -f infra/principal.bicep -p infra/despliegue.bicepparam \
  -p claveSesiones="$(uv run mirame-publica generar-clave)"
```

Tarda unos minutos. Al terminar, la salida `urlServicio` trae la dirección del servicio:

```bash
az deployment group show -g mirame-publica -n principal --query properties.outputs.urlServicio.value -o tsv
```

Antes de desplegar se puede ver qué cambiaría, sin tocar nada, cambiando `create` por `what-if`.

### Volver a desplegar

Para una imagen nueva o un cambio de parámetros, el mismo comando **sin** `claveSesiones`: se conserva la que ya está en Key Vault.

```bash
az deployment group create -g mirame-publica -f infra/principal.bicep -p infra/despliegue.bicepparam
```

Pasar `claveSesiones` de nuevo la cambia: las sesiones abiertas dejan de valer y quien evalúa escribe la contraseña otra vez.

### Parámetros

Solo `imagen` es obligatorio. Los más usados:

| Parámetro | Por defecto | Para qué |
|---|---|---|
| `imagen` | | La imagen y su etiqueta |
| `idAdministrador` | vacío | A quién se le da permiso para administrar publicadores |
| `ubicacion` | La del grupo | Región |
| `nombreBase` | `mirame-publica` | De aquí salen los nombres de los recursos. Cada nombre se puede fijar aparte |
| `urlPublica` | La que da Azure | Si se usa un dominio propio |
| `replicasMinimas`, `replicasMaximas` | `0`, `2` | Con `0` el servicio se apaga sin tráfico. Con `1` queda siempre encendido, con costo fijo |
| `cpu`, `memoria` | `0.5`, `1Gi` | Tamaño de cada réplica |
| `enfriamientoSegundos` | `300` | Tiempo sin tráfico antes de apagarse |
| `cronLimpieza` | `0 9 * * *` | Cuándo corre la limpieza, en hora UTC. Vacío: no se crea el trabajo |
| `ajustes` | `{}` | Variables `MIRAME_PUBLICA_*` ajustables que se quieran cambiar. Por ejemplo, `{ MIRAME_PUBLICA_SESION_HORAS_MAXIMO: '168' }` deja elegir sesiones de hasta 7 días |

Los demás están descritos en [`principal.bicep`](principal.bicep).

## Después de desplegar: dar de alta a quien publica

El comando de administración corre en tu computadora, con tu sesión de Azure y sin llaves. Las variables que necesita salen del despliegue:

```bash
cd mirame-publica
az deployment group show -g mirame-publica -n principal \
  --query properties.outputs.variablesDeAdministracion.value -o json \
  | python3 -c "import json,sys; print('\n'.join(f'{k}={v}' for k, v in json.load(sys.stdin).items()))" > .env.azure
echo "MIRAME_PUBLICA_CLAVE_SESIONES=$(uv run mirame-publica generar-clave)" >> .env.azure

uv run --extra azure --env-file .env.azure mirame-publica publicadores crear "Ana"
```

La clave de sesiones de ese archivo es cualquiera: el comando no firma sesiones, pero la configuración la exige. `.env.azure` no se sube al repositorio.

El comando muestra la dirección del servicio y la clave de publicador. Son los dos datos que se escriben en **Ajustes → Publicar análisis** de Mírame.

## El trabajo de limpieza

`mirame-publica-limpiar` es la misma imagen del servicio con el comando `limpiar`. Container Apps lo enciende a la hora de `cronLimpieza` (por defecto, una vez al día a las 9:00 UTC), corre unos segundos y se apaga. Entra a Storage con la misma identidad que el servicio.

Cada vez que corre, borra tres cosas:

| Qué | Cuándo sobra |
|---|---|
| Publicaciones, con sus archivos y fichas | Pasó su fecha de caducidad, o un despublicar se cortó a la mitad, o se creó y nunca terminó su primera subida |
| Subidas a medias | Llevan más de `MIRAME_PUBLICA_SUBIDA_ABANDONADA_HORAS` (24) sin confirmarse |
| Archivos sueltos | Están en el almacén y ninguna publicación ni subida en curso los reclama |

No toca nada vigente y se puede repetir sin riesgo. Sin el trabajo, una publicación caducada deja de verse igual (el servicio responde como si no existiera), pero sus archivos seguirían ocupando espacio.

Para correrlo a mano:

```bash
az containerapp job start -g mirame-publica -n mirame-publica-limpiar
```

O desde tu computadora, con las variables de la sección anterior: `uv run --extra azure --env-file .env.azure mirame-publica limpiar`.

## Ver qué pasa

```bash
az containerapp logs show -g mirame-publica -n mirame-publica --follow         # registros en vivo
az containerapp replica list -g mirame-publica -n mirame-publica -o table      # réplicas encendidas
az containerapp job execution list -g mirame-publica -n mirame-publica-limpiar -o table
```

Al arrancar, el servicio escribe en el registro toda su configuración efectiva, sin secretos.

## Cuánto cuesta

Sin tráfico, el servicio está apagado y no cobra cómputo. A cambio, la primera visita después de un rato sin uso espera unos 20 segundos a que arranque; con `replicasMinimas = 1` responde siempre al instante, con un costo fijo de unos 12 USD al mes. Lo que queda es guardar los archivos. Con precios públicos de Mexico Central al 28 de noviembre de 2026, 20 análisis de 300 MB y 100 visitas al mes salen en menos de 1 USD al mes. Lo que puede crecer es la salida de video: pasados 100 GB al mes, cada GB cuesta 0,087 USD.

## Borrar todo

```bash
az group delete -n mirame-publica
```

Key Vault conserva el secreto borrado unos días (`diasRecuperacionBoveda`). Para reutilizar el mismo nombre antes, hay que purgarlo: `az keyvault purge -n <nombre>`.
