from django.urls import path
from .views import CustomersReport, MarketersReport, SalesReport
urlpatterns = [path("customers/", CustomersReport.as_view()), path("marketers/", MarketersReport.as_view()), path("sales/", SalesReport.as_view())]
