from django.db import migrations


class Migration(migrations.Migration):
    atomic = False
    dependencies = [
        ("mytimescale", "0007_cagg"),
    ]

    operations = [
        migrations.RunSQL(
            sql=[
                """
                ALTER TABLE public.device_ospm SET (
                    timescaledb.compress,
                    timescaledb.compress_segmentby = 'device_id',
                    timescaledb.compress_orderby = 'created_datetime DESC'
                );
                SELECT add_compression_policy('public.device_ospm', INTERVAL '3 months', if_not_exists => TRUE);

                ALTER TABLE public.device_sapa SET (
                    timescaledb.compress,
                    timescaledb.compress_segmentby = 'device_id',
                    timescaledb.compress_orderby = 'created_datetime DESC'
                );
                SELECT add_compression_policy('public.device_sapa', INTERVAL '3 months', if_not_exists => TRUE);

                ALTER TABLE public.device_esps SET (
                    timescaledb.compress,
                    timescaledb.compress_segmentby = 'device_id',
                    timescaledb.compress_orderby = 'created_datetime DESC'
                );
                SELECT add_compression_policy('public.device_esps', INTERVAL '3 months', if_not_exists => TRUE);

                ALTER TABLE public.device_sata SET (
                    timescaledb.compress,
                    timescaledb.compress_segmentby = 'device_id',
                    timescaledb.compress_orderby = 'created_datetime DESC'
                );
                SELECT add_compression_policy('public.device_sata', INTERVAL '3 months', if_not_exists => TRUE);

                ALTER TABLE public.device_sata2 SET (
                    timescaledb.compress,
                    timescaledb.compress_segmentby = 'device_id',
                    timescaledb.compress_orderby = 'created_datetime DESC'
                );
                SELECT add_compression_policy('public.device_sata2', INTERVAL '3 months', if_not_exists => TRUE);

                ALTER TABLE public.device_ospl SET (
                    timescaledb.compress,
                    timescaledb.compress_segmentby = 'device_id',
                    timescaledb.compress_orderby = 'created_datetime DESC'
                );
                SELECT add_compression_policy('public.device_ospl', INTERVAL '3 months', if_not_exists => TRUE);

                ALTER TABLE public.device_osplc1 SET (
                    timescaledb.compress,
                    timescaledb.compress_segmentby = 'device_id',
                    timescaledb.compress_orderby = 'created_datetime DESC'
                );
                SELECT add_compression_policy('public.device_osplc1', INTERVAL '3 months', if_not_exists => TRUE);

                ALTER TABLE public.device_opsga SET (
                    timescaledb.compress,
                    timescaledb.compress_segmentby = 'device_id',
                    timescaledb.compress_orderby = 'created_datetime DESC'
                );
                SELECT add_compression_policy('public.device_opsga', INTERVAL '3 months', if_not_exists => TRUE);

                ALTER TABLE public.device_phmeter SET (
                    timescaledb.compress,
                    timescaledb.compress_segmentby = 'device_id',
                    timescaledb.compress_orderby = 'created_datetime DESC'
                );
                SELECT add_compression_policy('public.device_phmeter', INTERVAL '3 months', if_not_exists => TRUE);

                ALTER TABLE public.device_kit SET (
                    timescaledb.compress,
                    timescaledb.compress_segmentby = 'parent_device_type, parent_device_id',
                    timescaledb.compress_orderby = 'created_datetime DESC'
                );
                SELECT add_compression_policy('public.device_kit', INTERVAL '3 months', if_not_exists => TRUE);

                ALTER TABLE public.device_multigas SET (
                    timescaledb.compress,
                    timescaledb.compress_segmentby = 'parent_device_type, parent_device_id',
                    timescaledb.compress_orderby = 'created_datetime DESC'
                );
                SELECT add_compression_policy('public.device_multigas', INTERVAL '3 months', if_not_exists => TRUE);
                """
            ],
            reverse_sql=[
                """
                SELECT remove_compression_policy('public.device_ospm', if_exists => TRUE);
                SELECT remove_compression_policy('public.device_sapa', if_exists => TRUE);
                SELECT remove_compression_policy('public.device_esps', if_exists => TRUE);
                SELECT remove_compression_policy('public.device_sata', if_exists => TRUE);
                SELECT remove_compression_policy('public.device_sata2', if_exists => TRUE);
                SELECT remove_compression_policy('public.device_ospl', if_exists => TRUE);
                SELECT remove_compression_policy('public.device_osplc1', if_exists => TRUE);
                SELECT remove_compression_policy('public.device_opsga', if_exists => TRUE);
                SELECT remove_compression_policy('public.device_phmeter', if_exists => TRUE);
                SELECT remove_compression_policy('public.device_kit', if_exists => TRUE);
                SELECT remove_compression_policy('public.device_multigas', if_exists => TRUE);
                """
            ],
        )
    ]
