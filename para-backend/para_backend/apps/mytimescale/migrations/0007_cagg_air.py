from django.db import migrations


class Migration(migrations.Migration):
    atomic = False
    dependencies = [
        ("mytimescale", "0006_hypertables_aqms"),
    ]

    operations = [
        migrations.RunSQL(
            sql=[
                """
                CREATE MATERIALIZED VIEW IF NOT EXISTS hourly_ospm
                WITH (timescaledb.continuous) AS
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
                WITH (timescaledb.continuous) AS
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
                WITH (timescaledb.continuous) AS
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
                    CREATE MATERIALIZED VIEW IF NOT EXISTS eight_hour_sapa
                    WITH (timescaledb.continuous) AS
                    SELECT time_bucket('8 hours', created_datetime, 'Asia/Tehran',
                                        TIMESTAMPTZ '2000-01-01 10:00:00+03:30') AS hour,
                        device_id,

                        sum(pm10) AS pm10_sum,
                        count(pm10) AS pm10_count,

                        sum(pm25) AS pm25_sum,
                        count(pm25) AS pm25_count,

                        sum(so2) AS so2_sum,
                        count(so2) AS so2_count,
                        max(so2) AS so2_max,  # max hourly so2

                        max(no2) AS no2_max, # max hourly no2

                        avg(co) AS co,

                        avg(o3) AS o3,  # avg 8 hour o3
                        max(o3) AS o3_max, # max hourly o3
                        min(o3) AS o3_min

                    FROM hourly_sapa
                    GROUP BY hour, device_id
                    WITH NO DATA;
                """,
                """
                CREATE MATERIALIZED VIEW IF NOT EXISTS daily_ospm
                WITH (timescaledb.continuous) AS
                SELECT time_bucket('1 day', hour, 'Asia/Tehran',
                                   TIMESTAMPTZ '2000-01-01 10:00:00+03:30') AS day,
                    device_id,
                    avg(pm10) AS pm10,
                    avg(pm25) AS pm25
                FROM hourly_ospm
                GROUP BY day, device_id
                WITH NO DATA;
                """,
                """
                CREATE MATERIALIZED VIEW IF NOT EXISTS daily_sapa
                WITH (timescaledb.continuous) AS
                SELECT time_bucket('1 day', hour, 'Asia/Tehran',
                                   TIMESTAMPTZ '2000-01-01 10:00:00+03:30') AS day,
                    device_id,
                    sum(pm10_sum)/sum(pm10_count) AS pm10,

                    sum(pm25_sum)/sum(pm25_count) AS pm25,

                    sum(so2_sum)/sum(so2_count) AS so2_24h,
                    max(so2_max) AS so2_1h,
                    max(no2_max) AS no2,
                    max(co) AS co,

                    avg(o3) AS o3_8h,
                    max(o3_max) AS o3_1h

                FROM eight_hour
                GROUP BY day, device_id
                WITH NO DATA;
                """,
                """
                CREATE MATERIALIZED VIEW IF NOT EXISTS daily_esps
                WITH (timescaledb.continuous) AS
                SELECT time_bucket('1 day', hour, 'Asia/Tehran',
                                   TIMESTAMPTZ '2000-01-01 10:00:00+03:30') AS day,
                    device_id,
                    avg(pm10) AS pm10,
                    avg(pm25) AS pm25
                FROM hourly_esps
                GROUP BY day, device_id
                WITH NO DATA;
                """,
                """
                CREATE MATERIALIZED VIEW IF NOT EXISTS hourly_ospm_temp
                WITH (timescaledb.continuous) AS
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
                WITH (timescaledb.continuous) AS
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
                    WITH (timescaledb.continuous) AS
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
                    WITH (timescaledb.continuous) AS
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
                    WITH (timescaledb.continuous) AS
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
                    WITH (timescaledb.continuous) AS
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
            ],
            reverse_sql=[
                "DROP MATERIALIZED VIEW IF EXISTS daily_esps CASCADE;",
                "DROP MATERIALIZED VIEW IF EXISTS daily_sapa CASCADE;",
                "DROP MATERIALIZED VIEW IF EXISTS daily_ospm CASCADE;",
                "DROP MATERIALIZED VIEW IF EXISTS hourly_esps CASCADE;",
                "DROP MATERIALIZED VIEW IF EXISTS hourly_sapa CASCADE;",
                "DROP MATERIALIZED VIEW IF EXISTS eight_hour_sapa CASCADE;",
                "DROP MATERIALIZED VIEW IF EXISTS hourly_ospm CASCADE;",
                "DROP MATERIALIZED VIEW IF EXISTS daily_ospm_temp CASCADE;",
                "DROP MATERIALIZED VIEW IF EXISTS hourly_ospm_temp CASCADE;",
                "DROP MATERIALIZED VIEW IF EXISTS daily_sapa_temp CASCADE;",
                "DROP MATERIALIZED VIEW IF EXISTS hourly_sapa_temp CASCADE;",
                "DROP MATERIALIZED VIEW IF EXISTS daily_esps_temp CASCADE;",
                "DROP MATERIALIZED VIEW IF EXISTS hourly_esps_temp CASCADE;",
            ],
        )
    ]
