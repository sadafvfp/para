from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("mytimescale", "0004_hypertables_kit"),
    ]
    operations = [
        migrations.RunSQL(
            sql=["""
                        CREATE TABLE public.device_phmeter (
						created_datetime timestamptz NOT NULL,
						device_id int4,
                        ph DOUBLE PRECISION,
                        ph_min DOUBLE PRECISION,
                        ph_max DOUBLE PRECISION,
                        ph_avg DOUBLE PRECISION,
                        temperature_avg DOUBLE PRECISION,
                        temperature_min DOUBLE PRECISION,
                        temperature_max DOUBLE PRECISION,
                        status smallint,
                        error_code smallint,
                        CONSTRAINT device_phmeter_pkey PRIMARY KEY (created_datetime,device_id));
                        SELECT create_hypertable('device_phmeter','created_datetime');

                        SELECT set_chunk_time_interval('device_phmeter', INTERVAL '6 months');

            """],
            reverse_sql=["  DROP TABLE public.device_phmeter;"],
        )
    ]
