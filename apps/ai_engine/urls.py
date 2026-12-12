from django.urls import path

from .views import ai_config, problem_analysis_detail, start_analysis

urlpatterns = [
    path("config/", ai_config, name="ai_config"),
    path("problems/<uuid:problem_id>/", problem_analysis_detail, name="problem_analysis_detail"),
    path("problems/<uuid:problem_id>/start/", start_analysis, name="start_problem_analysis"),
]
