// The web app's own host names and their free certificates (docs/ops/azure.md, Names and certificates).
// Three steps, because Azure only makes a certificate once the name is on the app and its DNS record points there:
// add=true puts new names on the app; then dns.bicep moves the record; then a run without it makes the certificates
// and turns HTTPS on. Don't run add=true for a name that is in use: it takes the certificate off.
param name string
param suffix string
param names array
param add bool = false
param location string = resourceGroup().location

var appName = '${name}-${suffix}'

resource plan 'Microsoft.Web/serverfarms@2023-12-01' existing = { name: '${name}-plan' }
resource site 'Microsoft.Web/sites@2023-12-01' existing = { name: appName }

@batchSize(1)
resource bindings 'Microsoft.Web/sites/hostNameBindings@2023-12-01' = [
  for host in names: if (add) {
    parent: site
    name: host
    properties: { siteName: appName, hostNameType: 'Verified', sslState: 'Disabled' }
  }
]

resource certificates 'Microsoft.Web/certificates@2023-12-01' = [
  for host in names: if (!add) {
    name: '${appName}-${host}'
    location: location
    properties: { serverFarmId: plan.id, canonicalName: host }
  }
]

@batchSize(1)
module https 'names-https.bicep' = [
  for (host, i) in names: if (!add) {
    name: 'https-${replace(host, '.', '-')}'
    params: { appName: appName, host: host, thumbprint: certificates[i]!.properties.thumbprint }
  }
]
