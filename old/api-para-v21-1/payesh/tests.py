from datetime import datetime, timedelta
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from django.db import OperationalError
from django.test import SimpleTestCase
from rest_framework.test import APIRequestFactory

from payesh.batch_ingestion import (
    BATCH_DEVICE_SPECS,
    DATA_STATUS_PRODUCTION,
    DATA_STATUS_SUSPICIOUS,
    DATA_STATUS_TEST,
    ESPSBatchAPIView,
    MAX_BATCH_RECORDS,
    OSPMBatchAPIView,
    SAPABatchAPIView,
    build_batch_rows,
    build_insert_sql,
    bulk_insert_batch_rows,
    normalize_three_minute_naive_tehran,
    now_tehran_naive,
    resolve_record_status,
)


def _sample_pm_record(dt_str="2026-12-08 03:00:00", **overrides):
    record = {
        "created_datetime": dt_str,
        "pm10": 15.5,
        "pm25": 8.2,
        "temperature": 21.0,
        "humidity": 42.5,
        "flow": 1.25,
        "error_code": 0,
    }
    record.update(overrides)
    return record


def _sample_sapa_record(dt_str="2026-12-08 03:00:00", **overrides):
    record = _sample_pm_record(
        dt_str=dt_str,
        so2=11.0,
        no2=22.0,
        o3=33.0,
        co=440.0,
    )
    record.update(overrides)
    return record


class BatchNormalizationAndStatusTests(SimpleTestCase):
    def test_normalize_three_minute_floors_naive_tehran_time(self):
        dt = datetime(2026, 12, 8, 3, 2, 59, 999999)
        self.assertEqual(
            normalize_three_minute_naive_tehran(dt),
            datetime(2026, 12, 8, 3, 0, 0),
        )

    def test_resolve_record_status_rules(self):
        self.assertEqual(
            resolve_record_status(False, "data_h", 0), DATA_STATUS_PRODUCTION
        )
        self.assertEqual(
            resolve_record_status(False, "data_h", None), DATA_STATUS_PRODUCTION
        )
        # Non-zero error_code overrides data_h -> SUSPICIOUS
        self.assertEqual(
            resolve_record_status(False, "data_h", 4), DATA_STATUS_SUSPICIOUS
        )
        # data_s always SUSPICIOUS for production devices
        self.assertEqual(
            resolve_record_status(False, "data_s", 0), DATA_STATUS_SUSPICIOUS
        )
        # Test devices always store TEST regardless of bucket or error_code
        self.assertEqual(resolve_record_status(True, "data_h", 0), DATA_STATUS_TEST)
        self.assertEqual(resolve_record_status(True, "data_h", 4), DATA_STATUS_TEST)
        self.assertEqual(resolve_record_status(True, "data_s", 4), DATA_STATUS_TEST)

    def test_build_insert_sql_for_each_device(self):
        sapa_sql = build_insert_sql(BATCH_DEVICE_SPECS["SAPA"])
        self.assertIn('INSERT INTO "device_sapa"', sapa_sql)
        self.assertIn('"so2", "no2", "o3", "co"', sapa_sql)
        self.assertIn('"flow", "error_code", "status"', sapa_sql)
        self.assertTrue(sapa_sql.endswith("ON CONFLICT DO NOTHING RETURNING 1"))

        ospm_sql = build_insert_sql(BATCH_DEVICE_SPECS["OSPM"])
        self.assertIn('INSERT INTO "device_ospm"', ospm_sql)
        self.assertNotIn('"so2"', ospm_sql)
        self.assertIn('"flow", "error_code", "status"', ospm_sql)

        esps_sql = build_insert_sql(BATCH_DEVICE_SPECS["ESPS"])
        self.assertIn('INSERT INTO "device_esps"', esps_sql)
        self.assertIn('"flow", "error_code", "status"', esps_sql)

    def test_bulk_insert_counts_inserted_and_skipped_duplicates(self):
        spec = BATCH_DEVICE_SPECS["OSPM"]
        rows = build_batch_rows(
            spec=spec,
            device_id=115,
            is_test_device=False,
            data_h=[
                {
                    "created_datetime": datetime(2026, 12, 8, 3, 0, 0),
                    "pm10": 10.0,
                    "pm25": 5.0,
                    "temperature": 20.0,
                    "humidity": 40.0,
                    "flow": 1.1,
                    "error_code": 0,
                },
                {
                    "created_datetime": datetime(2026, 12, 8, 3, 3, 0),
                    "pm10": 11.0,
                    "pm25": 6.0,
                    "temperature": 20.0,
                    "humidity": 40.0,
                    "flow": 1.1,
                    "error_code": 0,
                },
            ],
            data_s=[],
        )

        mock_cursor = MagicMock()
        mock_conn = MagicMock()
        mock_conn.cursor.return_value.__enter__.return_value = mock_cursor

        with (
            patch("payesh.batch_ingestion.transaction.atomic") as mock_atomic,
            patch(
                "payesh.batch_ingestion.connections", {"default": mock_conn}
            ),
            patch(
                "payesh.batch_ingestion.execute_values", return_value=[(1,)]
            ) as mock_exec,
        ):
            inserted, skipped = bulk_insert_batch_rows(spec, rows)

        mock_atomic.assert_called_once_with(using="default")
        mock_exec.assert_called_once()
        self.assertEqual(inserted, 1)
        self.assertEqual(skipped, 1)


class BatchIngestionAPIViewTests(SimpleTestCase):
    factory = APIRequestFactory()

    def _post(self, view_cls, path, payload):
        request = self.factory.post(path, payload, format="json")
        return view_cls.as_view()(request)

    @patch("payesh.batch_ingestion.bulk_insert_batch_rows", return_value=(3, 0))
    @patch("payesh.batch_ingestion.get_device_info")
    def test_ospm_batch_inserts_data_h_and_data_s_with_correct_status(
        self, mock_get_device, mock_bulk_insert
    ):
        mock_get_device.return_value = SimpleNamespace(
            device="OSPM", device_id=115, is_test=False
        )
        payload = {
            "device_id": 115,
            "total_batch": 2,
            "batch_id": 1,
            "data_h": [
                _sample_pm_record("2026-12-08 03:00:00", error_code=0),
                # Non-zero error_code in data_h must become SUSPICIOUS (2)
                _sample_pm_record("2026-12-08 03:06:00", error_code=7),
            ],
            "data_s": [
                _sample_pm_record("2026-12-08 03:03:00", error_code=4),
            ],
        }

        response = self._post(OSPMBatchAPIView, "/aqs/OSPM/batch/", payload)

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.data,
            {
                "status": "ok",
                "device_type": "OSPM",
                "device_id": 115,
                "batch_id": 1,
                "total_batch": 2,
                "received_h": 2,
                "received_s": 1,
                "inserted": 3,
                "duplicates_skipped": 0,
            },
        )
        mock_get_device.assert_called_once_with("OSPM", 115)
        spec_arg, rows_arg = mock_bulk_insert.call_args.args
        self.assertEqual(spec_arg.table_name, "device_ospm")
        self.assertEqual(len(rows_arg), 3)
        # Row format: (created_datetime, device_id, pm10, pm25, temperature, humidity, flow, error_code, status)
        self.assertEqual(rows_arg[0][0], datetime(2026, 12, 8, 3, 0, 0))
        self.assertEqual(rows_arg[0][-3:], (1.25, 0, DATA_STATUS_PRODUCTION))
        self.assertEqual(rows_arg[1][0], datetime(2026, 12, 8, 3, 6, 0))
        self.assertEqual(rows_arg[1][-3:], (1.25, 7, DATA_STATUS_SUSPICIOUS))
        self.assertEqual(rows_arg[2][0], datetime(2026, 12, 8, 3, 3, 0))
        self.assertEqual(rows_arg[2][-3:], (1.25, 4, DATA_STATUS_SUSPICIOUS))

    @patch("payesh.batch_ingestion.bulk_insert_batch_rows", return_value=(1, 0))
    @patch("payesh.batch_ingestion.get_device_info")
    def test_sapa_batch_maps_all_gas_and_particle_fields(
        self, mock_get_device, mock_bulk_insert
    ):
        mock_get_device.return_value = SimpleNamespace(
            device="SAPA", device_id=136, is_test=False
        )
        payload = {
            "device_id": 136,
            "total_batch": 1,
            "batch_id": 1,
            "data_h": [_sample_sapa_record("2026-12-08 03:00:00", flow=2.5, error_code="0")],
        }

        response = self._post(SAPABatchAPIView, "/aqs/SAPA/batch/", payload)

        self.assertEqual(response.status_code, 200)
        spec_arg, rows_arg = mock_bulk_insert.call_args.args
        self.assertEqual(spec_arg.table_name, "device_sapa")
        self.assertEqual(
            rows_arg[0],
            (
                datetime(2026, 12, 8, 3, 0, 0),
                136,
                15.5,
                8.2,
                11.0,
                22.0,
                33.0,
                440.0,
                21.0,
                42.5,
                2.5,
                0,
                DATA_STATUS_PRODUCTION,
            ),
        )

    @patch("payesh.batch_ingestion.bulk_insert_batch_rows", return_value=(1, 0))
    @patch("payesh.batch_ingestion.get_device_info")
    def test_esps_batch_allows_omitted_flow_and_error_code_and_null_data_s(
        self, mock_get_device, mock_bulk_insert
    ):
        mock_get_device.return_value = SimpleNamespace(
            device="ESPS", device_id=105, is_test=False
        )
        record = {
            "created_datetime": "2026-12-08 03:04:30",
            "pm10": 18.0,
            "pm25": 9.0,
            "temperature": 19.5,
            "humidity": 50.0,
        }
        payload = {
            "device_id": 105,
            "total_batch": 1,
            "batch_id": 1,
            "data_h": [record],
            "data_s": None,
        }

        response = self._post(ESPSBatchAPIView, "/aqs/ESPS/batch/", payload)

        self.assertEqual(response.status_code, 200)
        spec_arg, rows_arg = mock_bulk_insert.call_args.args
        self.assertEqual(spec_arg.table_name, "device_esps")
        self.assertEqual(
            rows_arg[0],
            (
                datetime(2026, 12, 8, 3, 3, 0),
                105,
                18.0,
                9.0,
                19.5,
                50.0,
                None,
                None,
                DATA_STATUS_PRODUCTION,
            ),
        )

    @patch("payesh.batch_ingestion.bulk_insert_batch_rows", return_value=(2, 0))
    @patch("payesh.batch_ingestion.get_device_info")
    def test_test_device_forces_test_status_on_all_batch_rows(
        self, mock_get_device, mock_bulk_insert
    ):
        mock_get_device.return_value = SimpleNamespace(
            device="OSPM", device_id=999, is_test=True
        )
        payload = {
            "device_id": 999,
            "total_batch": 1,
            "batch_id": 1,
            "data_h": [_sample_pm_record("2026-12-08 03:00:00", error_code=0)],
            "data_s": [_sample_pm_record("2026-12-08 03:03:00", error_code=4)],
        }

        response = self._post(OSPMBatchAPIView, "/aqs/OSPM/batch/", payload)

        self.assertEqual(response.status_code, 200)
        _, rows_arg = mock_bulk_insert.call_args.args
        self.assertTrue(all(row[-1] == DATA_STATUS_TEST for row in rows_arg))

    @patch("payesh.batch_ingestion.bulk_insert_batch_rows", return_value=(5, 0))
    @patch("payesh.batch_ingestion.get_device_info")
    def test_aware_and_naive_timestamps_normalize_to_naive_tehran_time(
        self, mock_get_device, mock_bulk_insert
    ):
        mock_get_device.return_value = SimpleNamespace(
            device="OSPM", device_id=115, is_test=False
        )
        payload = {
            "device_id": 115,
            "total_batch": 1,
            "batch_id": 1,
            "data_h": [
                # Summer date with +03:30 must strip offset without DST +1h shift
                _sample_pm_record("2026-06-15T12:04:10+03:30"),
                # Space separator with +03:30
                _sample_pm_record("2026-12-08 03:00:45+03:30"),
                # Naive Tehran
                _sample_pm_record("2026-12-08 03:04:20"),
                # ISO T separator with +03:30
                _sample_pm_record("2026-12-08T03:07:10+03:30"),
                # Aware UTC (23:40Z == 03:10 Tehran -> floors to 03:09)
                _sample_pm_record("2026-12-07T23:40:45Z"),
            ],
        }

        response = self._post(OSPMBatchAPIView, "/aqs/OSPM/batch/", payload)

        self.assertEqual(response.status_code, 200)
        _, rows_arg = mock_bulk_insert.call_args.args
        self.assertEqual(
            [r[0] for r in rows_arg],
            [
                datetime(2026, 6, 15, 12, 3, 0),
                datetime(2026, 12, 8, 3, 0, 0),
                datetime(2026, 12, 8, 3, 3, 0),
                datetime(2026, 12, 8, 3, 6, 0),
                datetime(2026, 12, 8, 3, 9, 0),
            ],
        )
        self.assertTrue(all(r[0].tzinfo is None for r in rows_arg))

    @patch("payesh.batch_ingestion.bulk_insert_batch_rows", return_value=(1, 0))
    @patch("payesh.batch_ingestion.get_device_info")
    def test_duplicate_timestamps_within_same_bucket_are_deduplicated(
        self, mock_get_device, mock_bulk_insert
    ):
        mock_get_device.return_value = SimpleNamespace(
            device="OSPM", device_id=115, is_test=False
        )
        payload = {
            "device_id": 115,
            "total_batch": 1,
            "batch_id": 1,
            "data_h": [
                _sample_pm_record("2026-12-08 03:00:10", pm10=10.0),
                _sample_pm_record("2026-12-08 03:02:50", pm10=20.0),
            ],
        }

        response = self._post(OSPMBatchAPIView, "/aqs/OSPM/batch/", payload)

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["received_h"], 1)
        _, rows_arg = mock_bulk_insert.call_args.args
        self.assertEqual(len(rows_arg), 1)
        self.assertEqual(rows_arg[0][0], datetime(2026, 12, 8, 3, 0, 0))

    @patch("payesh.batch_ingestion.bulk_insert_batch_rows")
    def test_conflicting_timestamp_across_data_h_and_data_s_returns_400(
        self, mock_bulk_insert
    ):
        payload = {
            "device_id": 115,
            "total_batch": 1,
            "batch_id": 1,
            "data_h": [_sample_pm_record("2026-12-08 03:00:10")],
            "data_s": [_sample_pm_record("2026-12-08 03:01:50")],
        }

        response = self._post(OSPMBatchAPIView, "/aqs/OSPM/batch/", payload)

        self.assertEqual(response.status_code, 400)
        self.assertIn("created_datetime", response.data)
        mock_bulk_insert.assert_not_called()

    @patch("payesh.batch_ingestion.bulk_insert_batch_rows")
    def test_validation_rejects_bad_payloads_atomically(self, mock_bulk_insert):
        future_str = (now_tehran_naive() + timedelta(hours=2)).strftime(
            "%Y-%m-%d %H:%M:%S"
        )
        bad_payloads = [
            # Non-dict JSON
            [1, 2, 3],
            # Empty batch
            {"device_id": 115, "total_batch": 1, "batch_id": 1, "data_h": [], "data_s": []},
            # batch_id > total_batch
            {"device_id": 115, "total_batch": 1, "batch_id": 2, "data_h": [_sample_pm_record()]},
            # Boolean device_id
            {"device_id": True, "total_batch": 1, "batch_id": 1, "data_h": [_sample_pm_record()]},
            # Future timestamp
            {"device_id": 115, "total_batch": 1, "batch_id": 1, "data_h": [_sample_pm_record(future_str)]},
            # Negative error_code
            {"device_id": 115, "total_batch": 1, "batch_id": 1, "data_h": [_sample_pm_record(error_code=-1)]},
            # Overflow SMALLINT error_code
            {"device_id": 115, "total_batch": 1, "batch_id": 1, "data_h": [_sample_pm_record(error_code=40000)]},
            # Boolean measurement
            {"device_id": 115, "total_batch": 1, "batch_id": 1, "data_h": [_sample_pm_record(pm10=True)]},
            # Non-finite float strings
            {"device_id": 115, "total_batch": 1, "batch_id": 1, "data_h": [_sample_pm_record(pm10="inf")]},
            {"device_id": 115, "total_batch": 1, "batch_id": 1, "data_h": [_sample_pm_record(pm10="nan")]},
            # One invalid record among valid ones -> whole batch rejected
            {
                "device_id": 115,
                "total_batch": 1,
                "batch_id": 1,
                "data_h": [
                    _sample_pm_record("2026-12-08 03:00:00"),
                    _sample_pm_record("2026-12-08 03:03:00", pm25="bad"),
                ],
            },
        ]

        for payload in bad_payloads:
            response = self._post(OSPMBatchAPIView, "/aqs/OSPM/batch/", payload)
            self.assertEqual(response.status_code, 400, f"Expected 400 for {payload}")

        # SAPA missing required gas field
        sapa_missing_gas = {
            "device_id": 136,
            "total_batch": 1,
            "batch_id": 1,
            "data_h": [_sample_pm_record()],
        }
        response = self._post(SAPABatchAPIView, "/aqs/SAPA/batch/", sapa_missing_gas)
        self.assertEqual(response.status_code, 400)

        # Raw non-finite float values (e.g. from lenient JSON parser) rejected by serializer
        from payesh.batch_ingestion import build_batch_serializer

        serializer_cls = build_batch_serializer("OSPM")
        for bad_float in (float("nan"), float("inf"), float("-inf")):
            s = serializer_cls(
                data={
                    "device_id": 115,
                    "total_batch": 1,
                    "batch_id": 1,
                    "data_h": [_sample_pm_record(pm10=bad_float)],
                }
            )
            self.assertFalse(s.is_valid())

        mock_bulk_insert.assert_not_called()

    @patch("payesh.batch_ingestion.bulk_insert_batch_rows")
    def test_exceeding_max_batch_records_returns_400(self, mock_bulk_insert):
        base = datetime(2026, 1, 1, 0, 0, 0)
        records = [
            _sample_pm_record((base + timedelta(minutes=3 * i)).strftime("%Y-%m-%d %H:%M:%S"))
            for i in range(MAX_BATCH_RECORDS + 1)
        ]
        payload = {
            "device_id": 115,
            "total_batch": 1,
            "batch_id": 1,
            "data_h": records,
        }

        response = self._post(OSPMBatchAPIView, "/aqs/OSPM/batch/", payload)
        self.assertEqual(response.status_code, 400)
        mock_bulk_insert.assert_not_called()

    @patch("payesh.batch_ingestion.bulk_insert_batch_rows", return_value=(500, 0))
    @patch("payesh.batch_ingestion.get_device_info")
    def test_large_batch_of_500_records_succeeds(
        self, mock_get_device, mock_bulk_insert
    ):
        mock_get_device.return_value = SimpleNamespace(
            device="OSPM", device_id=115, is_test=False
        )
        base = datetime(2026, 1, 1, 0, 0, 0)
        records = [
            _sample_pm_record((base + timedelta(minutes=3 * i)).strftime("%Y-%m-%d %H:%M:%S"))
            for i in range(MAX_BATCH_RECORDS)
        ]
        payload = {
            "device_id": 115,
            "total_batch": 1,
            "batch_id": 1,
            "data_h": records,
        }

        response = self._post(OSPMBatchAPIView, "/aqs/OSPM/batch/", payload)

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["inserted"], MAX_BATCH_RECORDS)
        _, rows_arg = mock_bulk_insert.call_args.args
        self.assertEqual(len(rows_arg), MAX_BATCH_RECORDS)

    @patch("payesh.batch_ingestion.bulk_insert_batch_rows")
    @patch("payesh.batch_ingestion.get_device_info", return_value=None)
    def test_unknown_device_returns_404(self, mock_get_device, mock_bulk_insert):
        payload = {
            "device_id": 9999,
            "total_batch": 1,
            "batch_id": 1,
            "data_h": [_sample_pm_record()],
        }

        response = self._post(OSPMBatchAPIView, "/aqs/OSPM/batch/", payload)

        self.assertEqual(response.status_code, 404)
        mock_bulk_insert.assert_not_called()

    @patch(
        "payesh.batch_ingestion.bulk_insert_batch_rows",
        side_effect=OperationalError("connection lost"),
    )
    @patch("payesh.batch_ingestion.get_device_info")
    def test_database_error_returns_503_for_safe_retry(
        self, mock_get_device, mock_bulk_insert
    ):
        mock_get_device.return_value = SimpleNamespace(
            device="OSPM", device_id=115, is_test=False
        )
        payload = {
            "device_id": 115,
            "total_batch": 1,
            "batch_id": 1,
            "data_h": [_sample_pm_record()],
        }

        response = self._post(OSPMBatchAPIView, "/aqs/OSPM/batch/", payload)

        self.assertEqual(response.status_code, 503)


class OnlineInterpolationToggleTests(SimpleTestCase):
    factory = APIRequestFactory()

    def _run_online_case(self, view_name, model_name, save_fn_name, params, interpolate):
        import payesh.views as payesh_views

        now = datetime(2026, 12, 8, 10, 30, 0)
        before_row = SimpleNamespace(created_datetime=now - timedelta(minutes=15))
        after_row = SimpleNamespace(created_datetime=now)

        device_info = SimpleNamespace(is_test=False, interpolate=interpolate)
        mock_device_info_qs = MagicMock()
        mock_device_info_qs.first.return_value = device_info

        mock_model_qs = MagicMock()
        mock_model_qs.last.return_value = before_row

        mock_model = MagicMock()
        mock_model.objects.filter.return_value = mock_model_qs
        mock_model.objects.raw.side_effect = [[before_row], [after_row]]

        mock_cursor = MagicMock()
        mock_cursor.fetchall.return_value = []
        mock_conn = MagicMock()
        mock_conn.cursor.return_value.__enter__.return_value = mock_cursor

        request = self.factory.get(f"/aqs/{view_name}", params)
        view_fn = getattr(payesh_views, view_name)

        mock_save = MagicMock()
        mock_dtt = MagicMock()
        mock_dtt.now.return_value = now

        patches = [
            patch.object(
                payesh_views.DeviceInfo.objects,
                "filter",
                return_value=mock_device_info_qs,
            ),
            patch.object(payesh_views, model_name, mock_model),
            patch.object(payesh_views, save_fn_name, mock_save),
            patch.object(payesh_views, "connections", {"default": mock_conn}),
            patch.object(payesh_views, "dtt", mock_dtt),
        ]
        if view_name == "get_KitHava":
            patches.append(patch.object(payesh_views, "saveKit_hava"))

        for p in patches:
            p.start()
        try:
            response = view_fn(request)
        finally:
            for p in reversed(patches):
                p.stop()
        return response, mock_save, mock_model, mock_cursor

    def test_interpolate_false_skips_interpolation_for_all_online_routes(self):
        cases = [
            ("get_ESPS_new", "Device_ESPS", "saveESPS_raw", {"name": "105"}),
            ("get_OSPM_new", "Device_OSPM", "saveOSPM_raw", {"name": "115"}),
            ("get_SAPA_new", "Device_SAPA", "saveSAPA_raw", {"name": "136"}),
            ("get_SATA_new", "Device_SATA", "saveSATA_raw", {"name": "102"}),
            (
                "get_KitHava",
                "KitHava",
                "saveKit_hava_raw",
                {"name": "136", "dvc": "0"},
            ),
        ]
        for view_name, model_name, save_fn, params in cases:
            with self.subTest(view=view_name):
                response, mock_save, mock_model, mock_cursor = self._run_online_case(
                    view_name, model_name, save_fn, params, interpolate=False
                )
                self.assertEqual(response.status_code, 200)
                self.assertEqual(response.content, b"Done")
                mock_save.assert_called_once()
                # Only last_data_before was fetched; last_data_after and gapfill SQL were skipped.
                self.assertEqual(mock_model.objects.raw.call_count, 1)
                mock_cursor.execute.assert_not_called()

    def test_interpolate_true_runs_interpolation_for_all_online_routes(self):
        cases = [
            ("get_ESPS_new", "Device_ESPS", "saveESPS_raw", {"name": "105"}),
            ("get_OSPM_new", "Device_OSPM", "saveOSPM_raw", {"name": "115"}),
            ("get_SAPA_new", "Device_SAPA", "saveSAPA_raw", {"name": "136"}),
            ("get_SATA_new", "Device_SATA", "saveSATA_raw", {"name": "102"}),
            (
                "get_KitHava",
                "KitHava",
                "saveKit_hava_raw",
                {"name": "136", "dvc": "0"},
            ),
        ]
        for view_name, model_name, save_fn, params in cases:
            with self.subTest(view=view_name):
                response, mock_save, mock_model, mock_cursor = self._run_online_case(
                    view_name, model_name, save_fn, params, interpolate=True
                )
                self.assertEqual(response.status_code, 200)
                self.assertEqual(response.content, b"Done")
                mock_save.assert_called_once()
                # Both last_data_before and last_data_after fetched, and gapfill SQL executed.
                self.assertEqual(mock_model.objects.raw.call_count, 2)
                mock_cursor.execute.assert_called_once()
                self.assertIn(
                    "time_bucket_gapfill", mock_cursor.execute.call_args.args[0]
                )

    def test_sapa_municipality_forwarding_path_is_unchanged(self):
        import payesh.views as payesh_views

        mock_resp = MagicMock(text="OK", status_code=200)
        request = self.factory.get(
            "/aqs/SAPA",
            {
                "name": "117",
                "pm25": "10",
                "pm10": "20",
                "temperature": "25",
                "o3": "30",
                "no2": "40",
                "so2": "50",
                "co": "60",
                "humidity": "45",
            },
        )
        with (
            patch.object(payesh_views.settings, "SHRZ_AUTH_TOKEN", "tok", create=True),
            patch.object(payesh_views, "saveTest_raw") as mock_save_test,
            patch.object(
                payesh_views.requests, "get", return_value=mock_resp
            ) as mock_req_get,
            patch.object(payesh_views.DeviceInfo.objects, "filter") as mock_di_filter,
        ):
            response = payesh_views.get_SAPA_new(request)

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.content, b"OK")
        mock_save_test.assert_called_once()
        mock_req_get.assert_called_once()
        mock_di_filter.assert_not_called()
