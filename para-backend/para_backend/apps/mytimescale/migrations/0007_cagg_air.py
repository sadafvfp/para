from django.db import migrations


class Migration(migrations.Migration):
    atomic = False
    dependencies = [
        ("mytimescale", "0006_hypertables_aqms"),
    ]

    operations = [
        migrations.RunSQL(
            sql=[
                # --------------------------------------------------------------
                # 1. Hourly Air CAGGs (origin 10:00+03:30 -> 11 AM to 11 AM AQI day)
                # --------------------------------------------------------------
                """
                CREATE MATERIALIZED VIEW IF NOT EXISTS hourly_ospm
                WITH (timescaledb.continuous, timescaledb.materialized_only = true) AS
                SELECT time_bucket('1 hour', created_datetime, 'Asia/Tehran',
                                   TIMESTAMPTZ '2000-01-01 10:00:00+03:30') AS hour,
                    device_id,
                    avg(pm10) AS pm10,
                    min(pm10) AS pm10_min,
                    max(pm10) AS pm10_max,
                    avg(pm25) AS pm25,
                    min(pm25) AS pm25_min,
                    max(pm25) AS pm25_max,
                    avg(temperature) AS temperature,
                    min(temperature) AS temperature_min,
                    max(temperature) AS temperature_max,
                    avg(humidity) AS humidity
                FROM device_ospm
                WHERE status = 0
                GROUP BY hour, device_id
                WITH NO DATA;
                """,
                """
                CREATE MATERIALIZED VIEW IF NOT EXISTS hourly_sapa
                WITH (timescaledb.continuous, timescaledb.materialized_only = true) AS
                SELECT time_bucket('1 hour', created_datetime, 'Asia/Tehran',
                                   TIMESTAMPTZ '2000-01-01 10:00:00+03:30') AS hour,
                    device_id,
                    avg(pm10) AS pm10,
                    min(pm10) AS pm10_min,
                    max(pm10) AS pm10_max,
                    avg(pm25) AS pm25,
                    min(pm25) AS pm25_min,
                    max(pm25) AS pm25_max,
                    avg(so2) AS so2,
                    min(so2) AS so2_min,
                    max(so2) AS so2_max,
                    avg(no2) AS no2,
                    min(no2) AS no2_min,
                    max(no2) AS no2_max,
                    avg(co) AS co,
                    min(co) AS co_min,
                    max(co) AS co_max,
                    avg(o3) AS o3,
                    min(o3) AS o3_min,
                    max(o3) AS o3_max,
                    avg(temperature) AS temperature,
                    min(temperature) AS temperature_min,
                    max(temperature) AS temperature_max,
                    avg(humidity) AS humidity
                FROM device_sapa
                WHERE status = 0
                GROUP BY hour, device_id
                WITH NO DATA;
                """,
                """
                CREATE MATERIALIZED VIEW IF NOT EXISTS hourly_esps
                WITH (timescaledb.continuous, timescaledb.materialized_only = true) AS
                SELECT time_bucket('1 hour', created_datetime, 'Asia/Tehran',
                                   TIMESTAMPTZ '2000-01-01 10:00:00+03:30') AS hour,
                    device_id,
                    avg(pm10) AS pm10,
                    min(pm10) AS pm10_min,
                    max(pm10) AS pm10_max,
                    avg(pm25) AS pm25,
                    min(pm25) AS pm25_min,
                    max(pm25) AS pm25_max,
                    avg(temperature) AS temperature,
                    min(temperature) AS temperature_min,
                    max(temperature) AS temperature_max,
                    avg(humidity) AS humidity
                FROM device_esps
                WHERE status = 0
                GROUP BY hour, device_id
                WITH NO DATA;
                """,
                """
                CREATE MATERIALIZED VIEW IF NOT EXISTS hourly_sata
                WITH (timescaledb.continuous, timescaledb.materialized_only = true) AS
                SELECT time_bucket('1 hour', created_datetime, 'Asia/Tehran',
                                   TIMESTAMPTZ '2000-01-01 10:00:00+03:30') AS hour,
                    device_id,
                    avg(pm10) AS pm10,
                    min(pm10) AS pm10_min,
                    max(pm10) AS pm10_max,
                    avg(pm25) AS pm25,
                    min(pm25) AS pm25_min,
                    max(pm25) AS pm25_max,
                    avg(so2) AS so2,
                    min(so2) AS so2_min,
                    max(so2) AS so2_max,
                    avg(no2) AS no2,
                    min(no2) AS no2_min,
                    max(no2) AS no2_max,
                    avg(co) AS co,
                    min(co) AS co_min,
                    max(co) AS co_max,
                    avg(o3) AS o3,
                    min(o3) AS o3_min,
                    max(o3) AS o3_max,
                    avg(temperature) AS temperature,
                    min(temperature) AS temperature_min,
                    max(temperature) AS temperature_max,
                    avg(humidity) AS humidity,
                    avg(pressure) AS pressure,
                    avg(wind_speed) AS wind_speed,
                    avg(wind_direction) AS wind_direction,
                    avg(spl) AS spl,
                    avg(tvoc) AS tvoc
                FROM device_sata
                WHERE status = 0
                GROUP BY hour, device_id
                WITH NO DATA;
                """,
                # --------------------------------------------------------------
                # 2. Daily Particle CAGGs (EPA >= 18/24 valid hourly averages)
                # --------------------------------------------------------------
                """
                CREATE MATERIALIZED VIEW IF NOT EXISTS daily_ospm
                WITH (timescaledb.continuous, timescaledb.materialized_only = true) AS
                SELECT time_bucket('1 day', hour, 'Asia/Tehran',
                                   TIMESTAMPTZ '2000-01-01 10:00:00+03:30') AS day,
                    device_id,
                    CASE WHEN count(pm10) >= 18 THEN avg(pm10) ELSE NULL END AS pm10,
                    count(pm10) AS pm10_count,
                    CASE WHEN count(pm25) >= 18 THEN avg(pm25) ELSE NULL END AS pm25,
                    count(pm25) AS pm25_count
                FROM hourly_ospm
                GROUP BY day, device_id
                WITH NO DATA;
                """,
                """
                CREATE MATERIALIZED VIEW IF NOT EXISTS daily_esps
                WITH (timescaledb.continuous, timescaledb.materialized_only = true) AS
                SELECT time_bucket('1 day', hour, 'Asia/Tehran',
                                   TIMESTAMPTZ '2000-01-01 10:00:00+03:30') AS day,
                    device_id,
                    CASE WHEN count(pm10) >= 18 THEN avg(pm10) ELSE NULL END AS pm10,
                    count(pm10) AS pm10_count,
                    CASE WHEN count(pm25) >= 18 THEN avg(pm25) ELSE NULL END AS pm25,
                    count(pm25) AS pm25_count
                FROM hourly_esps
                GROUP BY day, device_id
                WITH NO DATA;
                """,
                # --------------------------------------------------------------
                # 3. Daily Gas + Particle EPA Views (true rolling 8-hour windows
                #    for CO & O3 with >= 6/8 valid hours per window and >= 18/24
                #    valid hours/windows per 10:00->10:00 AQI day)
                # --------------------------------------------------------------
                """
                CREATE OR REPLACE VIEW daily_sapa AS
                WITH rolling AS (
                    SELECT
                        hour,
                        device_id,
                        pm10,
                        pm25,
                        so2,
                        no2,
                        o3,
                        CASE
                            WHEN count(co) OVER (
                                PARTITION BY device_id
                                ORDER BY hour
                                RANGE BETWEEN INTERVAL '7 hours' PRECEDING AND CURRENT ROW
                            ) >= 6
                            THEN avg(co) OVER (
                                PARTITION BY device_id
                                ORDER BY hour
                                RANGE BETWEEN INTERVAL '7 hours' PRECEDING AND CURRENT ROW
                            )
                            ELSE NULL
                        END AS co_8h,
                        CASE
                            WHEN count(o3) OVER (
                                PARTITION BY device_id
                                ORDER BY hour
                                RANGE BETWEEN INTERVAL '7 hours' PRECEDING AND CURRENT ROW
                            ) >= 6
                            THEN avg(o3) OVER (
                                PARTITION BY device_id
                                ORDER BY hour
                                RANGE BETWEEN INTERVAL '7 hours' PRECEDING AND CURRENT ROW
                            )
                            ELSE NULL
                        END AS o3_8h
                    FROM hourly_sapa
                )
                SELECT
                    time_bucket('1 day', hour, 'Asia/Tehran',
                                TIMESTAMPTZ '2000-01-01 10:00:00+03:30') AS day,
                    device_id,
                    CASE WHEN count(pm10) >= 18 THEN avg(pm10) ELSE NULL END AS pm10,
                    CASE WHEN count(pm25) >= 18 THEN avg(pm25) ELSE NULL END AS pm25,
                    CASE WHEN count(so2) >= 18 THEN avg(so2) ELSE NULL END AS so2_24h,
                    CASE WHEN count(so2) >= 18 THEN max(so2) ELSE NULL END AS so2_1h,
                    CASE WHEN count(no2) >= 18 THEN max(no2) ELSE NULL END AS no2,
                    CASE WHEN count(co_8h) >= 18 THEN max(co_8h) ELSE NULL END AS co,
                    CASE WHEN count(o3_8h) >= 18 THEN max(o3_8h) ELSE NULL END AS o3_8h,
                    CASE WHEN count(o3) >= 18 THEN max(o3) ELSE NULL END AS o3_1h
                FROM rolling
                GROUP BY day, device_id;
                """,
                """
                CREATE OR REPLACE VIEW daily_sata AS
                WITH rolling AS (
                    SELECT
                        hour,
                        device_id,
                        pm10,
                        pm25,
                        so2,
                        no2,
                        o3,
                        CASE
                            WHEN count(co) OVER (
                                PARTITION BY device_id
                                ORDER BY hour
                                RANGE BETWEEN INTERVAL '7 hours' PRECEDING AND CURRENT ROW
                            ) >= 6
                            THEN avg(co) OVER (
                                PARTITION BY device_id
                                ORDER BY hour
                                RANGE BETWEEN INTERVAL '7 hours' PRECEDING AND CURRENT ROW
                            )
                            ELSE NULL
                        END AS co_8h,
                        CASE
                            WHEN count(o3) OVER (
                                PARTITION BY device_id
                                ORDER BY hour
                                RANGE BETWEEN INTERVAL '7 hours' PRECEDING AND CURRENT ROW
                            ) >= 6
                            THEN avg(o3) OVER (
                                PARTITION BY device_id
                                ORDER BY hour
                                RANGE BETWEEN INTERVAL '7 hours' PRECEDING AND CURRENT ROW
                            )
                            ELSE NULL
                        END AS o3_8h
                    FROM hourly_sata
                )
                SELECT
                    time_bucket('1 day', hour, 'Asia/Tehran',
                                TIMESTAMPTZ '2000-01-01 10:00:00+03:30') AS day,
                    device_id,
                    CASE WHEN count(pm10) >= 18 THEN avg(pm10) ELSE NULL END AS pm10,
                    CASE WHEN count(pm25) >= 18 THEN avg(pm25) ELSE NULL END AS pm25,
                    CASE WHEN count(so2) >= 18 THEN avg(so2) ELSE NULL END AS so2_24h,
                    CASE WHEN count(so2) >= 18 THEN max(so2) ELSE NULL END AS so2_1h,
                    CASE WHEN count(no2) >= 18 THEN max(no2) ELSE NULL END AS no2,
                    CASE WHEN count(co_8h) >= 18 THEN max(co_8h) ELSE NULL END AS co,
                    CASE WHEN count(o3_8h) >= 18 THEN max(o3_8h) ELSE NULL END AS o3_8h,
                    CASE WHEN count(o3) >= 18 THEN max(o3) ELSE NULL END AS o3_1h
                FROM rolling
                GROUP BY day, device_id;
                """,
                # --------------------------------------------------------------
                # 4. Calendar-Day Temperature & Humidity CAGGs (00:00+03:30)
                # --------------------------------------------------------------
                """
                CREATE MATERIALIZED VIEW IF NOT EXISTS hourly_ospm_temp
                WITH (timescaledb.continuous, timescaledb.materialized_only = true) AS
                SELECT time_bucket('1 hour', created_datetime, 'Asia/Tehran',
                                   TIMESTAMPTZ '2000-01-01 00:00:00+03:30') AS hour,
                    device_id,
                    avg(temperature) AS temperature,
                    min(temperature) AS temperature_min,
                    max(temperature) AS temperature_max,
                    avg(humidity) AS humidity
                FROM device_ospm
                WHERE status = 0
                GROUP BY hour, device_id
                WITH NO DATA;
                """,
                """
                CREATE MATERIALIZED VIEW IF NOT EXISTS daily_ospm_temp
                WITH (timescaledb.continuous, timescaledb.materialized_only = true) AS
                SELECT time_bucket('1 day', hour, 'Asia/Tehran',
                                   TIMESTAMPTZ '2000-01-01 00:00:00+03:30') AS day,
                    device_id,
                    min(temperature_min) AS temperature_min,
                    max(temperature_max) AS temperature_max,
                    avg(humidity) AS humidity
                FROM hourly_ospm_temp
                GROUP BY day, device_id
                WITH NO DATA;
                """,
                """
                CREATE MATERIALIZED VIEW IF NOT EXISTS hourly_sapa_temp
                WITH (timescaledb.continuous, timescaledb.materialized_only = true) AS
                SELECT time_bucket('1 hour', created_datetime, 'Asia/Tehran',
                                   TIMESTAMPTZ '2000-01-01 00:00:00+03:30') AS hour,
                    device_id,
                    avg(temperature) AS temperature,
                    min(temperature) AS temperature_min,
                    max(temperature) AS temperature_max,
                    avg(humidity) AS humidity
                FROM device_sapa
                WHERE status = 0
                GROUP BY hour, device_id
                WITH NO DATA;
                """,
                """
                CREATE MATERIALIZED VIEW IF NOT EXISTS daily_sapa_temp
                WITH (timescaledb.continuous, timescaledb.materialized_only = true) AS
                SELECT time_bucket('1 day', hour, 'Asia/Tehran',
                                   TIMESTAMPTZ '2000-01-01 00:00:00+03:30') AS day,
                    device_id,
                    min(temperature_min) AS temperature_min,
                    max(temperature_max) AS temperature_max,
                    avg(humidity) AS humidity
                FROM hourly_sapa_temp
                GROUP BY day, device_id
                WITH NO DATA;
                """,
                """
                CREATE MATERIALIZED VIEW IF NOT EXISTS hourly_esps_temp
                WITH (timescaledb.continuous, timescaledb.materialized_only = true) AS
                SELECT time_bucket('1 hour', created_datetime, 'Asia/Tehran',
                                   TIMESTAMPTZ '2000-01-01 00:00:00+03:30') AS hour,
                    device_id,
                    avg(temperature) AS temperature,
                    min(temperature) AS temperature_min,
                    max(temperature) AS temperature_max,
                    avg(humidity) AS humidity
                FROM device_esps
                WHERE status = 0
                GROUP BY hour, device_id
                WITH NO DATA;
                """,
                """
                CREATE MATERIALIZED VIEW IF NOT EXISTS daily_esps_temp
                WITH (timescaledb.continuous, timescaledb.materialized_only = true) AS
                SELECT time_bucket('1 day', hour, 'Asia/Tehran',
                                   TIMESTAMPTZ '2000-01-01 00:00:00+03:30') AS day,
                    device_id,
                    min(temperature_min) AS temperature_min,
                    max(temperature_max) AS temperature_max,
                    avg(humidity) AS humidity
                FROM hourly_esps_temp
                GROUP BY day, device_id
                WITH NO DATA;
                """,
                """
                CREATE MATERIALIZED VIEW IF NOT EXISTS hourly_sata_temp
                WITH (timescaledb.continuous, timescaledb.materialized_only = true) AS
                SELECT time_bucket('1 hour', created_datetime, 'Asia/Tehran',
                                   TIMESTAMPTZ '2000-01-01 00:00:00+03:30') AS hour,
                    device_id,
                    avg(temperature) AS temperature,
                    min(temperature) AS temperature_min,
                    max(temperature) AS temperature_max,
                    avg(humidity) AS humidity
                FROM device_sata
                WHERE status = 0
                GROUP BY hour, device_id
                WITH NO DATA;
                """,
                """
                CREATE MATERIALIZED VIEW IF NOT EXISTS daily_sata_temp
                WITH (timescaledb.continuous, timescaledb.materialized_only = true) AS
                SELECT time_bucket('1 day', hour, 'Asia/Tehran',
                                   TIMESTAMPTZ '2000-01-01 00:00:00+03:30') AS day,
                    device_id,
                    min(temperature_min) AS temperature_min,
                    max(temperature_max) AS temperature_max,
                    avg(humidity) AS humidity
                FROM hourly_sata_temp
                GROUP BY day, device_id
                WITH NO DATA;
                """,
            ],
            reverse_sql=[
                "DROP VIEW IF EXISTS daily_sata CASCADE;",
                "DROP VIEW IF EXISTS daily_sapa CASCADE;",
                "DROP MATERIALIZED VIEW IF EXISTS daily_esps CASCADE;",
                "DROP MATERIALIZED VIEW IF EXISTS daily_ospm CASCADE;",
                "DROP MATERIALIZED VIEW IF EXISTS hourly_sata CASCADE;",
                "DROP MATERIALIZED VIEW IF EXISTS hourly_esps CASCADE;",
                "DROP MATERIALIZED VIEW IF EXISTS hourly_sapa CASCADE;",
                "DROP MATERIALIZED VIEW IF EXISTS hourly_ospm CASCADE;",
                "DROP MATERIALIZED VIEW IF EXISTS daily_sata_temp CASCADE;",
                "DROP MATERIALIZED VIEW IF EXISTS hourly_sata_temp CASCADE;",
                "DROP MATERIALIZED VIEW IF EXISTS daily_esps_temp CASCADE;",
                "DROP MATERIALIZED VIEW IF EXISTS hourly_esps_temp CASCADE;",
                "DROP MATERIALIZED VIEW IF EXISTS daily_sapa_temp CASCADE;",
                "DROP MATERIALIZED VIEW IF EXISTS hourly_sapa_temp CASCADE;",
                "DROP MATERIALIZED VIEW IF EXISTS daily_ospm_temp CASCADE;",
                "DROP MATERIALIZED VIEW IF EXISTS hourly_ospm_temp CASCADE;",
            ],
        )
    ]
