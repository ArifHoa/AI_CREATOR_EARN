from django.urls import path

from .views import catalog, template_detail

urlpatterns = [
    path("", catalog, name="problem_catalog"),
    path("<slug:slug>/", template_detail, name="problem_template_detail"),
]
