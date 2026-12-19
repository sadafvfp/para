from django.db import migrations


class Migration(migrations.Migration):
    atomic = False
    dependencies = [
        ("mytimescale", "0007_cagg_air"),
    ]

    operations = [
        migrations.RunSQL(
            sql=[
                """ -- 1. Single hourly CAGG using shared origin 2000-01-01 22:00:00+03:30
                    --    (Produces the exact same :00 hourly buckets in +03:30!)
                    CREATE MATERIALIZED VIEW hourly_average_ospl
                    WITH (timescaledb.continuous, timescaledb.materialized_only = false) AS
                    SELECT
                        time_bucket(
                            '01:00:00'::interval,
                            device_ospl.created_datetime,
                            '2000-01-01 22:00:00+03:30'::timestamptz
                        ) AS hour,
                        device_ospl.device_id,
                        10::double precision * (
                            ln(
                                sum(power(10::double precision, device_ospl.leq / 10.0::double precision))
                                / count(device_ospl.leq)::double precision
                            ) / ln(10::double precision)
                        ) AS leq,
                        avg(device_ospl.pressure)  AS pressure,
                        avg(device_ospl.humidity)  AS humidity,
                        avg(device_ospl.temperature)  AS temperature
                    FROM device_ospl
                    GROUP BY
                        time_bucket(
                            '01:00:00'::interval,
                            device_ospl.created_datetime,
                            '2000-01-01 22:00:00+03:30'::timestamptz
                        ),
                        device_ospl.device_id
                    WITH NO DATA;


                    -- 2. Nighttime CAGG (exact same origin: 2000-01-01 22:00:00+03:30)
                    CREATE MATERIALIZED VIEW nighttime_leq
                    WITH (timescaledb.continuous, timescaledb.materialized_only = false) AS
                    SELECT
                        hourly_average_ospl.device_id,
                        time_bucket(
                            '24:00:00'::interval,
                            hourly_average_ospl.hour,
                            '2000-01-01 22:00:00+03:30'::timestamptz
                        ) AS day,
                        min(hourly_average_ospl.leq) AS leq_min,
                        max(hourly_average_ospl.leq) AS leq_max,
                        sum(hourly_average_ospl.humidity) AS humidity,
                        count(hourly_average_ospl.humidity) AS humidity_count,
                        sum(hourly_average_ospl.pressure) AS pressure,
                        count(hourly_average_ospl.pressure) AS pressure_count,
                        min(hourly_average_ospl.temperature) AS temperature_min,
                        max(hourly_average_ospl.temperature) AS temperature_max,
                        10::double precision * (
                            ln(
                                sum(power(10::double precision, hourly_average_ospl.leq / 10.0::double precision))
                                / count(hourly_average_ospl.leq)::double precision
                            ) / ln(10::double precision)
                        ) AS leq
                    FROM hourly_average_ospl
                    WHERE (hourly_average_ospl.hour AT TIME ZONE INTERVAL '+03:30')::time >= '22:00:00'::time
                    OR (hourly_average_ospl.hour AT TIME ZONE INTERVAL '+03:30')::time <  '07:00:00'::time
                    GROUP BY
                        time_bucket(
                            '24:00:00'::interval,
                            hourly_average_ospl.hour,
                            '2000-01-01 22:00:00+03:30'::timestamptz
                        ),
                        hourly_average_ospl.device_id
                    WITH NO DATA;


                    -- 3a. Daytime CAGG (exact same origin: 2000-01-01 22:00:00+03:30)
                    CREATE MATERIALIZED VIEW daytime_leq_cagg
                    WITH (timescaledb.continuous, timescaledb.materialized_only = false) AS
                    SELECT
                        hourly_average_ospl.device_id,
                        time_bucket(
                            '24:00:00'::interval,
                            hourly_average_ospl.hour,
                            '2000-01-01 22:00:00+03:30'::timestamptz
                        ) AS day,
                        min(hourly_average_ospl.leq) AS leq_min,
                        max(hourly_average_ospl.leq) AS leq_max,
                        sum(hourly_average_ospl.humidity) AS humidity,
                        count(hourly_average_ospl.humidity) AS humidity_count,
                        sum(hourly_average_ospl.pressure) AS pressure,
                        count(hourly_average_ospl.pressure) AS pressure_count,
                        min(hourly_average_ospl.temperature) AS temperature_min,
                        max(hourly_average_ospl.temperature) AS temperature_max,
                        10::double precision * (
                            ln(
                                sum(power(10::double precision, hourly_average_ospl.leq / 10.0::double precision))
                                / count(hourly_average_ospl.leq)::double precision
                            ) / ln(10::double precision)
                        ) AS leq
                    FROM hourly_average_ospl
                    WHERE (hourly_average_ospl.hour AT TIME ZONE INTERVAL '+03:30')::time >= '07:00:00'::time
                    AND (hourly_average_ospl.hour AT TIME ZONE INTERVAL '+03:30')::time <  '22:00:00'::time
                    GROUP BY
                        time_bucket(
                            '24:00:00'::interval,
                            hourly_average_ospl.hour,
                            '2000-01-01 22:00:00+03:30'::timestamptz
                        ),
                        hourly_average_ospl.device_id
                    WITH NO DATA;


                    -- 3b. Thin regular VIEW restoring exact 00:00:00+03:30 day labels
                    CREATE VIEW daytime_leq AS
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
                        leq
                    FROM daytime_leq_cagg;

                        """
            ],
            reverse_sql=["DROP MATERIALIZED VIEW nighttime_leq;\
                    DROP MATERIALIZED VIEW daytime_leq;\
                    DROP MATERIALIZED VIEW hourly_average_ospl;\
                "],
        )
    ]
