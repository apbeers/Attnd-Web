from django.urls import path

from prospects import views

app_name = 'prospects'
urlpatterns = [
    path('', views.prospect_list, name='list'),
    path('export.csv', views.export_csv, name='export'),
    path('new/', views.prospect_new, name='new'),
    path('<int:pk>/', views.prospect_detail, name='detail'),
    path('<int:pk>/edit/', views.prospect_edit, name='edit'),
    path('<int:pk>/contacts/', views.prospect_contact, name='contact'),
    path('<int:pk>/delete/', views.prospect_delete, name='delete'),
    path('<int:pk>/pitch/', views.pitch, name='pitch'),
    path('<int:pk>/pitch-page/', views.pitch_link, name='pitch_link'),
    path('home-page/', views.feature_on_home, name='feature_on_home'),
    path('home-page/cities/', views.set_home_card_cities, name='set_home_card_cities'),
    path('events/unpublish/', views.unpublish_events, name='unpublish_events'),
    path('pitches/<int:pitch_id>/status/', views.pitch_status, name='pitch_status'),
    path('do-not-contact/', views.dnc_email, name='dnc_email'),
    path('pipeline/', views.pipeline, name='pipeline'),
    path('recaps/', views.recap, name='recap'),
    path('playbook/', views.playbook, name='playbook'),
    path('runs/', views.runs, name='runs'),
    path('runs/<int:pk>/', views.run_detail, name='run'),
    path('settings/', views.settings_view, name='settings'),
    path('claims/', views.claims_view, name='claims'),
]
