"""Platform → Books (`/console/platform/books/`; docs/web/bookkeeping.md). Its own namespace (`books`, superuser
audience in agent/registry.py NAMESPACE_AUDIENCE)."""
from django.urls import path

from platform_admin import views_books as v

app_name = 'books'
urlpatterns = [
    path('', v.home, name='home'),
    path('expenses/new/', v.expense_new, name='expense_new'),
    path('expenses/<int:expense_id>/', v.expense_edit, name='expense'),
    path('expenses/<int:expense_id>/delete/', v.expense_delete, name='expense_delete'),
    path('expenses/<int:expense_id>/receipt/', v.receipt, name='receipt'),
    path('owner/new/', v.owner_new, name='owner_new'),
    path('owner/<int:entry_id>/', v.owner_edit, name='owner_entry'),
    path('owner/<int:entry_id>/delete/', v.owner_delete, name='owner_delete'),
    path('statements/upload/', v.statement_upload, name='statement_upload'),
    path('statements/lines/<int:line_id>/', v.line_resolve, name='line_resolve'),
    path('stripe/sync/', v.stripe_sync, name='stripe_sync'),
    path('transactions.csv', v.transactions_csv, name='transactions_csv'),
    path('schedule-c.csv', v.summary_csv, name='summary_csv'),
]
