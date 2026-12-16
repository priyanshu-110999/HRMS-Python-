from django.urls import path
from . import views

app_name = "recruitment"

urlpatterns = [
    path("dashboard/", views.recruitment_dashboard, name="dashboard"),
    path("pipeline/", views.pipeline_view, name="pipeline"),
    path("open-recruitments/", views.open_recruitments_board, name="open_recruitments"),
    path("candidates/", views.candidates_view, name="candidates"),
    path("interviews/", views.interviews_view, name="interviews"),
    path("jobs/", views.open_recruitments, name="jobs"),
    path("surveys/", views.surveys_view, name="surveys"),
    path("skill-zone/", views.skill_zone_view, name="skill_zone"),
    path("configuration/", views.recruitment_configuration, name="configuration"),
]
