"""/journey/ (docs/system/journey.md): every view answers 404 unless JOURNEY_CI_KEY is set, never on production."""
from django.urls import path

from journey import views

urlpatterns = [
    path('api/runs/', views.create_run, name='journey_runs'),
    path('api/runs/<str:token>/', views.run_detail, name='journey_run'),
    path('api/runs/<str:token>/event/', views.run_event, name='journey_run_event'),
    path('api/runs/<str:token>/price/', views.run_price, name='journey_price'),
    path('api/runs/<str:token>/marks/', views.run_marks, name='journey_marks'),
    path('api/runs/<str:token>/inspect/', views.run_inspect, name='journey_inspect'),
    path('api/runs/<str:token>/health/', views.run_health, name='journey_health'),
    path('api/runs/<str:token>/finish/', views.run_finish, name='journey_finish'),
    path('api/runs/<str:token>/cleanup/', views.run_cleanup, name='journey_cleanup'),
    path('api/runs/<str:token>/qr.png', views.run_qr, name='journey_qr'),
    path('attend/<str:attend>/', views.attend_page, name='journey_attend'),
    path('attend/<str:attend>/qr.png', views.attend_qr, name='journey_attend_qr'),
    path('api/attend/<str:attend>/marks/', views.attend_marks, name='journey_attend_marks'),
    path('site/<str:token>/', views.site_home, name='journey_site'),
    path('site/<str:token>/schedule/', views.site_schedule, name='journey_site_schedule'),
    path('site/<str:token>/map/', views.site_map, name='journey_site_map'),
    path('site/<str:token>/faq/', views.site_faq, name='journey_site_faq'),
    path('site/<str:token>/workshop-schedule.pdf', views.site_pdf, name='journey_site_pdf'),
    path('site/<str:token>/festival-map.png', views.site_map_image, name='journey_site_map_image'),
]
