from django.db import migrations


def _create_air_rolling_hypertable_sql(table_name: str) -> str:
    return f"""
    CREATE TABLE IF NOT EXISTS public.{table_name} (
        created_datetime TIMESTAMPTZ NOT NULL,
        device_type VARCHAR(20) NOT NULL,
        device_id INTEGER NOT NULL,
        pm10 DOUBLE PRECISION,
        pm25 DOUBLE PRECISION,
        so2_24h DOUBLE PRECISION,
        so2_1h DOUBLE PRECISION,
        no2 DOUBLE PRECISION,
        co DOUBLE PRECISION,
        o3_8h DOUBLE PRECISION,
        o3_1h DOUBLE PRECISION,
        CONSTRAINT {table_name}_pkey PRIMARY KEY (created_datetime, device_type, device_id)
    );
    SELECT create_hypertable(
        'public.{table_name}',
        'created_datetime',
        chunk_time_interval => INTERVAL '3 months',
        if_not_exists => TRUE
    );
    CREATE INDEX IF NOT EXISTS idx_{table_name}_device_time
        ON public.{table_name} (device_type, device_id, created_datetime DESC);
    ALTER TABLE public.{table_name} SET (
        timescaledb.compress,
        timescaledb.compress_segmentby = 'device_type, device_id',
        timescaledb.compress_orderby = 'created_datetime DESC'
    );
    SELECT add_compression_policy(
        'public.{table_name}',
        INTERVAL '6 months',
        if_not_exists => TRUE
    );
    """


class Migration(migrations.Migration):
    atomic = False
    dependencies = [
        ("mytimescale", "0011_compression_policies"),
    ]

    operations = [
        migrations.RunSQL(
            sql=[
                _create_air_rolling_hypertable_sql("device_air12"),
                _create_air_rolling_hypertable_sql("device_air24"),
            ],
            reverse_sql=[
                "SELECT remove_compression_policy('public.device_air24', if_exists => TRUE);",
                "SELECT remove_compression_policy('public.device_air12', if_exists => TRUE);",
                "DROP TABLE IF EXISTS public.device_air24 CASCADE;",
                "DROP TABLE IF EXISTS public.device_air12 CASCADE;",
            ],
        )
    ]
