from django.urls import path

from diagnostics import views, views_logs

app_name = 'diagnostics'
urlpatterns = [
    path('', views.overview, name='overview'),
    # Platform → Logs (docs/shared/logging.md §7): everything reads through diagnostics/query.py
    path('logs/', views_logs.search, name='logs'),
    path('logs/errors/', views_logs.error_list, name='log_errors'),
    path('logs/errors/<int:group_id>/', views_logs.error_detail, name='log_error'),
    path('logs/errors/<int:group_id>/status/', views_logs.error_status, name='log_error_status'),
    path('logs/slow/', views_logs.slow, name='log_slow'),
    path('logs/request/<str:req_id>/', views_logs.request_detail, name='log_request'),
    path('logs/event/', views_logs.event_timeline, name='log_event'),
    path('logs/session/<str:session_id>/', views_logs.session_view, name='log_session'),
    path('logs/tasks/', views_logs.task_list, name='log_tasks'),
    path('logs/tasks/<int:run_id>/', views_logs.task_detail, name='log_task'),
    path('s/<str:code>/', views.session_detail, name='session'),
    path('s/<str:code>/entries.json', views.session_entries, name='session_entries'),
    path('s/<str:code>/export.jsonl', views.session_export, name='session_export'),
    path('s/<str:code>/delete/', views.session_delete, name='session_delete'),
    path('reports/', views.reports, name='reports'),
    path('reports/<int:pk>/', views.report_detail, name='report'),
    path('answers/', views.answer_reports, name='answer_reports'),  # API-033 "Report this answer"
    path('answers/<int:pk>/', views.answer_report, name='answer_report'),
    path('endpoints/', views.endpoints, name='endpoints'),
    path('symbols/', views.symbols, name='symbols'),
]
