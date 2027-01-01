// Email delivery reports: Event Grid posts them to the site (platform_admin/views_email.py azure_events).
param topic string
param source string
param host string
@secure()
param key string

resource events 'Microsoft.EventGrid/systemTopics@2025-02-15' = {
  name: topic
  location: 'global'
  properties: { source: source, topicType: 'Microsoft.Communication.CommunicationServices' }
  resource reports 'eventSubscriptions' = {
    name: 'delivery-reports'
    properties: {
      eventDeliverySchema: 'EventGridSchema'
      filter: { includedEventTypes: ['Microsoft.Communication.EmailDeliveryReportReceived'] }
      destination: { endpointType: 'WebHook', properties: { endpointUrl: 'https://${host}/email/azure/${key}/' } }
    }
  }
}
