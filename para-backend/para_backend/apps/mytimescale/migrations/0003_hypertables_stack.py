from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("mytimescale", "0002_hypertables_sound"),
    ]
    operations = [
        migrations.RunSQL(
            sql=["""
                        CREATE TABLE public.device_opsga (
						created_datetime timestamptz NOT NULL,
						device_id int4,
                        no2 DOUBLE PRECISION,
                        so2 DOUBLE PRECISION,
                        no DOUBLE PRECISION,
                        co DOUBLE PRECISION,
                        o2 DOUBLE PRECISION,
                        h2s DOUBLE PRECISION,
                        dust DOUBLE PRECISION,
                        flow DOUBLE PRECISION,
                        temperature DOUBLE PRECISION,
                        amb DOUBLE PRECISION,
                        status smallint,
                        CONSTRAINT device_opsga_pkey PRIMARY KEY (created_datetime,device_id));
                        SELECT create_hypertable('device_opsga','created_datetime');

                        SELECT set_chunk_time_interval('device_opsga', INTERVAL '6 months');




            """],
            reverse_sql=["DROP TABLE public.device_opsga;"],
        )
    ]
