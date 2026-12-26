from datetime import timedelta

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.utils import timezone
import pytest
from rest_framework.test import APIRequestFactory, force_authenticate

from para_backend.apps.api_public.views.history import (
    AirHistoryOnlineListAPIView,
    AirHistoryOnlineSusListAPIView,
    AirHistoryOnlineTestListAPIView,
)
from para_backend.apps.api_public.views.station import (
    AccessibleStationsListAPIView,
    StationListAPIView,
)
from para_backend.apps.device.access_control import StationAccessService
from para_backend.apps.device.models import (
    AccessScope,
    Device,
    DeviceCategory,
    DeviceStatus,
    DeviceType,
    HistoricalAccessLevel,
    StationAccessGrant,
    SubDevice,
    SubDeviceType,
)

User = get_user_model()


def _station(
    device_id,
    *,
    device_type=DeviceType.SAPA,
    status=DeviceStatus.PRODUCTION,
    province="Fars",
    city="Shiraz",
    name=None,
):
    return Device.objects.create(
        device_type=device_type,
        device_id=device_id,
        status=status,
        province=province,
        city=city,
        station_name=name or f"Station-{device_type}-{device_id}",
    )


@pytest.mark.django_db
class TestStationAccessScenarios:
    def test_single_multi_category_all_shared_and_isolated_revocation(self):
        air_1 = _station(8001, device_type=DeviceType.SAPA)
        air_2 = _station(8002, device_type=DeviceType.OSPM)
        sound_1 = _station(8003, device_type=DeviceType.OSPL)
        sound_2 = _station(8004, device_type=DeviceType.OSPLC1)
        water_1 = _station(8005, device_type=DeviceType.PHMETER)

        u_single = User.objects.create_user(username="u.single", password="pw")
        u_multi = User.objects.create_user(username="u.multi", password="pw")
        u_air = User.objects.create_user(username="u.air", password="pw")
        u_sound = User.objects.create_user(username="u.sound", password="pw")
        u_all = User.objects.create_user(username="u.all", password="pw")
        u_shared = User.objects.create_user(username="u.shared", password="pw")
        u_super = User.objects.create_superuser(username="u.super", password="pw")

        # 1. Single station
        StationAccessService.grant_device(air_1, user=u_single)
        assert set(
            StationAccessService.filter_accessible_devices(u_single).values_list("pk", flat=True)
        ) == {air_1.pk}

        # 2. Multiple stations across categories
        StationAccessService.grant_device(air_1, user=u_multi)
        StationAccessService.grant_device(sound_1, user=u_multi)
        StationAccessService.grant_device(water_1, user=u_multi)
        assert set(
            StationAccessService.filter_accessible_devices(u_multi).values_list("pk", flat=True)
        ) == {air_1.pk, sound_1.pk, water_1.pk}

        # 3. All air-quality stations (1 grant row)
        StationAccessService.grant_category(DeviceCategory.AIR, user=u_air)
        assert set(
            StationAccessService.filter_accessible_devices(u_air).values_list("pk", flat=True)
        ) == {air_1.pk, air_2.pk}

        # 4. All noise-monitoring stations (1 grant row)
        StationAccessService.grant_category(DeviceCategory.SOUND, user=u_sound)
        assert set(
            StationAccessService.filter_accessible_devices(u_sound).values_list("pk", flat=True)
        ) == {sound_1.pk, sound_2.pk}

        # 5. All stations regardless of category (1 grant row, NOT superuser/staff)
        StationAccessService.grant_all(user=u_all)
        assert not u_all.is_superuser and not u_all.is_staff
        assert set(
            StationAccessService.filter_accessible_devices(u_all).values_list("pk", flat=True)
        ) == {air_1.pk, air_2.pk, sound_1.pk, sound_2.pk, water_1.pk}

        # 6. Newly added station is automatically included for category & all users (0 extra rows!)
        air_new = _station(8006, device_type=DeviceType.SATA)
        assert StationAccessService.can_access_device(u_air, air_new)
        assert StationAccessService.can_access_device(u_all, air_new)
        assert not StationAccessService.can_access_device(u_single, air_new)
        assert not StationAccessService.can_access_device(u_sound, air_new)

        # 7. Superuser automatically accesses everything with 0 explicit grants
        assert StationAccessGrant.objects.filter(user=u_super).count() == 0
        assert StationAccessService.can_access_device(u_super, air_new)
        assert StationAccessService.can_access_device(u_super, water_1)

        # 8. Shared station + isolated revocation
        g_shared = StationAccessService.grant_device(air_1, user=u_shared)
        assert StationAccessService.can_access_device(u_single, air_1)
        assert StationAccessService.can_access_device(u_shared, air_1)
        StationAccessService.revoke_grant(g_shared)
        assert not StationAccessService.can_access_device(u_shared, air_1)
        assert StationAccessService.can_access_device(u_single, air_1)

    def test_group_grants_expiration_inactive_users_and_subdevice_inheritance(self):
        air_parent = _station(8101, device_type=DeviceType.SAPA)
        sound_dev = _station(8102, device_type=DeviceType.OSPL)
        kit = SubDevice.objects.create(
            device_type=SubDeviceType.KIT,
            parent=air_parent,
            status=DeviceStatus.PRODUCTION,
        )

        grp = Group.objects.create(name="Air Analysts")
        StationAccessService.grant_category(DeviceCategory.AIR, group=grp)

        u1 = User.objects.create_user(username="grp.u1", password="pw")
        u2 = User.objects.create_user(username="grp.u2", password="pw")
        u1.groups.add(grp)
        u2.groups.add(grp)

        assert StationAccessService.can_access_device(u1, air_parent)
        assert StationAccessService.can_access_device(u1, kit)
        assert not StationAccessService.can_access_device(u1, sound_dev)

        # Removing u1 from group does not affect u2
        u1.groups.remove(grp)
        assert not StationAccessService.can_access_device(u1, air_parent)
        assert StationAccessService.can_access_device(u2, air_parent)

        # Direct parent device grant inherits sub-device; direct sub-device grant does NOT grant parent
        u_sub_only = User.objects.create_user(username="sub.only", password="pw")
        StationAccessService.grant_sub_device(kit, user=u_sub_only)
        assert StationAccessService.can_access_device(u_sub_only, kit)
        assert not StationAccessService.can_access_device(u_sub_only, air_parent)

        u_parent = User.objects.create_user(username="parent.only", password="pw")
        StationAccessService.grant_device(air_parent, user=u_parent)
        assert StationAccessService.can_access_device(u_parent, kit)
        assert set(
            StationAccessService.filter_accessible_sub_devices(u_parent).values_list("pk", flat=True)
        ) == {kit.pk}

        # Expired grant is denied automatically
        u_exp = User.objects.create_user(username="exp.user", password="pw")
        StationAccessService.grant_device(
            air_parent,
            user=u_exp,
            expires_at=timezone.now() - timedelta(minutes=1),
        )
        assert not StationAccessService.can_access_device(u_exp, air_parent)
        assert not StationAccessService.filter_accessible_devices(u_exp).exists()

        # Inactive user is always denied
        u2.is_active = False
        u2.save(update_fields=["is_active"])
        assert not StationAccessService.can_access_device(u2, air_parent)

    def test_db_constraints_enforce_grant_integrity(self):
        air = _station(8201, device_type=DeviceType.SAPA)
        user = User.objects.create_user(username="const.user", password="pw")
        grp = Group.objects.create(name="Const Group")

        # Both user and group set -> rejected
        g_both = StationAccessGrant(user=user, group=grp, scope=AccessScope.ALL)
        with pytest.raises(ValidationError):
            g_both.clean()
        with pytest.raises(IntegrityError):
            with transaction.atomic():
                g_both.save()

        # Scope='all' with device set -> rejected
        g_bad_target = StationAccessGrant(user=user, scope=AccessScope.ALL, device=air)
        with pytest.raises(ValidationError):
            g_bad_target.clean()
        with pytest.raises(IntegrityError):
            with transaction.atomic():
                g_bad_target.save()

        # Duplicate grant for same (user, device, access_level) -> rejected
        StationAccessGrant.objects.create(
            user=user, scope=AccessScope.DEVICE, device=air
        )
        with pytest.raises(IntegrityError):
            with transaction.atomic():
                StationAccessGrant.objects.create(
                    user=user, scope=AccessScope.DEVICE, device=air
                )

    def test_queryset_filtering_uses_constant_sql_queries(self, django_assert_num_queries):
        for i in range(20):
            _station(8300 + i, device_type=DeviceType.SAPA if i % 2 == 0 else DeviceType.OSPL)

        u_cat = User.objects.create_user(username="perf.cat", password="pw")
        StationAccessService.grant_category(DeviceCategory.AIR, user=u_cat)
        # 1 short-circuit ALL check + 1 single Device query with EXISTS semi-join = 2 queries total
        with django_assert_num_queries(2):
            ids = list(
                StationAccessService.filter_accessible_devices(u_cat).values_list("pk", flat=True)
            )
        assert len(ids) == 10

        u_all = User.objects.create_user(username="perf.all", password="pw")
        StationAccessService.grant_all(user=u_all)
        with django_assert_num_queries(2):
            all_ids = list(
                StationAccessService.filter_accessible_devices(u_all).values_list("pk", flat=True)
            )
        assert len(all_ids) == 20


@pytest.mark.django_db
class TestHistoricalEndpointAuthorizationAndSecurity:
    def test_unauthenticated_blocked_before_device_probe_and_idor_prevented(self):
        air_allowed = _station(8401, device_type=DeviceType.SAPA, name="Allowed")
        air_denied = _station(8402, device_type=DeviceType.SAPA, name="Secret")
        deactivated = _station(
            8403,
            device_type=DeviceType.SAPA,
            status=DeviceStatus.DEACTIVATED,
            name="Inactive",
        )
        sound_same_slug = _station(8404, device_type=DeviceType.OSPL, name="Allowed")

        user = User.objects.create_user(username="hist.user", password="pw")
        StationAccessService.grant_device(air_allowed, user=user)
        StationAccessService.grant_device(deactivated, user=user)

        factory = APIRequestFactory()
        history_view = AirHistoryOnlineListAPIView.as_view()
        station_view = StationListAPIView.as_view()

        # Anonymous requests fail authentication identically for existing, deactivated, or missing slugs
        for slug in (air_allowed.slug, deactivated.slug, "does-not-exist"):
            req = factory.get(f"/kwz/history/air/online/{slug}/")
            resp = history_view(req, category="air", slug=slug)
            assert resp.status_code in (401, 403)
            s_req = factory.get(f"/kwz/station/air/{slug}/")
            s_resp = station_view(s_req, category="air", slug=slug)
            assert s_resp.status_code in (401, 403)

        # Authenticated user denied on unauthorized station slug (IDOR attempt)
        req_denied = factory.get(f"/kwz/station/air/{air_denied.slug}/")
        force_authenticate(req_denied, user=user)
        assert station_view(req_denied, category="air", slug=air_denied.slug).status_code == 403

        # Same slug in a DIFFERENT category ('sound') is denied!
        req_cross_cat = factory.get(f"/kwz/station/sound/{sound_same_slug.slug}/")
        force_authenticate(req_cross_cat, user=user)
        assert (
            station_view(req_cross_cat, category="sound", slug=sound_same_slug.slug).status_code
            == 403
        )

        # Deactivated station is denied even if granted
        req_deact = factory.get(f"/kwz/station/air/{deactivated.slug}/")
        force_authenticate(req_deact, user=user)
        assert station_view(req_deact, category="air", slug=deactivated.slug).status_code == 403

        # Allowed station succeeds
        req_ok = factory.get(f"/kwz/station/air/{air_allowed.slug}/")
        force_authenticate(req_ok, user=user)
        assert station_view(req_ok, category="air", slug=air_allowed.slug).status_code == 200

        # Regular HISTORY_READ user cannot query TEST or SUSPICIOUS history views
        for restricted_view in (
            AirHistoryOnlineTestListAPIView.as_view(),
            AirHistoryOnlineSusListAPIView.as_view(),
        ):
            r = factory.get(f"/kwz/history/air/online/{air_allowed.slug}/")
            force_authenticate(r, user=user)
            assert restricted_view(r, category="air", slug=air_allowed.slug).status_code == 403

        # Granting TEST_DATA_READ unlocks TEST_DATA_READ access check without granting admin privileges
        StationAccessService.grant_device(
            air_allowed,
            user=user,
            level=HistoricalAccessLevel.TEST_DATA_READ,
        )
        assert StationAccessService.can_access_device(
            user, air_allowed, level=HistoricalAccessLevel.TEST_DATA_READ
        )

        # AccessibleStationsListAPIView returns only active authorized stations
        acc_view = AccessibleStationsListAPIView.as_view()
        req_list = factory.get("/kwz/stations/accessible/")
        force_authenticate(req_list, user=user)
        resp_list = acc_view(req_list)
        assert resp_list.status_code == 200
        assert [row["id"] for row in resp_list.data] == [air_allowed.pk]
