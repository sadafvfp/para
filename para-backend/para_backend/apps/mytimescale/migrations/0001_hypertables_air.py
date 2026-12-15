from django.db import migrations


class Migration(migrations.Migration):
    initial = True
    dependencies = [
        ("device", "0009_refactor_device_models"),
    ]

    operations = [
        migrations.RunSQL(
            sql=[
                """
                CREATE EXTENSION IF NOT EXISTS timescaledb;

                CREATE TABLE IF NOT EXISTS public.device_ospm (
                    created_datetime TIMESTAMPTZ NOT NULL,
                    device_id INTEGER NOT NULL,
                    pm10 DOUBLE PRECISION,
                    pm25 DOUBLE PRECISION,
                    temperature DOUBLE PRECISION,
                    humidity DOUBLE PRECISION,
                    flow DOUBLE PRECISION,
                    status SMALLINT NOT NULL DEFAULT 0,
                    error_code SMALLINT,
                    is_interpolated BOOLEAN NOT NULL DEFAULT FALSE,
                    CONSTRAINT device_ospm_pkey PRIMARY KEY (created_datetime, device_id)
                );
                SELECT create_hypertable('public.device_ospm', 'created_datetime', chunk_time_interval => INTERVAL '1 month', if_not_exists => TRUE);
                CREATE INDEX IF NOT EXISTS idx_device_ospm_device_time ON public.device_ospm (device_id, created_datetime DESC);

                CREATE TABLE IF NOT EXISTS public.device_sapa (
                    created_datetime TIMESTAMPTZ NOT NULL,
                    device_id INTEGER NOT NULL,
                    pm10 DOUBLE PRECISION,
                    pm25 DOUBLE PRECISION,
                    so2 DOUBLE PRECISION,
                    no2 DOUBLE PRECISION,
                    o3 DOUBLE PRECISION,
                    co DOUBLE PRECISION,
                    temperature DOUBLE PRECISION,
                    humidity DOUBLE PRECISION,
                    flow DOUBLE PRECISION,
                    status SMALLINT NOT NULL DEFAULT 0,
                    error_code SMALLINT,
                    is_interpolated BOOLEAN NOT NULL DEFAULT FALSE,
                    CONSTRAINT device_sapa_pkey PRIMARY KEY (created_datetime, device_id)
                );
                SELECT create_hypertable('public.device_sapa', 'created_datetime', chunk_time_interval => INTERVAL '1 month', if_not_exists => TRUE);
                CREATE INDEX IF NOT EXISTS idx_device_sapa_device_time ON public.device_sapa (device_id, created_datetime DESC);

                CREATE TABLE IF NOT EXISTS public.device_esps (
                    created_datetime TIMESTAMPTZ NOT NULL,
                    device_id INTEGER NOT NULL,
                    pm10 DOUBLE PRECISION,
                    pm25 DOUBLE PRECISION,
                    temperature DOUBLE PRECISION,
                    humidity DOUBLE PRECISION,
                    flow DOUBLE PRECISION,
                    status SMALLINT NOT NULL DEFAULT 0,
                    error_code SMALLINT,
                    is_interpolated BOOLEAN NOT NULL DEFAULT FALSE,
                    CONSTRAINT device_esps_pkey PRIMARY KEY (created_datetime, device_id)
                );
                SELECT create_hypertable('public.device_esps', 'created_datetime', chunk_time_interval => INTERVAL '1 month', if_not_exists => TRUE);
                CREATE INDEX IF NOT EXISTS idx_device_esps_device_time ON public.device_esps (device_id, created_datetime DESC);

                CREATE TABLE IF NOT EXISTS public.device_sata (
                    created_datetime TIMESTAMPTZ NOT NULL,
                    device_id INTEGER NOT NULL,
                    pm10 DOUBLE PRECISION,
                    pm25 DOUBLE PRECISION,
                    so2 DOUBLE PRECISION,
                    no2 DOUBLE PRECISION,
                    o3 DOUBLE PRECISION,
                    co DOUBLE PRECISION,
                    temperature DOUBLE PRECISION,
                    humidity DOUBLE PRECISION,
                    tvoc DOUBLE PRECISION,
                    pressure DOUBLE PRECISION,
                    spl DOUBLE PRECISION,
                    wind_direction DOUBLE PRECISION,
                    wind_speed DOUBLE PRECISION,
                    flow DOUBLE PRECISION,
                    status SMALLINT NOT NULL DEFAULT 0,
                    error_code SMALLINT,
                    is_interpolated BOOLEAN NOT NULL DEFAULT FALSE,
                    CONSTRAINT device_sata_pkey PRIMARY KEY (created_datetime, device_id)
                );
                SELECT create_hypertable('public.device_sata', 'created_datetime', chunk_time_interval => INTERVAL '1 month', if_not_exists => TRUE);
                CREATE INDEX IF NOT EXISTS idx_device_sata_device_time ON public.device_sata (device_id, created_datetime DESC);

                CREATE TABLE IF NOT EXISTS public.device_sata2 (
                    created_datetime TIMESTAMPTZ NOT NULL,
                    device_id INTEGER NOT NULL,
                    solar_radiation DOUBLE PRECISION,
                    temperature DOUBLE PRECISION,
                    humidity DOUBLE PRECISION,
                    rain DOUBLE PRECISION,
                    snow DOUBLE PRECISION,
                    evaporation DOUBLE PRECISION,
                    soil_temperature DOUBLE PRECISION,
                    soil_moisture DOUBLE PRECISION,
                    wind_direction DOUBLE PRECISION,
                    wind_speed DOUBLE PRECISION,
                    status SMALLINT NOT NULL DEFAULT 0,
                    error_code SMALLINT,
                    is_interpolated BOOLEAN NOT NULL DEFAULT FALSE,
                    CONSTRAINT device_sata2_pkey PRIMARY KEY (created_datetime, device_id)
                );
                SELECT create_hypertable('public.device_sata2', 'created_datetime', chunk_time_interval => INTERVAL '1 month', if_not_exists => TRUE);
                CREATE INDEX IF NOT EXISTS idx_device_sata2_device_time ON public.device_sata2 (device_id, created_datetime DESC);
                """
            ],
            reverse_sql=[
                """
                DROP TABLE IF EXISTS public.device_sapa CASCADE;
                DROP TABLE IF EXISTS public.device_ospm CASCADE;
                DROP TABLE IF EXISTS public.device_esps CASCADE;
                DROP TABLE IF EXISTS public.device_sata CASCADE;
                DROP TABLE IF EXISTS public.device_sata2 CASCADE;
                """
            ],
        )
    ]
