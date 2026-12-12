from django.urls import path

from .views import problem_detail, problem_list, problem_submit

urlpatterns = [
    path("", problem_list, name="problem_list"),
    path("submit/", problem_submit, name="problem_submit"),
    path("<uuid:problem_id>/", problem_detail, name="problem_detail"),
]
