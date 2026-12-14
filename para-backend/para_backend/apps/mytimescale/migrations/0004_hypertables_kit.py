from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("mytimescale", "0003_hypertables_stack"),
    ]
    operations = [
        migrations.RunSQL(
            sql=["""
                        CREATE TABLE public.device_kit (
						created_datetime timestamptz NOT NULL,
						device_id int4,
                        spl DOUBLE PRECISION,
                        voc DOUBLE PRECISION,
                        pressure DOUBLE PRECISION,
                        status smallint,
                        CONSTRAINT device_kit_pkey PRIMARY KEY (created_datetime,device_id));
                        SELECT create_hypertable('device_kit','created_datetime');

                        SELECT set_chunk_time_interval('device_kit', INTERVAL '6 months');

                        CREATE TABLE public.device_multigas (
                        created_datetime timestamptz NOT NULL,
                        device_id int4,
                        spl DOUBLE PRECISION,
                        voc DOUBLE PRECISION,
                        pressure DOUBLE PRECISION,
                        status smallint,
                        CONSTRAINT device_multigas_pkey PRIMARY KEY (created_datetime,device_id));
                        SELECT create_hypertable('device_multigas','created_datetime');

                        SELECT set_chunk_time_interval('device_multigas', INTERVAL '6 months');




            """],
            reverse_sql=["  DROP TABLE public.device_kit;\
                            DROP TABLE public.device_multigas;\
                           "],
        )
    ]
