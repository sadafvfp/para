from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("mytimescale", "0005_hypertables_water"),
    ]
    operations = [
        migrations.RunSQL(
            sql=["""
                        CREATE TABLE public.device_aqms12 (
						created_datetime timestamptz NOT NULL,
						device_id int4,
                        pm10_aqi DOUBLE PRECISION,
                        pm25_aqi DOUBLE PRECISION,
                        so2_aqi DOUBLE PRECISION,
                        no2_aqi DOUBLE PRECISION,
                        o3_aqi DOUBLE PRECISION,
                        co_aqi DOUBLE PRECISION,
                        aqi DOUBLE PRECISION,
                        pollutant DOUBLE PRECISION,
                        CONSTRAINT device_aqms12_pkey PRIMARY KEY (created_datetime,device_id));
                        SELECT create_hypertable('device_aqms12','created_datetime');


                        SELECT set_chunk_time_interval('device_aqms12', INTERVAL '6 months');


                        CREATE TABLE public.device_aqms24 (
                        created_datetime timestamptz NOT NULL,
                        device_id int4,
                        pm10_aqi DOUBLE PRECISION,
                        pm25_aqi DOUBLE PRECISION,
                        so2_aqi DOUBLE PRECISION,
                        no2_aqi DOUBLE PRECISION,
                        o3_aqi DOUBLE PRECISION,
                        co_aqi DOUBLE PRECISION,
                        aqi DOUBLE PRECISION,
                        pollutant DOUBLE PRECISION,
                        CONSTRAINT device_aqms24_pkey PRIMARY KEY (created_datetime,device_id));
                        SELECT create_hypertable('device_aqms24','created_datetime');

                        SELECT set_chunk_time_interval('device_aqms24', INTERVAL '6 months');

            """],
            reverse_sql=["  DROP TABLE public.device_aqms12;\
                            DROP TABLE public.device_aqms24;\
                           "],
        )
    ]
