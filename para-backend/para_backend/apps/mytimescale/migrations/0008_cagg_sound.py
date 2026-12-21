from django.db import migrations


class Migration(migrations.Migration):
    atomic = False
    dependencies = [
        ("mytimescale", "0007_cagg_air"),
    ]

    operations = [
        migrations.RunSQL(
            sql=[
                # --------------------------------------------------------------
                # 1. 30-Minute Online Sound Index CAGG (LAeq,30min from 3-min leq)
                #    Shared origin 22:00+03:30 aligns :00/:30 buckets cleanly
                #    across the 30m -> 1h -> nighttime/daytime hierarchy.
                # --------------------------------------------------------------
                """
                CREATE MATERIALIZED VIEW IF NOT EXISTS thirty_min_ospl
                WITH (timescaledb.continuous, timescaledb.materialized_only = true) AS
                SELECT
                    time_bucket(
                        '30 minutes',
                        created_datetime,
                        'Asia/Tehran',
                        TIMESTAMPTZ '2000-01-01 22:00:00+03:30'
                    ) AS bucket,
                    device_id,
                    10.0::double precision * log10(
                        NULLIF(sum(power(10.0::double precision, leq / 10.0::double precision)), 0)
                        / NULLIF(count(leq)::double precision, 0)
                    ) AS leq,
                    sum(power(10.0::double precision, leq / 10.0::double precision)) AS leq_energy_sum,
                    count(leq) AS leq_count,
                    min(leq) AS leq_min,
                    max(leq) AS leq_max,
                    sum(pressure) AS pressure_sum,
                    count(pressure) AS pressure_count,
                    avg(pressure) AS pressure,
                    sum(humidity) AS humidity_sum,
                    count(humidity) AS humidity_count,
                    avg(humidity) AS humidity,
                    sum(temperature) AS temperature_sum,
                    count(temperature) AS temperature_count,
                    avg(temperature) AS temperature,
                    min(temperature) AS temperature_min,
                    max(temperature) AS temperature_max
                FROM device_ospl
                WHERE status = 0
                GROUP BY bucket, device_id
                WITH NO DATA;
                """,
                # --------------------------------------------------------------
                # 2. Hierarchical 1-Hour OSPL CAGG on top of thirty_min_ospl
                #    Uses sample-weighted energy & linear sums with NULLIF guards.
                # --------------------------------------------------------------
                """
                CREATE MATERIALIZED VIEW IF NOT EXISTS hourly_ospl
                WITH (timescaledb.continuous, timescaledb.materialized_only = true) AS
                SELECT
                    time_bucket(
                        '1 hour',
                        bucket,
                        'Asia/Tehran',
                        TIMESTAMPTZ '2000-01-01 22:00:00+03:30'
                    ) AS hour,
                    device_id,
                    10.0::double precision * log10(
                        NULLIF(sum(leq_energy_sum), 0)
                        / NULLIF(sum(leq_count)::double precision, 0)
                    ) AS leq,
                    min(leq_min) AS leq_min,
                    max(leq_max) AS leq_max,
                    sum(pressure_sum) / NULLIF(sum(pressure_count)::double precision, 0) AS pressure,
                    sum(humidity_sum) / NULLIF(sum(humidity_count)::double precision, 0) AS humidity,
                    sum(temperature_sum) / NULLIF(sum(temperature_count)::double precision, 0) AS temperature,
                    min(temperature_min) AS temperature_min,
                    max(temperature_max) AS temperature_max
                FROM thirty_min_ospl
                GROUP BY hour, device_id
                WITH NO DATA;
                """,
                # --------------------------------------------------------------
                # 3a. Nighttime CAGG (22:00 -> 07:00 = 9 hours, 07:00 origin so
                #     the bucket closes at 07:00 and materializes at 07:04 AM)
                # --------------------------------------------------------------
                """
                CREATE MATERIALIZED VIEW IF NOT EXISTS nighttime_leq_cagg
                WITH (timescaledb.continuous, timescaledb.materialized_only = true) AS
                SELECT
                    device_id,
                    time_bucket(
                        '1 day',
                        hour,
                        'Asia/Tehran',
                        TIMESTAMPTZ '2000-01-01 07:00:00+03:30'
                    ) AS day,
                    min(leq) AS leq_min,
                    max(leq) AS leq_max,
                    sum(humidity) AS humidity,
                    count(humidity) AS humidity_count,
                    sum(pressure) AS pressure,
                    count(pressure) AS pressure_count,
                    min(temperature_min) AS temperature_min,
                    max(temperature_max) AS temperature_max,
                    count(leq) AS leq_count,
                    10.0::double precision * log10(
                        NULLIF(sum(power(10.0::double precision, leq / 10.0::double precision)), 0)
                        / NULLIF(count(leq)::double precision, 0)
                    ) AS leq
                FROM hourly_ospl
                WHERE (hour AT TIME ZONE INTERVAL '+03:30')::time >= '22:00:00'::time
                   OR (hour AT TIME ZONE INTERVAL '+03:30')::time <  '07:00:00'::time
                GROUP BY day, device_id
                WITH NO DATA;
                """,
                # --------------------------------------------------------------
                # 3b. Thin regular VIEW restoring exact 22:00:00+03:30 labels
                # --------------------------------------------------------------
                """
                CREATE OR REPLACE VIEW nighttime_leq AS
                SELECT
                    device_id,
                    day + INTERVAL '15 hours' AS day,
                    leq_min,
                    leq_max,
                    humidity,
                    humidity_count,
                    pressure,
                    pressure_count,
                    temperature_min,
                    temperature_max,
                    leq_count,
                    leq
                FROM nighttime_leq_cagg;
                """,
                # --------------------------------------------------------------
                # 4a. Daytime CAGG (07:00 -> 22:00 = 15 hours, shared 22:00 origin)
                # --------------------------------------------------------------
                """
                CREATE MATERIALIZED VIEW IF NOT EXISTS daytime_leq_cagg
                WITH (timescaledb.continuous, timescaledb.materialized_only = true) AS
                SELECT
                    device_id,
                    time_bucket(
                        '1 day',
                        hour,
                        'Asia/Tehran',
                        TIMESTAMPTZ '2000-01-01 22:00:00+03:30'
                    ) AS day,
                    min(leq) AS leq_min,
                    max(leq) AS leq_max,
                    sum(humidity) AS humidity,
                    count(humidity) AS humidity_count,
                    sum(pressure) AS pressure,
                    count(pressure) AS pressure_count,
                    min(temperature_min) AS temperature_min,
                    max(temperature_max) AS temperature_max,
                    count(leq) AS leq_count,
                    10.0::double precision * log10(
                        NULLIF(sum(power(10.0::double precision, leq / 10.0::double precision)), 0)
                        / NULLIF(count(leq)::double precision, 0)
                    ) AS leq
                FROM hourly_ospl
                WHERE (hour AT TIME ZONE INTERVAL '+03:30')::time >= '07:00:00'::time
                  AND (hour AT TIME ZONE INTERVAL '+03:30')::time <  '22:00:00'::time
                GROUP BY day, device_id
                WITH NO DATA;
                """,
                # --------------------------------------------------------------
                # 4b. Thin regular VIEW restoring exact 00:00:00+03:30 day labels
                # --------------------------------------------------------------
                """
                CREATE OR REPLACE VIEW daytime_leq AS
                SELECT
                    device_id,
                    day + INTERVAL '2 hours' AS day,
                    leq_min,
                    leq_max,
                    humidity,
                    humidity_count,
                    pressure,
                    pressure_count,
                    temperature_min,
                    temperature_max,
                    leq_count,
                    leq
                FROM daytime_leq_cagg;
                """,
                # --------------------------------------------------------------
                # 5. Daily Ldn Sound Index VIEW combining daytime (15h) and
                #    nighttime (9h with +10 dB penalty) + weighted weather stats
                # --------------------------------------------------------------
                """
                CREATE OR REPLACE VIEW daily_leq AS
                SELECT
                    COALESCE(d.day, n.day + INTERVAL '2 hours') AS day,
                    COALESCE(d.device_id, n.device_id) AS device_id,
                    CASE
                        WHEN d.leq IS NOT NULL AND n.leq IS NOT NULL THEN
                            10.0::double precision * log10(
                                NULLIF(
                                    (
                                        15.0::double precision * power(10.0::double precision, d.leq / 10.0::double precision)
                                        + 9.0::double precision * power(10.0::double precision, (n.leq + 10.0::double precision) / 10.0::double precision)
                                    ) / 24.0::double precision,
                                    0
                                )
                            )
                        ELSE NULL
                    END AS leq,
                    d.leq AS daytime_leq,
                    n.leq AS nighttime_leq,
                    LEAST(d.leq_min, n.leq_min) AS leq_min,
                    GREATEST(d.leq_max, n.leq_max) AS leq_max,
                    (COALESCE(d.humidity, 0) + COALESCE(n.humidity, 0))
                        / NULLIF((COALESCE(d.humidity_count, 0) + COALESCE(n.humidity_count, 0))::double precision, 0)
                        AS humidity,
                    (COALESCE(d.pressure, 0) + COALESCE(n.pressure, 0))
                        / NULLIF((COALESCE(d.pressure_count, 0) + COALESCE(n.pressure_count, 0))::double precision, 0)
                        AS pressure,
                    LEAST(d.temperature_min, n.temperature_min) AS temperature_min,
                    GREATEST(d.temperature_max, n.temperature_max) AS temperature_max
                FROM daytime_leq d
                FULL OUTER JOIN nighttime_leq n
                    ON d.device_id = n.device_id
                   AND d.day = n.day + INTERVAL '2 hours';
                """,
            ],
            reverse_sql=[
                "DROP VIEW IF EXISTS daily_leq CASCADE;",
                "DROP VIEW IF EXISTS daytime_leq CASCADE;",
                "DROP MATERIALIZED VIEW IF EXISTS daytime_leq_cagg CASCADE;",
                "DROP VIEW IF EXISTS nighttime_leq CASCADE;",
                "DROP MATERIALIZED VIEW IF EXISTS nighttime_leq_cagg CASCADE;",
                "DROP MATERIALIZED VIEW IF EXISTS hourly_ospl CASCADE;",
                "DROP MATERIALIZED VIEW IF EXISTS thirty_min_ospl CASCADE;",
            ],
        )
    ]
