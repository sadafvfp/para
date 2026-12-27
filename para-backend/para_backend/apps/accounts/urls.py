from django.urls import path

from .views import (
    ChangePasswordView,
    CheckUsernameView,
    GeneratePasswordView,
    ProfileView,
    RegisterView,
    ResetPasswordView,
    SuggestUsernameView,
    UserAccessGrantCreateView,
    UserAccessGrantDeleteView,
    UserAccessView,
    UserDetailView,
    UserListView,
)
from .views_panel import (
    AuditLogListView,
    GroupAccessGrantCreateView,
    GroupAccessGrantDeleteView,
    GroupAccessView,
    GroupDetailView,
    GroupListCreateView,
    PermissionListView,
)

urlpatterns = [
    path("register/", RegisterView.as_view(), name="accounts-register"),
    path("profile/", ProfileView.as_view(), name="accounts-profile"),
    path(
        "password/change/",
        ChangePasswordView.as_view(),
        name="accounts-change-password",
    ),
    path(
        "suggest-username/",
        SuggestUsernameView.as_view(),
        name="accounts-suggest-username",
    ),
    path(
        "check-username/",
        CheckUsernameView.as_view(),
        name="accounts-check-username",
    ),
    path(
        "generate-password/",
        GeneratePasswordView.as_view(),
        name="accounts-generate-password",
    ),
    path("users/", UserListView.as_view(), name="accounts-user-list"),
    path("users/<uuid:uuid>/", UserDetailView.as_view(), name="accounts-user-detail"),
    path(
        "users/<uuid:uuid>/access/",
        UserAccessView.as_view(),
        name="accounts-user-access",
    ),
    path(
        "users/<uuid:uuid>/access/grants/",
        UserAccessGrantCreateView.as_view(),
        name="accounts-user-access-grant-create",
    ),
    path(
        "users/<uuid:uuid>/access/grants/<int:grant_id>/",
        UserAccessGrantDeleteView.as_view(),
        name="accounts-user-access-grant-delete",
    ),
    path(
        "users/<uuid:uuid>/reset-password/",
        ResetPasswordView.as_view(),
        name="accounts-reset-password",
    ),
    path("groups/", GroupListCreateView.as_view(), name="accounts-group-list"),
    path("groups/<int:pk>/", GroupDetailView.as_view(), name="accounts-group-detail"),
    path(
        "groups/<int:pk>/access/",
        GroupAccessView.as_view(),
        name="accounts-group-access",
    ),
    path(
        "groups/<int:pk>/access/grants/",
        GroupAccessGrantCreateView.as_view(),
        name="accounts-group-access-grant-create",
    ),
    path(
        "groups/<int:pk>/access/grants/<int:grant_id>/",
        GroupAccessGrantDeleteView.as_view(),
        name="accounts-group-access-grant-delete",
    ),
    path("audit-logs/", AuditLogListView.as_view(), name="accounts-audit-log-list"),
    path("permissions/", PermissionListView.as_view(), name="accounts-permission-list"),
]
