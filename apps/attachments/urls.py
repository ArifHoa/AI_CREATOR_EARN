from django.urls import path

from .views import secure_attachment

urlpatterns = [
    path("<uuid:attachment_id>/", secure_attachment, name="secure_attachment"),
]
