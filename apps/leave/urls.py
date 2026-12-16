from django.urls import path
from . import views

app_name = "leave"

urlpatterns = [
    path("dashboard/", views.leave_dashboard, name="dashboard"),
    path("my-requests/", views.my_leave_requests, name="my_requests"),
    path("requests/", views.leave_requests, name="requests"),
    path("allocation-requests/", views.leave_allocation_requests, name="allocation_requests"),
    path("allocations/", views.leave_allocations, name="allocations"),
    path("restricted/", views.restricted_leaves, name="restricted"),
    path("holidays/", views.holidays, name="holidays"),
    path("configuration/", views.leave_configuration, name="configuration"),
    # Alias
    path("types/", views.leave_configuration, name="types"),
]
