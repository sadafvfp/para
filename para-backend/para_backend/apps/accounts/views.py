from dj_rest_auth.views import LoginView
from django.contrib.auth import update_session_auth_hash
from django.middleware.csrf import get_token
from django.shortcuts import get_object_or_404
from django.utils.decorators import method_decorator
from django.utils.translation import gettext_lazy as _
from django.views.decorators.csrf import csrf_protect, ensure_csrf_cookie
from django_filters.rest_framework import DjangoFilterBackend
from rest_framework import generics, status
from rest_framework.exceptions import PermissionDenied
from rest_framework.filters import OrderingFilter, SearchFilter
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from para_backend.apps.device.access_control import StationAccessService
from para_backend.apps.device.models import (
    AccessScope,
    HistoricalAccessLevel,
    StationAccessGrant,
)
from . import login_rate_limit
from .filters import UserFilter
from .models import User
from .permissions import IsSuperUser
from .serializers.user import (
    AdminUserSerializer,
    ChangePasswordSerializer,
    CheckUsernameSerializer,
    GeneratePasswordSerializer,
    ProfileSerializer,
    SetPasswordSerializer,
    StationAccessGrantCreateSerializer,
    SuggestUsernameSerializer,
    UserAccessInputSerializer,
    UserListSerializer,
    UserProfileUpdateSerializer,
)
from .services import UserService


@method_decorator(ensure_csrf_cookie, name="dispatch")
class CsrfTokenView(APIView):
    """Issues a fresh CSRF cookie and returns the token for SPA clients prior to login/logout."""

    permission_classes = [AllowAny]

    def get(self, request, *args, **kwargs):
        return Response(
            {"detail": "CSRF cookie set.", "csrfToken": get_token(request)},
            status=status.HTTP_200_OK,
        )


class AuthSessionView(APIView):
    """Read-only current authentication status for public and panel frontends."""

    permission_classes = [AllowAny]

    def get(self, request, *args, **kwargs):
        user = request.user
        if not user or not user.is_authenticated:
            return Response(
                {
                    "authenticated": False,
                    "username": None,
                    "is_superuser": False,
                    "is_staff": False,
                },
                status=status.HTTP_200_OK,
            )
        return Response(
            {
                "authenticated": True,
                "username": user.username,
                "is_superuser": bool(user.is_superuser),
                "is_staff": bool(user.is_staff),
            },
            status=status.HTTP_200_OK,
        )


@method_decorator(csrf_protect, name="dispatch")
class CustomLoginView(LoginView):
    def post(self, request, *args, **kwargs):
        self.request = request
        ip = login_rate_limit.get_client_ip(request)
        username_key = login_rate_limit.normalize_username(
            request.data.get("username")
        )

        blocked = login_rate_limit.check_blocked(ip, username_key)
        if blocked is not None:
            return login_rate_limit.lockout_response(
                blocked.retry_after_seconds, blocked.scope
            )

        payload = self.request.data.copy() if hasattr(self.request.data, "copy") else dict(self.request.data)
        raw_username = payload.get("username")
        if isinstance(raw_username, str) and raw_username.strip():
            # Match case-insensitively against unique_user_username_ci so typing
            # "Admin" resolves to stored "admin" seamlessly.
            matched_username = (
                User.objects.filter(username__iexact=raw_username.strip())
                .values_list("username", flat=True)
                .first()
            )
            if matched_username:
                payload["username"] = matched_username

        self.serializer = self.get_serializer(data=payload)
        if not self.serializer.is_valid():
            if login_rate_limit.is_auth_failure(self.serializer.errors):
                limit_status = login_rate_limit.record_failures(ip, username_key)
                if limit_status.locked:
                    return login_rate_limit.lockout_response(
                        limit_status.retry_after_seconds or 1,
                        limit_status.scope or "ip",
                    )
                return Response(
                    {
                        **self.serializer.errors,
                        "login_rate_limit": limit_status.as_dict(),
                    },
                    status=status.HTTP_400_BAD_REQUEST,
                )
            return Response(
                self.serializer.errors, status=status.HTTP_400_BAD_REQUEST
            )

        self.login()
        login_rate_limit.clear(ip, username_key)
        data = {
            "username": self.user.username,
            "is_superuser": self.user.is_superuser,
        }
        return Response(data, status=status.HTTP_200_OK)


class RegisterView(generics.CreateAPIView):
    """Only a superuser can create a superuser or a regular user."""

    permission_classes = [IsSuperUser]
    serializer_class = AdminUserSerializer


class ProfileView(generics.RetrieveUpdateAPIView):
    """The signed-in user can read their profile and change only their username."""

    permission_classes = [IsAuthenticated]
    serializer_class = ProfileSerializer
    http_method_names = ["get", "put", "head", "options"]

    def get_object(self):
        return self.request.user


class ChangePasswordView(generics.GenericAPIView):
    """Any user can change their own password after confirming the current one."""

    permission_classes = [IsAuthenticated]
    serializer_class = ChangePasswordSerializer

    def post(self, request, *args, **kwargs):
        serializer = self.get_serializer(instance=request.user, data=request.data)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        if hasattr(request, "session"):
            update_session_auth_hash(request, request.user)
        return Response(status=status.HTTP_204_NO_CONTENT)


class UserListView(generics.ListAPIView):
    """Only a superuser can list users with their station access summaries."""

    queryset = (
        User.objects.prefetch_related(
            "station_access_grants",
            "groups__station_access_grants",
        )
        .order_by("-date_joined")
    )
    permission_classes = [IsSuperUser]
    serializer_class = UserListSerializer
    filter_backends = [DjangoFilterBackend, SearchFilter, OrderingFilter]
    filterset_class = UserFilter
    search_fields = ["username", "email", "first_name", "last_name", "mobile_number"]
    ordering_fields = [
        "username",
        "email",
        "first_name",
        "last_name",
        "date_joined",
        "last_login",
        "is_active",
    ]
    ordering = ["-date_joined"]


class UserAccessView(generics.GenericAPIView):
    """
    Superuser reads or atomically replaces a single user's historical-data
    station access grants (all stations, categories, explicit stations/sub-devices,
    and optional group memberships) without affecting any other user.
    """

    permission_classes = [IsSuperUser]
    serializer_class = UserAccessInputSerializer
    queryset = User.objects.prefetch_related(
        "station_access_grants",
        "groups__station_access_grants",
    )
    lookup_field = "uuid"

    def get(self, request, *args, **kwargs):
        target = self.get_object()
        level = request.query_params.get(
            "access_level", HistoricalAccessLevel.HISTORY_READ
        )
        if level not in HistoricalAccessLevel.values:
            return Response(
                {"access_level": [_("Invalid access level.")]},
                status=status.HTTP_400_BAD_REQUEST,
            )
        return Response(StationAccessService.get_user_access_summary(target, level=level))

    def put(self, request, *args, **kwargs):
        target = self.get_object()
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data

        summary = StationAccessService.set_user_access(
            target,
            all_stations=data.get("all_stations", False),
            categories=data.get("categories", ()),
            device_ids=data.get("device_ids", ()),
            sub_device_ids=data.get("sub_device_ids", ()),
            group_ids=data.get("group_ids", None),
            level=data.get("access_level", HistoricalAccessLevel.HISTORY_READ),
            granted_by=request.user,
            expires_at=data.get("expires_at"),
        )
        UserService.record_audit(
            request.user,
            "UPDATE_ACCESS",
            target,
            changes={
                "access_level": summary["access_level"],
                "all_stations": summary["all_stations"],
                "categories": summary["categories"],
                "device_ids": summary["device_ids"],
                "sub_device_ids": summary["sub_device_ids"],
                "group_ids": [g["id"] for g in summary["groups"]],
            },
        )
        return Response(summary, status=status.HTTP_200_OK)


class UserAccessGrantCreateView(generics.GenericAPIView):
    """Superuser adds one explicit access grant to a user (idempotent)."""

    permission_classes = [IsSuperUser]
    serializer_class = StationAccessGrantCreateSerializer
    queryset = User.objects.all()
    lookup_field = "uuid"

    def post(self, request, *args, **kwargs):
        target = self.get_object()
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data

        scope = data["scope"]
        common = {
            "user": target,
            "level": data.get("access_level", HistoricalAccessLevel.HISTORY_READ),
            "granted_by": request.user,
            "expires_at": data.get("expires_at"),
            "notes": data.get("notes", ""),
        }
        if scope == AccessScope.ALL:
            grant = StationAccessService.grant_all(**common)
        elif scope == AccessScope.CATEGORY:
            grant = StationAccessService.grant_category(data["category"], **common)
        elif scope == AccessScope.DEVICE:
            grant = StationAccessService.grant_device(data["device"], **common)
        else:
            grant = StationAccessService.grant_sub_device(data["sub_device"], **common)

        UserService.record_audit(
            request.user,
            "GRANT_ACCESS",
            grant,
            changes={
                "target_user_uuid": str(target.uuid),
                "scope": grant.scope,
                "category": grant.category,
                "device_id": grant.device_id,
                "sub_device_id": grant.sub_device_id,
                "access_level": grant.access_level,
            },
        )
        summary = StationAccessService.get_user_access_summary(
            target, level=grant.access_level
        )
        return Response(
            {"grant_id": grant.pk, "access": summary},
            status=status.HTTP_201_CREATED,
        )


class UserAccessGrantDeleteView(generics.GenericAPIView):
    """Superuser revokes a single grant belonging to a user without affecting others."""

    permission_classes = [IsSuperUser]
    queryset = User.objects.all()
    lookup_field = "uuid"

    def delete(self, request, *args, **kwargs):
        target = self.get_object()
        grant = get_object_or_404(
            StationAccessGrant,
            pk=kwargs["grant_id"],
            user=target,
        )
        access_level = grant.access_level
        changes = {
            "target_user_uuid": str(target.uuid),
            "scope": grant.scope,
            "category": grant.category,
            "device_id": grant.device_id,
            "sub_device_id": grant.sub_device_id,
            "access_level": access_level,
        }
        UserService.record_audit(request.user, "REVOKE_ACCESS", grant, changes=changes)
        StationAccessService.revoke_grant(grant)
        return Response(
            StationAccessService.get_user_access_summary(target, level=access_level),
            status=status.HTTP_200_OK,
        )


class SuggestUsernameView(generics.GenericAPIView):
    """
    Superuser suggests an editable username from a source station, manually
    entered province/city initials, and mobile number, plus availability status.
    """

    permission_classes = [IsSuperUser]
    serializer_class = SuggestUsernameSerializer

    def post(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        return Response(serializer.generate(), status=status.HTTP_200_OK)


class CheckUsernameView(generics.GenericAPIView):
    """Superuser checks case-insensitive availability for a manually edited username."""

    permission_classes = [IsSuperUser]
    serializer_class = CheckUsernameSerializer

    def get(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.query_params)
        serializer.is_valid(raise_exception=True)
        return Response(serializer.check_availability(), status=status.HTTP_200_OK)


class GeneratePasswordView(generics.GenericAPIView):
    """Superuser generates a validated random password (default 8 characters)."""

    permission_classes = [IsSuperUser]
    serializer_class = GeneratePasswordSerializer

    def post(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        return Response(serializer.generate(), status=status.HTTP_200_OK)


class ResetPasswordView(generics.GenericAPIView):
    """A superuser resets another user's password. They cannot reset their own."""

    permission_classes = [IsSuperUser]
    serializer_class = SetPasswordSerializer
    queryset = User.objects.all()
    lookup_field = "uuid"

    def post(self, request, *args, **kwargs):
        target = self.get_object()
        if target.pk == request.user.pk:
            raise PermissionDenied(_("You cannot reset your own password."))
        serializer = self.get_serializer(
            data=request.data,
            context={**self.get_serializer_context(), "target_user": target},
        )
        serializer.is_valid(raise_exception=True)
        UserService.change_password(
            user=target, new_password=serializer.validated_data["new_password"]
        )
        UserService.record_audit(
            request.user,
            "RESET_PASSWORD",
            target,
            changes={"target_user_uuid": str(target.uuid)},
        )
        return Response(status=status.HTTP_204_NO_CONTENT)


class UserDetailView(generics.RetrieveUpdateDestroyAPIView):
    """A superuser reads, edits, or deletes another user. They cannot edit or delete themselves."""

    permission_classes = [IsSuperUser]
    queryset = User.objects.prefetch_related(
        "station_access_grants",
        "groups__station_access_grants",
    )
    lookup_field = "uuid"
    http_method_names = ["get", "put", "delete", "head", "options"]

    def get_serializer_class(self):
        if self.request.method == "PUT":
            return UserProfileUpdateSerializer
        return UserListSerializer

    def update(self, request, *args, **kwargs):
        if self.get_object().pk == request.user.pk:
            raise PermissionDenied(_("You cannot change your own profile."))
        return super().update(request, *args, **kwargs)

    def perform_destroy(self, instance):
        if instance.pk == self.request.user.pk:
            raise PermissionDenied(_("You cannot delete your own account."))
        UserService.record_audit(
            self.request.user,
            "DELETE",
            instance,
            changes={"username": instance.username, "uuid": str(instance.uuid)},
        )
        instance.delete()
