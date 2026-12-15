from django.db import migrations


class Migration(migrations.Migration):
    dependencies = [
        ("mytimescale", "0005_hypertables_water"),
    ]

    operations = [
        migrations.RunSQL(
            sql=[
                """
                CREATE TABLE IF NOT EXISTS public.device_aqms12 (
                    created_datetime TIMESTAMPTZ NOT NULL,
                    device_id INTEGER NOT NULL,
                    pm10_aqi DOUBLE PRECISION,
                    pm25_aqi DOUBLE PRECISION,
                    so2_aqi DOUBLE PRECISION,
                    no2_aqi DOUBLE PRECISION,
                    o3_aqi DOUBLE PRECISION,
                    co_aqi DOUBLE PRECISION,
                    aqi DOUBLE PRECISION,
                    pollutant DOUBLE PRECISION,
                    CONSTRAINT device_aqms12_pkey PRIMARY KEY (created_datetime, device_id)
                );
                SELECT create_hypertable('public.device_aqms12', 'created_datetime', chunk_time_interval => INTERVAL '1 month', if_not_exists => TRUE);

                CREATE TABLE IF NOT EXISTS public.device_aqms24 (
                    created_datetime TIMESTAMPTZ NOT NULL,
                    device_id INTEGER NOT NULL,
                    pm10_aqi DOUBLE PRECISION,
                    pm25_aqi DOUBLE PRECISION,
                    so2_aqi DOUBLE PRECISION,
                    no2_aqi DOUBLE PRECISION,
                    o3_aqi DOUBLE PRECISION,
                    co_aqi DOUBLE PRECISION,
                    aqi DOUBLE PRECISION,
                    pollutant DOUBLE PRECISION,
                    CONSTRAINT device_aqms24_pkey PRIMARY KEY (created_datetime, device_id)
                );
                SELECT create_hypertable('public.device_aqms24', 'created_datetime', chunk_time_interval => INTERVAL '1 month', if_not_exists => TRUE);
                """
            ],
            reverse_sql=[
                """
                DROP TABLE IF EXISTS public.device_aqms12 CASCADE;
                DROP TABLE IF EXISTS public.device_aqms24 CASCADE;
                """
            ],
        )
    ]
