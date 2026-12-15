from django.db import migrations


class Migration(migrations.Migration):
    dependencies = [
        ("mytimescale", "0003_hypertables_stack"),
    ]

    operations = [
        migrations.RunSQL(
            sql=[
                """
                DO $$
                DECLARE
                    has_legacy_kit BOOLEAN;
                    kit_status_col TEXT;
                    has_legacy_multigas BOOLEAN;
                    mg_status_col TEXT;
                BEGIN
                    -- Upgrade legacy device_kit (created by device.0001_initial with id/device_id FK)
                    SELECT EXISTS (
                        SELECT 1 FROM information_schema.columns
                        WHERE table_schema = 'public' AND table_name = 'device_kit' AND column_name = 'device_id'
                    ) AND NOT EXISTS (
                        SELECT 1 FROM information_schema.columns
                        WHERE table_schema = 'public' AND table_name = 'device_kit' AND column_name = 'parent_device_id'
                    ) INTO has_legacy_kit;

                    IF has_legacy_kit THEN
                        SELECT CASE
                            WHEN EXISTS (
                                SELECT 1 FROM information_schema.columns
                                WHERE table_schema = 'public' AND table_name = 'device_kit' AND column_name = 'status'
                            ) THEN 'status'
                            ELSE 'status_flag'
                        END INTO kit_status_col;

                        DROP TABLE IF EXISTS pg_temp._legacy_kit_buf;
                        EXECUTE format(
                            'CREATE TEMP TABLE _legacy_kit_buf AS
                             SELECT k.created_datetime, d.device_id AS parent_device_id, d.device_type AS parent_device_type,
                                    k.spl, k.voc, k.pressure, COALESCE(k.%I, 0)::SMALLINT AS status,
                                    NULL::SMALLINT AS error_code, COALESCE(k.is_interpolated, FALSE) AS is_interpolated
                             FROM public.device_kit k
                             JOIN public.device_sub s ON s.id = k.device_id
                             JOIN public.device d ON d.id = s.parent_id',
                            kit_status_col
                        );
                        DROP TABLE public.device_kit CASCADE;
                    END IF;

                    CREATE TABLE IF NOT EXISTS public.device_kit (
                        created_datetime TIMESTAMPTZ NOT NULL,
                        parent_device_id INTEGER NOT NULL,
                        parent_device_type VARCHAR(20) NOT NULL,
                        spl DOUBLE PRECISION,
                        voc DOUBLE PRECISION,
                        pressure DOUBLE PRECISION,
                        status SMALLINT NOT NULL DEFAULT 0,
                        error_code SMALLINT,
                        is_interpolated BOOLEAN NOT NULL DEFAULT FALSE,
                        CONSTRAINT device_kit_pkey PRIMARY KEY (created_datetime, parent_device_type, parent_device_id)
                    );
                    PERFORM create_hypertable('public.device_kit', 'created_datetime', chunk_time_interval => INTERVAL '1 month', if_not_exists => TRUE);
                    CREATE INDEX IF NOT EXISTS idx_device_kit_parent_time ON public.device_kit (parent_device_type, parent_device_id, created_datetime DESC);

                    IF has_legacy_kit THEN
                        INSERT INTO public.device_kit (
                            created_datetime, parent_device_id, parent_device_type,
                            spl, voc, pressure, status, error_code, is_interpolated
                        )
                        SELECT
                            created_datetime, parent_device_id, parent_device_type,
                            spl, voc, pressure, status, error_code, is_interpolated
                        FROM _legacy_kit_buf
                        ON CONFLICT DO NOTHING;
                        DROP TABLE _legacy_kit_buf;
                    END IF;

                    -- Upgrade legacy device_multigas (created by device.0001_initial with id/device_id FK)
                    SELECT EXISTS (
                        SELECT 1 FROM information_schema.columns
                        WHERE table_schema = 'public' AND table_name = 'device_multigas' AND column_name = 'device_id'
                    ) AND NOT EXISTS (
                        SELECT 1 FROM information_schema.columns
                        WHERE table_schema = 'public' AND table_name = 'device_multigas' AND column_name = 'parent_device_id'
                    ) INTO has_legacy_multigas;

                    IF has_legacy_multigas THEN
                        SELECT CASE
                            WHEN EXISTS (
                                SELECT 1 FROM information_schema.columns
                                WHERE table_schema = 'public' AND table_name = 'device_multigas' AND column_name = 'status'
                            ) THEN 'status'
                            ELSE 'status_flag'
                        END INTO mg_status_col;

                        DROP TABLE IF EXISTS pg_temp._legacy_multigas_buf;
                        EXECUTE format(
                            'CREATE TEMP TABLE _legacy_multigas_buf AS
                             SELECT m.created_datetime, d.device_id AS parent_device_id, d.device_type AS parent_device_type,
                                    m.nh3, m.voc, COALESCE(m.%I, 0)::SMALLINT AS status,
                                    NULL::SMALLINT AS error_code, COALESCE(m.is_interpolated, FALSE) AS is_interpolated
                             FROM public.device_multigas m
                             JOIN public.device_sub s ON s.id = m.device_id
                             JOIN public.device d ON d.id = s.parent_id',
                            mg_status_col
                        );
                        DROP TABLE public.device_multigas CASCADE;
                    END IF;

                    CREATE TABLE IF NOT EXISTS public.device_multigas (
                        created_datetime TIMESTAMPTZ NOT NULL,
                        parent_device_id INTEGER NOT NULL,
                        parent_device_type VARCHAR(20) NOT NULL,
                        nh3 DOUBLE PRECISION,
                        voc DOUBLE PRECISION,
                        status SMALLINT NOT NULL DEFAULT 0,
                        error_code SMALLINT,
                        is_interpolated BOOLEAN NOT NULL DEFAULT FALSE,
                        CONSTRAINT device_multigas_pkey PRIMARY KEY (created_datetime, parent_device_type, parent_device_id)
                    );
                    PERFORM create_hypertable('public.device_multigas', 'created_datetime', chunk_time_interval => INTERVAL '1 month', if_not_exists => TRUE);
                    CREATE INDEX IF NOT EXISTS idx_device_multigas_parent_time ON public.device_multigas (parent_device_type, parent_device_id, created_datetime DESC);

                    IF has_legacy_multigas THEN
                        INSERT INTO public.device_multigas (
                            created_datetime, parent_device_id, parent_device_type,
                            nh3, voc, status, error_code, is_interpolated
                        )
                        SELECT
                            created_datetime, parent_device_id, parent_device_type,
                            nh3, voc, status, error_code, is_interpolated
                        FROM _legacy_multigas_buf
                        ON CONFLICT DO NOTHING;
                        DROP TABLE _legacy_multigas_buf;
                    END IF;
                END
                $$;
                """
            ],
            reverse_sql=[
                """
                DROP TABLE IF EXISTS public.device_kit CASCADE;
                DROP TABLE IF EXISTS public.device_multigas CASCADE;
                """
            ],
        )
    ]
