from concurrent.futures import ThreadPoolExecutor

from django.contrib.auth import get_user_model, password_validation
from django.contrib.auth.models import Group
from django.db import IntegrityError, transaction
from django.test import TestCase, override_settings
from django.urls import reverse
from rest_framework.test import APIClient

from para_backend.apps.accounts import login_rate_limit
from para_backend.apps.accounts.models import AuditLog
from para_backend.apps.device.access_control import StationAccessService
from para_backend.apps.device.models import (
    AccessScope,
    Device,
    DeviceCategory,
    DeviceStatus,
    DeviceType,
)

User = get_user_model()

LOCMEM = {
    "default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"},
    "sessions": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"},
}

CURRENT = "Current-pass-1"
NEW = "Replacement-pass-1"


def client_for(user=None):
    client = APIClient()
    if user is not None:
        client.force_authenticate(user=user)
    return client


def make_station(
    device_id,
    *,
    device_type=DeviceType.SAPA,
    province="فارس",
    city="شیراز",
    station_name=None,
):
    return Device.objects.create(
        device_type=device_type,
        device_id=device_id,
        status=DeviceStatus.PRODUCTION,
        province=province,
        city=city,
        station_name=station_name or f"Station-{device_type}-{device_id}",
    )


@override_settings(CACHES=LOCMEM)
class LoginRateLimitTests(TestCase):
    def test_locks_after_ten_failures(self):
        login_rate_limit.clear("127.0.0.1", "locked.user")
        for idx in range(9):
            status_info = login_rate_limit.record_failures("127.0.0.1", "locked.user")
            self.assertFalse(status_info.locked)
            self.assertEqual(status_info.attempts_until_lockout, 9 - idx)

        tenth = login_rate_limit.record_failures("127.0.0.1", "locked.user")
        self.assertTrue(tenth.locked)
        blocked = login_rate_limit.check_blocked("127.0.0.1", "locked.user")
        self.assertIsNotNone(blocked)

    def test_concurrent_failures_reach_lockout(self):
        login_rate_limit.clear("10.0.0.2", "parallel.user")

        def record_once():
            return login_rate_limit.record_failures("10.0.0.2", "parallel.user")

        with ThreadPoolExecutor(max_workers=10) as pool:
            results = list(pool.map(lambda _: record_once(), range(10)))

        self.assertTrue(any(item.locked for item in results))
        self.assertIsNotNone(
            login_rate_limit.check_blocked("10.0.0.2", "parallel.user")
        )

    def test_success_clears_counters(self):
        login_rate_limit.clear("10.0.0.3", "cleared.user")
        login_rate_limit.record_failures("10.0.0.3", "cleared.user")
        login_rate_limit.clear("10.0.0.3", "cleared.user")
        status_info = login_rate_limit.record_failures("10.0.0.3", "cleared.user")
        self.assertEqual(status_info.attempts_until_lockout, 9)


@override_settings(CACHES=LOCMEM, ROOT_URLCONF="para_backend.urls.panel")
class AccountsApiTests(TestCase):
    def setUp(self):
        self.superuser = User.objects.create_superuser(
            username="root", password=CURRENT
        )
        self.other_superuser = User.objects.create_superuser(
            username="other.root", password=CURRENT
        )
        self.regular = User.objects.create_user(
            username="regular.user", password=CURRENT
        )

    def test_superuser_registers_regular_user_with_access_and_superuser(self):
        air_station = make_station(117, device_type=DeviceType.SAPA)
        client = client_for(self.superuser)

        regular = client.post(
            reverse("accounts-register"),
            {
                "username": "New.User",
                "mobile_number": "۰۹۱۲۳۴۵۶۷۸۹",
                "first_name": "Ali",
                "last_name": "Rezaei",
                "password": NEW,
                "re_password": NEW,
                "is_superuser": False,
                "access": {
                    "all_stations": False,
                    "categories": ["sound"],
                    "device_ids": [air_station.pk],
                },
            },
            format="json",
        )
        self.assertEqual(regular.status_code, 201)
        self.assertEqual(regular.data["username"], "new.user")
        self.assertEqual(regular.data["mobile_number"], "09123456789")
        self.assertIs(regular.data["is_superuser"], False)
        self.assertEqual(regular.data["access"]["categories"], ["sound"])
        self.assertEqual(regular.data["access"]["device_ids"], [air_station.pk])

        created = User.objects.get(username="new.user")
        self.assertFalse(created.is_staff)
        self.assertTrue(created.check_password(NEW))
        self.assertTrue(StationAccessService.can_access_device(created, air_station))
        self.assertTrue(
            AuditLog.objects.filter(
                user=self.superuser, action="CREATE", object_id=str(created.pk)
            ).exists()
        )

        admin = client.post(
            reverse("accounts-register"),
            {
                "username": "new.admin",
                "password": NEW,
                "re_password": NEW,
                "is_superuser": True,
            },
            format="json",
        )
        self.assertEqual(admin.status_code, 201)
        self.assertIs(admin.data["is_superuser"], True)
        self.assertTrue(User.objects.get(username="new.admin").is_superuser)

    def test_case_insensitive_username_uniqueness_at_api_and_db_levels(self):
        client = client_for(self.superuser)
        User.objects.create_user(username="SAFS1789", password=NEW)

        dup = client.post(
            reverse("accounts-register"),
            {
                "username": "safs1789",
                "password": NEW,
                "re_password": NEW,
                "is_superuser": False,
            },
            format="json",
        )
        self.assertEqual(dup.status_code, 400)
        self.assertIn("username", dup.data)

        # Direct DB insert bypassing serializer is also rejected by unique_user_username_ci
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                User.objects.create_user(username="Safs1789", password=NEW)

    def test_registration_rejects_bad_username_and_password_mismatch(self):
        client = client_for(self.superuser)
        rejected = client.post(
            reverse("accounts-register"),
            {
                "username": "<script>",
                "password": NEW,
                "re_password": NEW,
                "is_superuser": False,
            },
            format="json",
        )
        self.assertEqual(rejected.status_code, 400)
        self.assertIn("username", rejected.data)

        mismatch = client.post(
            reverse("accounts-register"),
            {
                "username": "valid.name",
                "password": NEW,
                "re_password": "Other-pass-1",
                "is_superuser": False,
            },
            format="json",
        )
        self.assertEqual(mismatch.status_code, 400)
        self.assertIn("re_password", mismatch.data)
        self.assertFalse(User.objects.filter(username="valid.name").exists())

    def test_regular_user_even_with_all_station_access_cannot_manage_users(self):
        StationAccessService.grant_all(user=self.regular)
        client = client_for(self.regular)
        response = client.post(
            reverse("accounts-register"),
            {
                "username": "someone",
                "password": NEW,
                "re_password": NEW,
                "is_superuser": False,
            },
            format="json",
        )
        self.assertEqual(response.status_code, 403)
        self.assertEqual(client.get(reverse("accounts-user-list")).status_code, 403)
        self.assertEqual(
            client.post(reverse("accounts-generate-password"), {}, format="json").status_code,
            403,
        )

    def test_user_list_prefetches_access_with_constant_query_count(self):
        s1 = make_station(201, device_type=DeviceType.SAPA)
        s2 = make_station(202, device_type=DeviceType.OSPL)
        grp = Group.objects.create(name="Air Readers")
        StationAccessService.grant_category(DeviceCategory.AIR, group=grp)
        for i in range(6):
            u = User.objects.create_user(username=f"bulk.user.{i}", password=CURRENT)
            StationAccessService.grant_device(s1 if i % 2 == 0 else s2, user=u)
            if i % 2 == 0:
                u.groups.add(grp)

        client = client_for(self.superuser)
        with self.assertNumQueries(4):
            # 1 users query + 1 direct grants prefetch + 1 groups prefetch + 1 group grants prefetch
            response = client.get(reverse("accounts-user-list"))
        self.assertEqual(response.status_code, 200)
        rows = response.data["results"] if isinstance(response.data, dict) else response.data
        self.assertGreaterEqual(len(rows), 9)
        sample = next(r for r in rows if r["username"] == "bulk.user.0")
        self.assertEqual(sample["access"]["device_ids"], [s1.pk])
        self.assertEqual(sample["access"]["effective"]["categories"], ["air"])

    def test_profile_changes_only_username(self):
        client = client_for(self.regular)

        before = client.get(reverse("accounts-profile"))
        self.assertEqual(before.status_code, 200)
        self.assertEqual(set(before.data), {"uuid", "username", "is_superuser"})
        self.assertIs(before.data["is_superuser"], False)
        self.assertEqual(before.data["username"], "regular.user")

        updated = client.put(
            reverse("accounts-profile"),
            {"username": "Renamed.User", "is_superuser": True},
            format="json",
        )
        self.assertEqual(updated.status_code, 200)
        self.assertEqual(updated.data["username"], "renamed.user")

        self.regular.refresh_from_db()
        self.assertEqual(self.regular.username, "renamed.user")
        self.assertFalse(self.regular.is_superuser)

    def test_superuser_manages_user_access_grants_without_affecting_other_users(self):
        s1 = make_station(301, device_type=DeviceType.SAPA)
        s2 = make_station(302, device_type=DeviceType.OSPL)
        other_user = User.objects.create_user(username="peer.user", password=CURRENT)
        StationAccessService.grant_device(s1, user=other_user)

        client = client_for(self.superuser)
        access_url = reverse("accounts-user-access", kwargs={"uuid": self.regular.uuid})
        grant_url = reverse(
            "accounts-user-access-grant-create", kwargs={"uuid": self.regular.uuid}
        )

        # Grant single station via grant endpoint
        added = client.post(
            grant_url, {"scope": AccessScope.DEVICE, "device_id": s1.pk}, format="json"
        )
        self.assertEqual(added.status_code, 201)
        grant_id = added.data["grant_id"]
        self.assertEqual(added.data["access"]["device_ids"], [s1.pk])

        # Idempotent re-grant returns same grant without duplication
        added_again = client.post(
            grant_url, {"scope": AccessScope.DEVICE, "device_id": s1.pk}, format="json"
        )
        self.assertEqual(added_again.status_code, 201)
        self.assertEqual(added_again.data["grant_id"], grant_id)

        # Revoke individual grant -> other_user is untouched!
        del_url = reverse(
            "accounts-user-access-grant-delete",
            kwargs={"uuid": self.regular.uuid, "grant_id": grant_id},
        )
        revoked = client.delete(del_url)
        self.assertEqual(revoked.status_code, 200)
        self.assertEqual(revoked.data["device_ids"], [])
        self.assertFalse(StationAccessService.can_access_device(self.regular, s1))
        self.assertTrue(StationAccessService.can_access_device(other_user, s1))

        # Replace structured access via PUT (category + explicit station)
        replaced = client.put(
            access_url,
            {
                "all_stations": False,
                "categories": [DeviceCategory.AIR],
                "device_ids": [s2.pk],
            },
            format="json",
        )
        self.assertEqual(replaced.status_code, 200)
        self.assertEqual(replaced.data["categories"], ["air"])
        self.assertEqual(replaced.data["device_ids"], [s2.pk])
        self.assertTrue(StationAccessService.can_access_device(self.regular, s1))
        self.assertTrue(StationAccessService.can_access_device(self.regular, s2))

        # Invalid device ID rejected
        bad = client.put(access_url, {"device_ids": [999999]}, format="json")
        self.assertEqual(bad.status_code, 400)

        # Regular user forbidden
        self.assertEqual(client_for(self.regular).get(access_url).status_code, 403)

    def test_superuser_updates_another_users_profile_and_blocks_self_edit(self):
        s1 = make_station(401, device_type=DeviceType.SAPA)
        client = client_for(self.superuser)
        url = reverse("accounts-user-detail", kwargs={"uuid": self.regular.uuid})

        updated = client.put(
            url,
            {
                "username": "Renamed.User",
                "is_superuser": True,
                "is_active": True,
                "access": {"all_stations": False, "device_ids": [s1.pk]},
            },
            format="json",
        )
        self.assertEqual(updated.status_code, 200)
        self.assertEqual(updated.data["username"], "renamed.user")
        self.assertIs(updated.data["is_superuser"], True)
        self.assertEqual(updated.data["access"]["device_ids"], [s1.pk])

        own = client.put(
            reverse("accounts-user-detail", kwargs={"uuid": self.superuser.uuid}),
            {"username": "root", "is_superuser": False},
            format="json",
        )
        self.assertEqual(own.status_code, 403)

    def test_change_password_and_reset_password_and_delete(self):
        client = client_for(self.regular)
        url = reverse("accounts-change-password")
        self.assertEqual(
            client.post(
                url,
                {
                    "current_password": "nope-pass-1",
                    "new_password": NEW,
                    "re_new_password": NEW,
                },
                format="json",
            ).status_code,
            400,
        )
        self.assertEqual(
            client.post(
                url,
                {
                    "current_password": CURRENT,
                    "new_password": NEW,
                    "re_new_password": NEW,
                },
                format="json",
            ).status_code,
            204,
        )
        self.regular.refresh_from_db()
        self.assertTrue(self.regular.check_password(NEW))

        admin_client = client_for(self.superuser)
        self.assertEqual(
            admin_client.post(
                reverse("accounts-reset-password", kwargs={"uuid": self.superuser.uuid}),
                {"new_password": NEW, "re_new_password": NEW},
                format="json",
            ).status_code,
            403,
        )
        self.assertEqual(
            admin_client.post(
                reverse("accounts-reset-password", kwargs={"uuid": self.regular.uuid}),
                {"new_password": CURRENT, "re_new_password": CURRENT},
                format="json",
            ).status_code,
            204,
        )

        self.assertEqual(
            admin_client.delete(
                reverse("accounts-user-detail", kwargs={"uuid": self.superuser.uuid})
            ).status_code,
            403,
        )
        self.assertEqual(
            admin_client.delete(
                reverse("accounts-user-detail", kwargs={"uuid": self.regular.uuid})
            ).status_code,
            204,
        )
        self.assertFalse(User.objects.filter(pk=self.regular.pk).exists())


@override_settings(CACHES=LOCMEM, ROOT_URLCONF="para_backend.urls.panel")
class UsernameAndPasswordSuggestionTests(TestCase):
    def setUp(self):
        self.superuser = User.objects.create_superuser(
            username="root", password=CURRENT
        )
        self.client = client_for(self.superuser)

    def test_explicit_station_type_prefixes_and_manual_initials(self):
        expected_prefixes = {
            DeviceType.SAPA: "sa",
            DeviceType.OSPM: "os",
            DeviceType.SATA: "st",
            DeviceType.ESPS: "es",
            DeviceType.OSPL: "ol",
            DeviceType.OSPLC1: "oc",
            DeviceType.OPSGA: "op",
            DeviceType.SATA2: "s2",
            DeviceType.PHMETER: "ph",
        }
        url = reverse("accounts-suggest-username")
        for idx, (dtype, prefix) in enumerate(expected_prefixes.items(), start=1):
            # Test single-digit zero-padding (id=7 -> "07") and multi-digit (id=117 -> "17")
            dev_num = 7 if idx == 1 else 100 + idx * 10 + 5
            dev = make_station(dev_num, device_type=dtype)
            resp = self.client.post(
                url,
                {
                    "device_id": dev.pk,
                    "province_initial": "F",
                    "city_initial": "S",
                    "mobile_number": "۰۹۱۲۳۴۵۶۷۸۹",
                },
                format="json",
            )
            self.assertEqual(resp.status_code, 200, f"Failed for {dtype}: {resp.data}")
            expected_suffix = f"{dev_num % 100:02d}89"
            self.assertEqual(
                resp.data["suggested_username"], f"{prefix}fs{expected_suffix}"
            )
            self.assertTrue(resp.data["is_available"])
            self.assertIsNone(resp.data["warning"])

    def test_collision_notifies_without_silently_mutating_username(self):
        dev = make_station(117, device_type=DeviceType.SAPA)
        User.objects.create_user(username="safs1789", password=NEW)

        resp = self.client.post(
            reverse("accounts-suggest-username"),
            {
                "device_id": dev.pk,
                "province_initial": "f",
                "city_initial": "s",
                "mobile_number": "09123456789",
            },
            format="json",
        )
        self.assertEqual(resp.status_code, 200)
        # Must NOT silently append random suffix; must return exact suggestion + warning!
        self.assertEqual(resp.data["suggested_username"], "safs1789")
        self.assertFalse(resp.data["is_available"])
        self.assertTrue(bool(resp.data["warning"]))

        # Check-username endpoint allows admin to test manual edits
        taken_check = self.client.get(
            reverse("accounts-check-username"), {"username": "SAFS1789"}
        )
        self.assertEqual(taken_check.status_code, 200)
        self.assertFalse(taken_check.data["is_available"])

        free_check = self.client.get(
            reverse("accounts-check-username"), {"username": "safs1789.2"}
        )
        self.assertEqual(free_check.status_code, 200)
        self.assertTrue(free_check.data["is_available"])

    def test_rejects_invalid_initials_and_mobile(self):
        dev = make_station(118, device_type=DeviceType.SATA)
        bad = self.client.post(
            reverse("accounts-suggest-username"),
            {
                "device_id": dev.pk,
                "province_initial": "ف",
                "city_initial": "SH",
                "mobile_number": "12345",
            },
            format="json",
        )
        self.assertEqual(bad.status_code, 400)
        self.assertIn("province_initial", bad.data)
        self.assertIn("city_initial", bad.data)
        self.assertIn("mobile_number", bad.data)

    def test_generate_random_8_char_password_passes_validators(self):
        dev = make_station(119, device_type=DeviceType.OSPM)
        suggest_resp = self.client.post(
            reverse("accounts-suggest-username"),
            {
                "device_id": dev.pk,
                "province_initial": "t",
                "city_initial": "t",
                "mobile_number": "09120001122",
                "include_password": True,
            },
            format="json",
        )
        self.assertEqual(suggest_resp.status_code, 200)
        pwd_from_suggest = suggest_resp.data["suggested_password"]
        self.assertEqual(len(pwd_from_suggest), 8)
        password_validation.validate_password(pwd_from_suggest)

        pwd_resp = self.client.post(
            reverse("accounts-generate-password"),
            {"username": "ostt1922", "mobile_number": "09120001122"},
            format="json",
        )
        self.assertEqual(pwd_resp.status_code, 200)
        pwd = pwd_resp.data["password"]
        self.assertEqual(len(pwd), 8)
        self.assertEqual(pwd_resp.data["length"], 8)
        self.assertTrue(any(c.isupper() for c in pwd))
        self.assertTrue(any(c.islower() for c in pwd))
        self.assertTrue(any(c.isdigit() for c in pwd))
        for ambiguous in "0O1lI":
            self.assertNotIn(ambiguous, pwd)
        candidate = User(username="ostt1922", mobile_number="09120001122")
        password_validation.validate_password(pwd, user=candidate)


@override_settings(CACHES=LOCMEM, ROOT_URLCONF="para_backend.urls.api")
class PublicAuthSurfaceTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="pub.viewer", password=CURRENT)

    def test_public_urls_expose_only_login_logout_csrf_me_and_block_self_edit(self):
        anon = APIClient()
        csrf_resp = anon.get("/auth/csrf/")
        self.assertEqual(csrf_resp.status_code, 200)
        self.assertIn("csrftoken", csrf_resp.cookies)

        me_anon = anon.get("/auth/me/")
        self.assertEqual(me_anon.status_code, 200)
        self.assertEqual(me_anon.data["authenticated"], False)
        self.assertIsNone(me_anon.data["username"])

        auth_client = client_for(self.user)
        me_auth = auth_client.get("/auth/me/")
        self.assertEqual(me_auth.status_code, 200)
        self.assertTrue(me_auth.data["authenticated"])
        self.assertEqual(me_auth.data["username"], "pub.viewer")
        self.assertFalse(me_auth.data["is_superuser"])

        # Public users cannot edit profile/password or access admin user routes
        for forbidden_path in (
            "/accounts/profile/",
            "/accounts/password/change/",
            "/accounts/register/",
            "/accounts/users/",
        ):
            self.assertEqual(auth_client.get(forbidden_path).status_code, 404)
            self.assertEqual(auth_client.put(forbidden_path, {}, format="json").status_code, 404)

