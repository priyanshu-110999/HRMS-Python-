from django.urls import path
from . import views

app_name = "payroll"

urlpatterns = [
    path("dashboard/", views.payroll_dashboard, name="dashboard"),
    path("payslips/", views.payslips, name="payslips"),
    path("payslips/<int:pk>/", views.payslip_detail, name="payslip_detail"),
    path("loans/", views.loans_advances, name="loans"),
    path("reimbursements/", views.reimbursements, name="reimbursements"),
    path("contracts/", views.contracts, name="contracts"),
    path("income-tax/", views.income_tax, name="income_tax"),
    path("component-report/", views.component_report, name="component_report"),
    path("configuration/", views.payroll_configuration, name="configuration"),
]
