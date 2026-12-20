// Mírame Publica en Azure. Todo queda en un solo grupo de recursos.
//
// Qué crea:
//   - Identidad administrada: con ella entra el servicio a Storage y a Key Vault. Sin llaves.
//   - Cuenta de almacenamiento: un contenedor privado (archivos) y cuatro tablas (fichas).
//     Sin acceso anónimo y con las llaves de cuenta desactivadas.
//   - Key Vault: guarda el único secreto, la clave que firma las sesiones.
//   - Entorno de Container Apps y la Container App, que escala a cero.
//   - Trabajo programado de limpieza (opcional).
//   - Log Analytics, para los registros.
//
// Nada va fijo: nombres, región, tamaños e imagen son parámetros. Ver `ejemplo.bicepparam`.

targetScope = 'resourceGroup'

// --- Parámetros obligatorios ---------------------------------------------------------

@description('Imagen del servicio, con su etiqueta. Por ejemplo ghcr.io/<cuenta>/mirame-publica:0.1.0')
param imagen string

// --- Dónde y cómo se llama cada cosa -------------------------------------------------

@description('Región de Azure. Por defecto, la del grupo de recursos.')
param ubicacion string = resourceGroup().location

@description('Nombre base. De aquí salen los nombres de los recursos que no se indiquen aparte.')
@minLength(3)
@maxLength(24)
param nombreBase string = 'mirame-publica'

@description('Sufijo para los nombres que deben ser únicos en todo Azure (cuenta de almacenamiento y Key Vault).')
param sufijoUnico string = take(uniqueString(resourceGroup().id), 8)

param nombreIdentidad string = 'id-${nombreBase}'
param nombreRegistros string = 'log-${nombreBase}'
param nombreEntorno string = 'cae-${nombreBase}'
param nombreApp string = nombreBase
param nombreTrabajoLimpieza string = take('${nombreBase}-limpiar', 32)

@description('Cuenta de almacenamiento: de 3 a 24 letras minúsculas y números.')
@maxLength(24)
param nombreAlmacenamiento string = take('st${replace(toLower(nombreBase), '-', '')}${sufijoUnico}', 24)

@description('Key Vault: de 3 a 24 letras, números y guiones.')
@minLength(3)
@maxLength(24)
param nombreBoveda string = take('kv-${take(nombreBase, 12)}-${sufijoUnico}', 24)

@description('Contenedor de blobs donde van los archivos.')
param nombreContenedor string = 'publicaciones'

@description('Prefijo de las tablas del catálogo. Solo letras y números.')
param prefijoTablas string = 'mirame'

@description('Nombre del secreto de Key Vault con la clave de sesiones.')
param nombreClaveEnBoveda string = 'clave-sesiones'

param etiquetas object = {
  proyecto: 'mirame-publica'
}

// --- El secreto ----------------------------------------------------------------------

@description('Clave de sesiones. Pásala solo la primera vez (o para cambiarla), en la línea de comandos: va directo a Key Vault y no queda en ningún archivo. Vacía: se usa la que ya está en Key Vault.')
@secure()
param claveSesiones string = ''

// --- Quién administra ----------------------------------------------------------------

@description('Identificador (object id) de la persona que administra. Recibe permiso sobre los archivos y las tablas, para correr `mirame-publica publicadores` desde su computadora. Vacío: no se asigna a nadie.')
param idAdministrador string = ''

@allowed(['User', 'Group', 'ServicePrincipal'])
param tipoAdministrador string = 'User'

// --- El servicio ---------------------------------------------------------------------

@description('Dirección pública del servicio. Vacía: la que Azure le da a la Container App.')
param urlPublica string = ''

@description('Puerto en que escucha el contenedor.')
param puerto int = 8000

@description('Núcleos de CPU por réplica, como texto: 0.25, 0.5, 1…')
param cpu string = '0.5'

@description('Memoria por réplica. Con Argon2 cada comprobación de contraseña usa unos 64 MiB.')
param memoria string = '1Gi'

@description('Réplicas mínimas. 0: el servicio se apaga cuando no hay tráfico.')
@minValue(0)
param replicasMinimas int = 0

@minValue(1)
param replicasMaximas int = 2

@description('Peticiones simultáneas por réplica antes de encender otra.')
param peticionesPorReplica int = 20

@description('Segundos sin tráfico antes de apagar la última réplica.')
param enfriamientoSegundos int = 300

@description('Variables MIRAME_PUBLICA_* ajustables que se quieran cambiar, como { MIRAME_PUBLICA_CADUCIDAD_DIAS: \'30\' }. Las demás quedan con su valor por defecto.')
param ajustes object = {}

@description('Cuándo corre la limpieza, en formato cron y hora UTC. Vacío: no se crea el trabajo programado.')
param cronLimpieza string = '0 9 * * *'

// --- Almacenamiento y registros ------------------------------------------------------

@allowed(['Standard_LRS', 'Standard_ZRS', 'Standard_GRS', 'Standard_RAGRS'])
param redundanciaAlmacenamiento string = 'Standard_LRS'

@description('Días que se conservan los registros.')
param diasRegistros int = 30

@description('Días que Key Vault conserva un secreto borrado.')
@minValue(7)
@maxValue(90)
param diasRecuperacionBoveda int = 7

// --- Constantes de Azure: identificadores de los roles integrados ----------------------

var roles = {
  datosDeBlobs: 'ba92f5b4-2d11-453d-a403-e96b0029c9fe' // Storage Blob Data Contributor
  datosDeTablas: '0a9a7e1f-b9d0-4cc4-a60d-0319b160aaa3' // Storage Table Data Contributor
  leerSecretos: '4633458b-17de-408a-b874-0445c86b69e6' // Key Vault Secrets User
}

// Deben coincidir con `TipoFicha` en src/mirame_publica/dominio/modelos.py.
var tiposDeFicha = ['publicadores', 'publicaciones', 'intentos', 'subidas']

var nombreSecretoApp = 'clave-sesiones'
var rutaSalud = '/salud'

// --- Identidad -----------------------------------------------------------------------

resource identidad 'Microsoft.ManagedIdentity/userAssignedIdentities@2024-11-30' = {
  name: nombreIdentidad
  location: ubicacion
  tags: etiquetas
}

// --- Almacenamiento: archivos y fichas -----------------------------------------------

resource almacenamiento 'Microsoft.Storage/storageAccounts@2025-08-01' = {
  name: nombreAlmacenamiento
  location: ubicacion
  tags: etiquetas
  kind: 'StorageV2'
  sku: {
    name: redundanciaAlmacenamiento
  }
  properties: {
    accessTier: 'Hot'
    allowBlobPublicAccess: false // nada se lee sin enlace firmado
    allowSharedKeyAccess: false // las llaves de la cuenta no sirven, ni por error
    defaultToOAuthAuthentication: true
    minimumTlsVersion: 'TLS1_2'
    supportsHttpsTrafficOnly: true
  }

  resource blobs 'blobServices' = {
    name: 'default'

    resource contenedor 'containers' = {
      name: nombreContenedor
      properties: {
        publicAccess: 'None'
      }
    }
  }

  resource tablas 'tableServices' = {
    name: 'default'

    resource tabla 'tables' = [
      for tipo in tiposDeFicha: {
        name: '${prefijoTablas}${tipo}'
      }
    ]
  }
}

// El servicio: archivos (incluye pedir la clave con que firma los enlaces temporales) y fichas.
resource servicioEnBlobs 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  scope: almacenamiento
  name: guid(almacenamiento.id, identidad.id, roles.datosDeBlobs)
  properties: {
    principalId: identidad.properties.principalId
    principalType: 'ServicePrincipal'
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', roles.datosDeBlobs)
  }
}

resource servicioEnTablas 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  scope: almacenamiento
  name: guid(almacenamiento.id, identidad.id, roles.datosDeTablas)
  properties: {
    principalId: identidad.properties.principalId
    principalType: 'ServicePrincipal'
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', roles.datosDeTablas)
  }
}

// Quien administra: los mismos dos roles, para el comando de administración.
resource administradorEnBlobs 'Microsoft.Authorization/roleAssignments@2022-04-01' = if (!empty(idAdministrador)) {
  scope: almacenamiento
  name: guid(almacenamiento.id, idAdministrador, roles.datosDeBlobs)
  properties: {
    principalId: idAdministrador
    principalType: tipoAdministrador
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', roles.datosDeBlobs)
  }
}

resource administradorEnTablas 'Microsoft.Authorization/roleAssignments@2022-04-01' = if (!empty(idAdministrador)) {
  scope: almacenamiento
  name: guid(almacenamiento.id, idAdministrador, roles.datosDeTablas)
  properties: {
    principalId: idAdministrador
    principalType: tipoAdministrador
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', roles.datosDeTablas)
  }
}

// --- Key Vault: el único secreto -----------------------------------------------------

resource boveda 'Microsoft.KeyVault/vaults@2024-11-01' = {
  name: nombreBoveda
  location: ubicacion
  tags: etiquetas
  properties: {
    tenantId: subscription().tenantId
    sku: {
      family: 'A'
      name: 'standard'
    }
    enableRbacAuthorization: true // permisos por rol, no por directivas de acceso
    enableSoftDelete: true
    softDeleteRetentionInDays: diasRecuperacionBoveda
  }
}

resource secretoSesiones 'Microsoft.KeyVault/vaults/secrets@2024-11-01' = if (!empty(claveSesiones)) {
  parent: boveda
  name: nombreClaveEnBoveda
  properties: {
    value: claveSesiones
    contentType: 'Clave que firma las sesiones de Mírame Publica'
  }
}

resource servicioLeeSecretos 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  scope: boveda
  name: guid(boveda.id, identidad.id, roles.leerSecretos)
  properties: {
    principalId: identidad.properties.principalId
    principalType: 'ServicePrincipal'
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', roles.leerSecretos)
  }
}

// --- Registros -----------------------------------------------------------------------

resource registros 'Microsoft.OperationalInsights/workspaces@2025-02-01' = {
  name: nombreRegistros
  location: ubicacion
  tags: etiquetas
  properties: {
    sku: {
      name: 'PerGB2018'
    }
    retentionInDays: diasRegistros
  }
}

// --- Container Apps ------------------------------------------------------------------

resource entorno 'Microsoft.App/managedEnvironments@2025-07-01' = {
  name: nombreEntorno
  location: ubicacion
  tags: etiquetas
  properties: {
    // Los registros salen por Azure Monitor: así no hace falta la llave de Log Analytics.
    appLogsConfiguration: {
      destination: 'azure-monitor'
    }
  }
}

resource registrosDelEntorno 'Microsoft.Insights/diagnosticSettings@2021-05-01-preview' = {
  scope: entorno
  name: 'a-log-analytics'
  properties: {
    workspaceId: registros.id
    logs: [
      {
        categoryGroup: 'allLogs'
        enabled: true
      }
    ]
  }
}

var urlServicio = empty(urlPublica) ? 'https://${nombreApp}.${entorno.properties.defaultDomain}' : urlPublica

// La configuración del servicio. Ninguna variable lleva llaves de almacenamiento.
var variablesFijas = [
  { name: 'MIRAME_PUBLICA_URL_PUBLICA', value: urlServicio }
  { name: 'MIRAME_PUBLICA_CLAVE_SESIONES', secretRef: nombreSecretoApp } // llega desde Key Vault
  { name: 'MIRAME_PUBLICA_ALMACEN', value: 'azure_blob' }
  { name: 'MIRAME_PUBLICA_ALMACEN_AZURE_URL', value: almacenamiento.properties.primaryEndpoints.blob }
  { name: 'MIRAME_PUBLICA_ALMACEN_AZURE_CONTENEDOR', value: nombreContenedor }
  { name: 'MIRAME_PUBLICA_CATALOGO', value: 'azure_tablas' }
  { name: 'MIRAME_PUBLICA_CATALOGO_AZURE_URL', value: almacenamiento.properties.primaryEndpoints.table }
  { name: 'MIRAME_PUBLICA_CATALOGO_AZURE_PREFIJO', value: prefijoTablas }
  { name: 'MIRAME_PUBLICA_AZURE_CREDENCIAL', value: 'identidad' }
  { name: 'MIRAME_PUBLICA_AZURE_ID_CLIENTE', value: identidad.properties.clientId }
  { name: 'MIRAME_PUBLICA_PUERTO', value: string(puerto) }
]
var variablesAjustables = [for ajuste in items(ajustes): { name: ajuste.key, value: string(ajuste.value) }]
var variables = concat(variablesFijas, variablesAjustables)

var secretos = [
  {
    name: nombreSecretoApp
    // Sin versión: Container Apps toma la más reciente.
    keyVaultUrl: '${boveda.properties.vaultUri}secrets/${nombreClaveEnBoveda}'
    identity: identidad.id
  }
]

var identidadDelServicio = {
  type: 'UserAssigned'
  userAssignedIdentities: {
    '${identidad.id}': {}
  }
}

resource app 'Microsoft.App/containerApps@2025-07-01' = {
  name: nombreApp
  location: ubicacion
  tags: etiquetas
  identity: identidadDelServicio
  properties: {
    environmentId: entorno.id
    configuration: {
      activeRevisionsMode: 'Single'
      ingress: {
        external: true
        targetPort: puerto
        allowInsecure: false // solo HTTPS
        transport: 'auto'
      }
      secrets: secretos
      // Sin `registries`: la imagen es pública y se descarga sin credenciales.
    }
    template: {
      containers: [
        {
          name: 'servicio'
          image: imagen
          env: variables
          resources: {
            cpu: json(cpu)
            memory: memoria
          }
          probes: [
            {
              type: 'Startup'
              httpGet: { path: rutaSalud, port: puerto }
              periodSeconds: 2
              failureThreshold: 30
            }
            {
              type: 'Liveness'
              httpGet: { path: rutaSalud, port: puerto }
              periodSeconds: 30
            }
            {
              type: 'Readiness'
              httpGet: { path: rutaSalud, port: puerto }
              periodSeconds: 10
            }
          ]
        }
      ]
      scale: {
        minReplicas: replicasMinimas
        maxReplicas: replicasMaximas
        cooldownPeriod: enfriamientoSegundos
        rules: [
          {
            name: 'peticiones-http'
            http: {
              metadata: {
                concurrentRequests: string(peticionesPorReplica)
              }
            }
          }
        ]
      }
    }
  }
  // El secreto y los permisos tienen que existir antes de que la app intente leerlos.
  dependsOn: [secretoSesiones, servicioLeeSecretos, servicioEnBlobs, servicioEnTablas]
}

// --- Limpieza programada (opcional): la misma imagen con otro comando ----------------

resource trabajoLimpieza 'Microsoft.App/jobs@2025-07-01' = if (!empty(cronLimpieza)) {
  name: nombreTrabajoLimpieza
  location: ubicacion
  tags: etiquetas
  identity: identidadDelServicio
  properties: {
    environmentId: entorno.id
    configuration: {
      triggerType: 'Schedule'
      scheduleTriggerConfig: {
        cronExpression: cronLimpieza
        parallelism: 1
        replicaCompletionCount: 1
      }
      replicaTimeout: 1800
      replicaRetryLimit: 1
      secrets: secretos
    }
    template: {
      containers: [
        {
          name: 'limpiar'
          image: imagen
          args: ['limpiar']
          env: variables
          resources: {
            cpu: json(cpu)
            memory: memoria
          }
        }
      ]
    }
  }
  dependsOn: [secretoSesiones, servicioLeeSecretos, servicioEnBlobs, servicioEnTablas]
}

// --- Lo que hace falta saber después de desplegar ------------------------------------

@description('Dirección del servicio. Es la que se escribe en Ajustes de Mírame.')
output urlServicio string = urlServicio

@description('Para correr el comando de administración desde tu computadora.')
output variablesDeAdministracion object = {
  MIRAME_PUBLICA_URL_PUBLICA: urlServicio
  MIRAME_PUBLICA_ALMACEN: 'azure_blob'
  MIRAME_PUBLICA_ALMACEN_AZURE_URL: almacenamiento.properties.primaryEndpoints.blob
  MIRAME_PUBLICA_ALMACEN_AZURE_CONTENEDOR: nombreContenedor
  MIRAME_PUBLICA_CATALOGO: 'azure_tablas'
  MIRAME_PUBLICA_CATALOGO_AZURE_URL: almacenamiento.properties.primaryEndpoints.table
  MIRAME_PUBLICA_CATALOGO_AZURE_PREFIJO: prefijoTablas
  MIRAME_PUBLICA_AZURE_CREDENCIAL: 'identidad'
}

output nombreAlmacenamiento string = almacenamiento.name
output nombreBoveda string = boveda.name
output idClienteIdentidad string = identidad.properties.clientId
