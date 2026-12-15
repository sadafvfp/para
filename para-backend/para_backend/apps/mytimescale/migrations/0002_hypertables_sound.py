from django.db import migrations


class Migration(migrations.Migration):
    dependencies = [
        ("mytimescale", "0001_hypertables_air"),
    ]

    operations = [
        migrations.RunSQL(
            sql=[
                """
                CREATE TABLE IF NOT EXISTS public.device_ospl (
                    created_datetime TIMESTAMPTZ NOT NULL,
                    device_id INTEGER NOT NULL,
                    spl DOUBLE PRECISION,
                    spl_min DOUBLE PRECISION,
                    spl_max DOUBLE PRECISION,
                    leq DOUBLE PRECISION,
                    pressure DOUBLE PRECISION,
                    temperature DOUBLE PRECISION,
                    humidity DOUBLE PRECISION,
                    status SMALLINT NOT NULL DEFAULT 0,
                    error_code SMALLINT,
                    is_interpolated BOOLEAN NOT NULL DEFAULT FALSE,
                    CONSTRAINT device_ospl_pkey PRIMARY KEY (created_datetime, device_id)
                );
                SELECT create_hypertable('public.device_ospl', 'created_datetime', chunk_time_interval => INTERVAL '1 month', if_not_exists => TRUE);
                CREATE INDEX IF NOT EXISTS idx_device_ospl_device_time ON public.device_ospl (device_id, created_datetime DESC);

                CREATE TABLE IF NOT EXISTS public.device_osplc1 (
                    created_datetime TIMESTAMPTZ NOT NULL,
                    device_id INTEGER NOT NULL,
                    rh DOUBLE PRECISION,
                    laf DOUBLE PRECISION,
                    las DOUBLE PRECISION,
                    lcf DOUBLE PRECISION,
                    lcs DOUBLE PRECISION,
                    lzf DOUBLE PRECISION,
                    lzs DOUBLE PRECISION,
                    power DOUBLE PRECISION,
                    temp_inside DOUBLE PRECISION,
                    temp_outside DOUBLE PRECISION,
                    fleq_8h DOUBLE PRECISION,
                    laf_max DOUBLE PRECISION,
                    laf_min DOUBLE PRECISION,
                    las_max DOUBLE PRECISION,
                    las_min DOUBLE PRECISION,
                    laeq_t DOUBLE PRECISION,
                    la_peak DOUBLE PRECISION,
                    lcf_max DOUBLE PRECISION,
                    lcf_min DOUBLE PRECISION,
                    lcs_max DOUBLE PRECISION,
                    lcs_min DOUBLE PRECISION,
                    lceq_t DOUBLE PRECISION,
                    lc_peak DOUBLE PRECISION,
                    lzf_max DOUBLE PRECISION,
                    lzf_min DOUBLE PRECISION,
                    lzeq_t DOUBLE PRECISION,
                    lz_peak DOUBLE PRECISION,
                    rleq_8h DOUBLE PRECISION,
                    current DOUBLE PRECISION,
                    fleq_24h DOUBLE PRECISION,
                    rleq_24h DOUBLE PRECISION,
                    voltage DOUBLE PRECISION,
                    daily_idx DOUBLE PRECISION,
                    night_idx DOUBLE PRECISION,
                    online_idx DOUBLE PRECISION,
                    pressure DOUBLE PRECISION,
                    lzs_min DOUBLE PRECISION,
                    lzs_max DOUBLE PRECISION,
                    status SMALLINT NOT NULL DEFAULT 0,
                    error_code SMALLINT,
                    is_interpolated BOOLEAN NOT NULL DEFAULT FALSE,
                    CONSTRAINT device_osplc1_pkey PRIMARY KEY (created_datetime, device_id)
                );
                SELECT create_hypertable('public.device_osplc1', 'created_datetime', chunk_time_interval => INTERVAL '1 month', if_not_exists => TRUE);
                CREATE INDEX IF NOT EXISTS idx_device_osplc1_device_time ON public.device_osplc1 (device_id, created_datetime DESC);
                """
            ],
            reverse_sql=[
                """
                DROP TABLE IF EXISTS public.device_osplc1 CASCADE;
                DROP TABLE IF EXISTS public.device_ospl CASCADE;
                """
            ],
        )
    ]
