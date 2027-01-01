// The DNS zones of attnd.app and attnd.site (resource group attnd-prod), as they were at Namecheap on 2027-01-01.
// They still point at Heroku: changing the nameservers then changes nothing for visitors, and the names move to Azure
// one by one afterwards (docs/ops/azure.md, Moving DNS). Not part of main.bicep: a release never touches DNS.
targetScope = 'resourceGroup'

var ttl = 300
// Heroku's addresses for the bare domains; a DNS zone can't hold a CNAME there
var heroku = ['3.33.193.101', '15.197.246.237', '52.223.46.195', '99.83.183.127']
// App Service asks for this before it accepts a name: properties.customDomainVerificationId of the web apps
var asuid = 'F5DDFBEEEC08939EB12A80578B5EF0560A032640C1DA130098CC1EE9FB562257'

resource app 'Microsoft.Network/dnsZones@2018-05-01' = {
  name: 'attnd.app'
  location: 'global'

  resource root 'A' = { name: '@', properties: { TTL: ttl, ARecords: [for ip in heroku: { ipv4Address: ip }] } }
  resource www 'CNAME' = {
    name: 'www'
    properties: { TTL: ttl, CNAMERecord: { cname: 'pointy-chameleon-lijls6az7jiu1z925z7eqseg.herokudns.com' } }
  }
  resource dev 'CNAME' = {
    name: 'dev'
    properties: { TTL: ttl, CNAMERecord: { cname: 'sinuous-rooster-h59gr1kbr9v64dmhwv9a45gj.herokudns.com' } }
  }

  // Andrew's own mail (Google Workspace)
  resource mail 'MX' = { name: '@', properties: { TTL: 3600, MXRecords: [{ preference: 1, exchange: 'smtp.google.com' }] } }
  resource rootText 'TXT' = {
    name: '@'
    properties: {
      TTL: 3600
      TXTRecords: [
        { value: ['apple-domain-verification=KRyDIxnrEP6etCmH'] }
        { value: ['google-site-verification=odDZHs7Dhg4NA2wC_2VqK9WxbOdAh0sB9uZiL9x6-PA'] }
        { value: ['v=spf1 include:_spf.google.com ~all'] }
      ]
    }
  }
  resource googleKey 'TXT' = {
    name: 'google._domainkey'
    properties: {
      TTL: 3600
      TXTRecords: [
        {
          value: [
            'v=DKIM1; k=rsa; p=MIIBIjANBgkqhkiG9w0BAQEFAAOCAQ8AMIIBCgKCAQEA9WNLuXsvaVPb/O/SYhnE5NhezZ9QGqHnRIXFYg5rc3+Uyx+HqWxVfpxSyAeKMkL1Ee6FCpSGr0knEBJBUfa++embOf5sVKZkJ15PhxHzq4IqdT0oKH8BrcqWM7D7WHvMcuta711bmKwB'
            'Yxu1uQeOssJYMi8t/2aDcroqIeZUuJECpONPPZcIGPb1pZ1kcqv6FJEWuUMlbHjZ29/gXBR/jTnCXXVmL2XobA3zYgB0gcXlSGNgmAwKy4/xGMjO2uDUBSh76uHFImtecS4m1lw7VntKzQ37Q+Vs1DUzk1fZOcqYVEc4rHfZwRZrxqE5WbXmQht0eIelfz68KQ7+BmyntwIDAQAB'
          ]
        }
      ]
    }
  }
  resource dmarc 'TXT' = {
    name: '_dmarc'
    properties: { TTL: 3600, TXTRecords: [{ value: ['v=DMARC1; p=reject; sp=reject; rua=mailto:andrew@attnd.app'] }] }
  }

  // The site's mail: Mailgun while Heroku sends it, and Azure (mailDomain in prod.bicepparam)
  resource mg 'MX' = {
    name: 'mg'
    properties: {
      TTL: ttl
      MXRecords: [{ preference: 10, exchange: 'mxa.mailgun.org' }, { preference: 10, exchange: 'mxb.mailgun.org' }]
    }
  }
  resource mgText 'TXT' = {
    name: 'mg'
    properties: {
      TTL: ttl
      TXTRecords: [
        { value: ['v=spf1 include:mailgun.org include:spf.protection.outlook.com ~all'] }
        { value: ['ms-domain-verification=4db04fda-2cee-4593-a72e-eb46620fede3'] }
      ]
    }
  }
  resource azureKeys 'CNAME' = [
    for selector in ['selector1-azurecomm-prod-net._domainkey', 'selector2-azurecomm-prod-net._domainkey']: {
      name: '${selector}.mg'
      properties: { TTL: 3600, CNAMERecord: { cname: '${selector}.azurecomm.net' } }
    }
  ]

  // Heroku's certificates come from Let's Encrypt, Azure's from DigiCert
  resource certificates 'CAA' = {
    name: '@'
    properties: {
      TTL: 3600
      caaRecords: [{ flags: 0, tag: 'issue', value: 'letsencrypt.org' }, { flags: 0, tag: 'issue', value: 'digicert.com' }]
    }
  }

  resource asuids 'TXT' = [
    for name in ['asuid', 'asuid.www', 'asuid.dev']: {
      name: name
      properties: { TTL: 3600, TXTRecords: [{ value: [asuid] }] }
    }
  ]
}

// Mail to attnd.site was forwarded by Namecheap, which only does that on its own nameservers: not carried over.
resource site 'Microsoft.Network/dnsZones@2018-05-01' = {
  name: 'attnd.site'
  location: 'global'

  resource root 'A' = { name: '@', properties: { TTL: ttl, ARecords: [for ip in heroku: { ipv4Address: ip }] } }
  resource dev 'CNAME' = {
    name: 'dev'
    properties: { TTL: ttl, CNAMERecord: { cname: 'genetic-salmon-1jo14r3peboo8qusoemv7xrz.herokudns.com' } }
  }
  resource asuids 'TXT' = [
    for name in ['asuid', 'asuid.dev']: {
      name: name
      properties: { TTL: 3600, TXTRecords: [{ value: [asuid] }] }
    }
  ]
}

output nameservers object = { app: app.properties.nameServers, site: site.properties.nameServers }
