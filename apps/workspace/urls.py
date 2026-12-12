from django.urls import path

from .views import (
    data_analysis,
    editor,
    execution_monitor,
    notifications,
    reports,
    review_center,
    security_center,
    solution_create,
    solution_detail,
    solution_list,
    test_reports,
)

urlpatterns = [
    path("editor/", editor, name="workspace_editor_root"),
    path("solutions/", solution_list, name="solution_list"),
    path("solutions/create/", solution_create, name="solution_create"),
    path("solutions/<uuid:solution_id>/", solution_detail, name="solution_detail"),
    path("solutions/<uuid:solution_id>/editor/", editor, name="workspace_editor"),
    path("reports/", reports, name="workspace_reports"),
    path("execution/", execution_monitor, name="execution_monitor"),
    path("tests/", test_reports, name="test_reports"),
    path("reviews/", review_center, name="review_center"),
    path("data/", data_analysis, name="data_analysis"),
    path("security/", security_center, name="security_center"),
    path("notifications/", notifications, name="notifications"),
]
