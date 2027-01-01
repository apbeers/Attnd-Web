// Attnd on Azure: one definition for dev and production (docs/ops/azure.md → Changing the setup).
// The values that differ are in dev.bicepparam and prod.bicepparam. No secret is in these files: the repository is public.

@description('The resource group\'s name, and the start of the names in it: attnd-dev or attnd-prod')
param name string
@description('The random end of the app, database and storage names')
param suffix string
param vaultName string
param location string = resourceGroup().location
param budgetStart string
param budget int = 40
param alertEmail string
param senderName string = 'Attnd'
@description('App settings of this environment, on top of the shared ones below')
param settings object
@description('Delivery reports: on once the site runs, because Event Grid asks it for an answer')
param mailEvents bool = true
@description('The own domain mail comes from later; Azure\'s address sends until it is verified and linked')
param mailDomain string = ''
@description('Send from mailDomain. Only once Azure has verified it (docs/ops/azure.md, Email)')
param mailDomainReady bool = false

// Only when everything is made from nothing. Left out, the database keeps its password and the vault its secrets.
@secure()
param dbPassword string = ''
@secure()
param secretKey string = ''
@secure()
param eventsKey string = newGuid()
var firstTime = !empty(dbPassword)

var appName = '${name}-${suffix}'
var roles = 'Microsoft.Authorization/roleDefinitions'
var mailName = '${name}-mail'

resource plan 'Microsoft.Web/serverfarms@2023-12-01' = {
  name: '${name}-plan'
  location: location
  kind: 'linux'
  sku: { name: 'B1' }
  properties: { reserved: true }
}

resource db 'Microsoft.DBforPostgreSQL/flexibleServers@2025-08-01' = {
  name: '${name}-db-${suffix}'
  location: location
  sku: { name: 'Standard_B1ms', tier: 'Burstable' }
  properties: {
    version: '18'
    administratorLogin: 'appowner'
    administratorLoginPassword: firstTime ? dbPassword : null
    storage: { storageSizeGB: 32 }
    backup: { backupRetentionDays: 7, geoRedundantBackup: 'Disabled' }
    highAvailability: { mode: 'Disabled' }
  }
  resource app 'databases' = { name: 'app' }
  // Any address inside Azure may knock; the password decides.
  resource azure 'firewallRules' = {
    name: 'azure'
    properties: { startIpAddress: '0.0.0.0', endIpAddress: '0.0.0.0' }
    dependsOn: [app]
  }
  resource extensions 'configurations' = {
    name: 'azure.extensions'
    properties: { value: 'PG_TRGM', source: 'user-override' }
    dependsOn: [azure]
  }
}

resource store 'Microsoft.Storage/storageAccounts@2023-05-01' = {
  name: replace(appName, '-', '')
  location: location
  sku: { name: 'Standard_LRS' }
  kind: 'StorageV2'
  properties: {
    allowBlobPublicAccess: false
    allowSharedKeyAccess: false
    minimumTlsVersion: 'TLS1_2'
    supportsHttpsTrafficOnly: true
  }
  resource blobs 'blobServices' = {
    name: 'default'
    properties: { deleteRetentionPolicy: { enabled: true, days: 7 } }
    resource media 'containers' = { name: 'media' }
  }
}

resource mail 'Microsoft.Communication/emailServices@2023-04-01' = {
  name: mailName
  location: 'global'
  properties: { dataLocation: 'United States' }
  resource domain 'domains' = {
    name: 'AzureManagedDomain'
    location: 'global'
    properties: { domainManagement: 'AzureManaged', userEngagementTracking: 'Disabled' }
  }
  resource ownDomain 'domains' = if (!empty(mailDomain)) {
    name: empty(mailDomain) ? 'none' : mailDomain
    location: 'global'
    properties: { domainManagement: 'CustomerManaged', userEngagementTracking: 'Disabled' }
  }
}

resource comms 'Microsoft.Communication/communicationServices@2023-04-01' = {
  name: '${mailName}-comms'
  location: 'global'
  properties: { dataLocation: 'United States', linkedDomains: concat([mail::domain.id], mailDomainReady ? [mail::ownDomain.id] : []) }
}

resource vault 'Microsoft.KeyVault/vaults@2023-07-01' = {
  name: vaultName
  location: location
  properties: {
    tenantId: subscription().tenantId
    sku: { family: 'A', name: 'standard' }
    enableRbacAuthorization: true
    enableSoftDelete: true
    enabledForTemplateDeployment: true // mail-events.bicep reads acs-events-key
  }
  resource url 'secrets' = if (firstTime) {
    name: 'database-url'
    properties: { value: 'postgres://appowner:${dbPassword}@${db.properties.fullyQualifiedDomainName}:5432/app?sslmode=require' }
  }
  resource key 'secrets' = if (firstTime) {
    name: 'secret-key'
    properties: { value: secretKey }
  }
  resource events 'secrets' = if (firstTime) {
    name: 'acs-events-key'
    properties: { value: eventsKey }
  }
  resource connection 'secrets' = if (firstTime) {
    name: 'acs-connection'
    properties: { value: comms.listKeys().primaryConnectionString }
  }
}

var fromVault = {
  DATABASE_URL: 'database-url'
  SECRET_KEY: 'secret-key'
  ACS_CONNECTION_STRING: 'acs-connection'
  ACS_EVENTS_KEY: 'acs-events-key'
}
// The rest of the keys came from Heroku through the intake and are on the site's own disk (docs/ops/azure.md).
var shared = {
  SCM_DO_BUILD_DURING_DEPLOYMENT: 'true'
  POST_BUILD_COMMAND: 'bash bin/post_compile'
  WEBSITES_CONTAINER_START_TIME_LIMIT: '1200'
  AZURE_STORAGE_ACCOUNT: store.name
  ALLOWED_HOSTS_EXTRA: '${appName}.azurewebsites.net' // Azure's own checks and the email reports use this name
  DB_POOL_MAX: '10'
  TASKS_BACKEND: 'database'
  MCP_ENABLED: '1'
  STUDIO_ANTHROPIC_MODEL: 'claude-sonnet-5-6'
}

resource site 'Microsoft.Web/sites@2023-12-01' = {
  name: appName
  location: location
  kind: 'app,linux'
  identity: { type: 'SystemAssigned' }
  properties: {
    serverFarmId: plan.id
    httpsOnly: true
    clientAffinityEnabled: false // one copy, and its cookie has no SameSite
    siteConfig: {
      linuxFxVersion: 'PYTHON|3.15'
      appCommandLine: 'python scripts/azure/boot.py'
      healthCheckPath: '/health/'
      alwaysOn: true
      http20Enabled: true
      httpLoggingEnabled: true
      ftpsState: 'Disabled'
      minTlsVersion: '1.2'
    }
  }
  // Replaces all app settings: one that isn't here is removed, and the site restarts.
  resource appsettings 'config' = {
    name: 'appsettings'
    properties: union(
      shared,
      toObject(items(fromVault), s => s.key, s => '@Microsoft.KeyVault(SecretUri=${vault.properties.vaultUri}secrets/${s.value})'),
      { DEFAULT_FROM_EMAIL: '${senderName} <DoNotReply@${mailDomainReady ? mailDomain : mail::domain.properties.mailFromSenderDomain}>' },
      settings
    )
  }
}

resource readSecrets 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  name: guid(vault.id, site.id, 'secrets-user')
  scope: vault
  properties: {
    roleDefinitionId: subscriptionResourceId(roles, '4633458b-17de-408a-b874-0445c86b69e6') // Key Vault Secrets User
    principalId: site.identity.principalId
    principalType: 'ServicePrincipal'
  }
}

resource writeFiles 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  name: guid(store.name, site.name, 'blob-contributor')
  scope: store
  properties: {
    roleDefinitionId: subscriptionResourceId(roles, 'ba92f5b4-2d11-453d-a403-e96b0029c9fe') // Storage Blob Data Contributor
    principalId: site.identity.principalId
    principalType: 'ServicePrincipal'
  }
}

module reports 'mail-events.bicep' = if (mailEvents) {
  name: 'mail-events'
  params: {
    topic: '${mailName}-events'
    source: comms.id
    host: '${appName}.azurewebsites.net'
    key: vault.getSecret('acs-events-key')
  }
}

resource cost 'Microsoft.Consumption/budgets@2023-05-01' = {
  name: '${name}-budget'
  properties: {
    category: 'Cost'
    amount: budget
    timeGrain: 'Monthly'
    timePeriod: { startDate: budgetStart }
    notifications: {
      actual80: { enabled: true, operator: 'GreaterThanOrEqualTo', threshold: 80, thresholdType: 'Actual', contactEmails: [alertEmail] }
      forecast100: { enabled: true, operator: 'GreaterThanOrEqualTo', threshold: 100, thresholdType: 'Forecasted', contactEmails: [alertEmail] }
    }
  }
}
