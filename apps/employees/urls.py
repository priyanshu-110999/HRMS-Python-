from django.urls import path
from . import views

app_name = "employees"

urlpatterns = [
    path("dashboard/", views.employee_dashboard, name="dashboard"),
    path("", views.employee_list, name="list"),
    path("create/", views.employee_create_tabs, name="create"),
    path("<int:pk>/", views.employee_detail, name="detail"),
    path("<int:pk>/edit/", views.employee_edit, name="edit"),
    path("bulk-update/", views.employee_bulk_update, name="bulk_update"),
    path("export/", views.employee_export_csv, name="export_csv"),
    path("import/", views.employee_import_csv, name="import_csv"),
    path("org-chart/", views.org_chart, name="org_chart"),
    path("requests/", views.requests_hub, name="requests"),
    path("work-schedules/", views.work_schedules, name="work_schedules"),
    path("policies-discipline/", views.policies_discipline, name="policies_discipline"),
    path("configuration/", views.configuration, name="configuration"),
    # Compatibility aliases
    path("document-requests/", views.requests_hub, name="doc_requests"),
    path("disciplinary/", views.policies_discipline, name="disciplinary"),
    path("policies/", views.policies_discipline, name="policies"),
    path("settings/", views.configuration, name="org_settings"),
]
