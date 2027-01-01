using 'main.bicep'

param name = 'attnd-dev'
param suffix = '7bzbs4'
param vaultName = 'kv-7bzbs4cemlfqu'
param budgetStart = '2027-01-01'
param alertEmail = 'andrew@attnd.app'
param senderName = 'Attnd dev'
param settings = {
  ENVIRONMENT: 'dev'
  SITE_URL: 'https://dev.attnd.app'
  SITES_HOST: 'dev.attnd.site'
  FIRST_EVENT_ID: '10000'
  SEE_IT_WORK: '1'
  STUDIO_AI_PROVIDER: 'anthropic'
}
