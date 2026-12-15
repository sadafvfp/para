from django.db import migrations


class Migration(migrations.Migration):
    dependencies = [
        ("mytimescale", "0002_hypertables_sound"),
    ]

    operations = [
        migrations.RunSQL(
            sql=[
                """
                CREATE TABLE IF NOT EXISTS public.device_opsga (
                    created_datetime TIMESTAMPTZ NOT NULL,
                    device_id INTEGER NOT NULL,
                    no2 DOUBLE PRECISION,
                    so2 DOUBLE PRECISION,
                    no DOUBLE PRECISION,
                    co DOUBLE PRECISION,
                    o2 DOUBLE PRECISION,
                    h2s DOUBLE PRECISION,
                    dust DOUBLE PRECISION,
                    flow DOUBLE PRECISION,
                    temperature DOUBLE PRECISION,
                    pressure DOUBLE PRECISION,
                    status SMALLINT NOT NULL DEFAULT 0,
                    error_code SMALLINT,
                    is_interpolated BOOLEAN NOT NULL DEFAULT FALSE,
                    CONSTRAINT device_opsga_pkey PRIMARY KEY (created_datetime, device_id)
                );
                SELECT create_hypertable('public.device_opsga', 'created_datetime', chunk_time_interval => INTERVAL '1 month', if_not_exists => TRUE);
                CREATE INDEX IF NOT EXISTS idx_device_opsga_device_time ON public.device_opsga (device_id, created_datetime DESC);
                """
            ],
            reverse_sql=["DROP TABLE IF EXISTS public.device_opsga CASCADE;"],
        )
    ]
