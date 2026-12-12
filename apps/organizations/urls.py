from django.urls import path

from .views import (
    accept_organization_invitation,
    organization_create,
    organization_detail,
    organization_list,
)

urlpatterns = [
    path('', organization_list, name='organization_list'),
    path('create/', organization_create, name='organization_create'),
    path(
        'invitations/<str:token>/accept/',
        accept_organization_invitation,
        name='organization_invitation_accept',
    ),
    path('<uuid:organization_id>/', organization_detail, name='organization_detail'),
]
