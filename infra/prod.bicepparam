using 'main.bicep'

param name = 'attnd-prod'
param suffix = 'vggsor'
param vaultName = 'kv-vggsorzeo7nqq'
param budgetStart = '2027-01-01'
param alertEmail = 'andrew@attnd.app'
param mailDomain = 'mg.attnd.app'
param settings = {
  ENVIRONMENT: 'production'
  SITE_URL: 'https://attnd-prod-vggsor.azurewebsites.net'
  SITES_HOST: 'attnd.site'
  FIRST_EVENT_ID: '1000'
  GEO_BLOCK_MODE: 'monitor'
  SIGNUPS_OPEN: '0'
  STATIC_API_KEY_ENABLED: '0'
  // Quiet while Heroku still serves attnd.app
  EMAIL_ALLOWED_RECIPIENTS: 'andrew@attnd.app'
  STAFF_ALERTS_OFF: 'all'
  LEAVE_OFF: 'INDEXNOW_KEY,STRIPE_SECRET_KEY,STRIPE_WEBHOOK_SECRET'
}
