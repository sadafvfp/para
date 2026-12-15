from django.db import migrations


class Migration(migrations.Migration):
    dependencies = [
        ("mytimescale", "0004_hypertables_kit"),
    ]

    operations = [
        migrations.RunSQL(
            sql=[
                """
                CREATE TABLE IF NOT EXISTS public.device_phmeter (
                    created_datetime TIMESTAMPTZ NOT NULL,
                    device_id INTEGER NOT NULL,
                    ph DOUBLE PRECISION,
                    ph_min DOUBLE PRECISION,
                    ph_max DOUBLE PRECISION,
                    ph_avg DOUBLE PRECISION,
                    temperature DOUBLE PRECISION,
                    temperature_avg DOUBLE PRECISION,
                    temperature_min DOUBLE PRECISION,
                    temperature_max DOUBLE PRECISION,
                    status SMALLINT NOT NULL DEFAULT 0,
                    error_code SMALLINT,
                    is_interpolated BOOLEAN NOT NULL DEFAULT FALSE,
                    CONSTRAINT device_phmeter_pkey PRIMARY KEY (created_datetime, device_id)
                );
                SELECT create_hypertable('public.device_phmeter', 'created_datetime', chunk_time_interval => INTERVAL '1 month', if_not_exists => TRUE);
                CREATE INDEX IF NOT EXISTS idx_device_phmeter_device_time ON public.device_phmeter (device_id, created_datetime DESC);
                """
            ],
            reverse_sql=["DROP TABLE IF EXISTS public.device_phmeter CASCADE;"],
        )
    ]
