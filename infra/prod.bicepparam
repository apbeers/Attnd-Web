using 'main.bicep'

param name = 'attnd-prod'
param suffix = 'vggsor'
param vaultName = 'kv-vggsorzeo7nqq'
param budgetStart = '2027-01-01'
param alertEmail = 'andrew@attnd.app'
param mailDomain = 'mg.attnd.app'
param mailDomainReady = true
param settings = {
  ENVIRONMENT: 'production'
  SITE_URL: 'https://attnd.app'
  SITES_HOST: 'attnd.site'
  FIRST_EVENT_ID: '1000'
  GEO_BLOCK_MODE: 'monitor'
  SIGNUPS_OPEN: '0'
  STATIC_API_KEY_ENABLED: '0'
}
