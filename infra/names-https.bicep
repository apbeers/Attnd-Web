// Turns HTTPS on for one host name with its certificate. A file of its own: names.bicep may hold a name only once.
param appName string
param host string
param thumbprint string

resource site 'Microsoft.Web/sites@2023-12-01' existing = { name: appName }

resource binding 'Microsoft.Web/sites/hostNameBindings@2023-12-01' = {
  parent: site
  name: host
  properties: { siteName: appName, hostNameType: 'Verified', sslState: 'SniEnabled', thumbprint: thumbprint }
}
