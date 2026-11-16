from django.urls import path
from .integration_views import AccountingHealthView, DailyAccountingReportView, AccountingReceiptsView, AccountingInvoicesView
urlpatterns = [path('health/',AccountingHealthView.as_view()),path('daily-report/',DailyAccountingReportView.as_view()),path('receipts/',AccountingReceiptsView.as_view()),path('invoices/',AccountingInvoicesView.as_view())]
