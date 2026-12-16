from django.urls import path
from . import views

app_name = "attendance"

urlpatterns = [
    path("dashboard/", views.attendance_dashboard, name="dashboard"),
    path("clock-toggle/", views.clock_toggle, name="clock_toggle"),
    path("my-attendances/", views.my_attendances, name="my_attendances"),
    path("records/", views.attendance_list, name="list"),
    path("requests/", views.attendance_requests, name="requests"),
    path("checkin-log/", views.checkin_log, name="checkin_log"),
    path("late-early/", views.late_come_early_out, name="late_early"),
    path("monthly-summary/", views.monthly_summary, name="monthly_summary"),
    path("time-policies/", views.time_policies, name="time_policies"),
    path("hour-account/", views.hour_account, name="hour_account"),
]
