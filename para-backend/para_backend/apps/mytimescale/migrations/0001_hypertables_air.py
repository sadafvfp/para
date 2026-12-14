from django.db import migrations, models


class Migration(migrations.Migration):

    initial = True

    dependencies = []
    operations = [
        migrations.RunSQL(
            sql=["""
                        CREATE EXTENSION IF NOT EXISTS timescaledb;

                        CREATE TABLE public.device_ospm (
						created_datetime timestamptz NOT NULL,
						device_id int4,
                        pm10 DOUBLE PRECISION,
                        pm25 DOUBLE PRECISION,
                        temperature DOUBLE PRECISION,
                        humidity DOUBLE PRECISION,
                        status smallint,
                        CONSTRAINT device_ospm_pkey PRIMARY KEY (created_datetime,device_id));
                        SELECT create_hypertable('device_ospm','created_datetime');


                        SELECT set_chunk_time_interval('device_ospm', INTERVAL '6 months');


                        CREATE TABLE public.device_sapa (
                        created_datetime timestamptz NOT NULL,
                        device_id int4,
                        pm10 DOUBLE PRECISION,
                        pm25 DOUBLE PRECISION,
                        so2 DOUBLE PRECISION,
                        no2 DOUBLE PRECISION,
                        o3 DOUBLE PRECISION,
                        co DOUBLE PRECISION,
                        temperature DOUBLE PRECISION,
                        humidity DOUBLE PRECISION,
                        status smallint,
                        CONSTRAINT device_sapa_pkey PRIMARY KEY (created_datetime,device_id));
                        SELECT create_hypertable('device_sapa','created_datetime');


                        SELECT set_chunk_time_interval('device_sapa', INTERVAL '6 months');

                        CREATE TABLE public.device_esps (
                        created_datetime timestamptz NOT NULL,
                        device_id int4,
                        pm10 DOUBLE PRECISION,
                        pm25 DOUBLE PRECISION,
                        temperature DOUBLE PRECISION,
                        humidity DOUBLE PRECISION,
                        status smallint,
                        CONSTRAINT device_esps_pkey PRIMARY KEY (created_datetime,device_id));
                        SELECT create_hypertable('device_esps','created_datetime');


                        SELECT set_chunk_time_interval('device_esps', INTERVAL '6 months');

                        CREATE TABLE public.device_sata (
                        created_datetime timestamptz NOT NULL,
                        device_id int4,
                        pm10 DOUBLE PRECISION,
                        pm25 DOUBLE PRECISION,
                        so2 DOUBLE PRECISION,
                        no2 DOUBLE PRECISION,
                        o3 DOUBLE PRECISION,
                        co DOUBLE PRECISION,
                        temperature DOUBLE PRECISION,
                        humidity DOUBLE PRECISION,
                        voc DOUBLE PRECISION,
                        pressure DOUBLE PRECISION,
                        spl DOUBLE PRECISION,
                        wind_direction DOUBLE PRECISION,
                        wind_speed DOUBLE PRECISION,
                        status smallint,
                        CONSTRAINT device_sata_pkey PRIMARY KEY (created_datetime,device_id));
                        SELECT create_hypertable('device_sata','created_datetime');


                        SELECT set_chunk_time_interval('device_sata', INTERVAL '6 months');


                        CREATE TABLE public.device_sata2 (
                        created_datetime timestamptz NOT NULL,
                        device_id int4,
                        solar_radiation DOUBLE PRECISION,
                        temperature DOUBLE PRECISION,
                        humidity DOUBLE PRECISION,
                        rain DOUBLE PRECISION,
                        snow DOUBLE PRECISION,
                        evaporation DOUBLE PRECISION,
                        soil_temperature DOUBLE PRECISION,
                        soil_moisture DOUBLE PRECISION,
                        wind_direction DOUBLE PRECISION,
                        wind_speed DOUBLE PRECISION,
                        status smallint,
                        CONSTRAINT device_sata2_pkey PRIMARY KEY (created_datetime,device_id));
                        SELECT create_hypertable('device_sata2','created_datetime');


                        SELECT set_chunk_time_interval('device_sata2', INTERVAL '6 months');

                        CREATE TABLE public.device_ospm12 (
                        created_datetime timestamptz NOT NULL,
                        device_id int4,
                        pm10 DOUBLE PRECISION,
                        pm25 DOUBLE PRECISION,
                        CONSTRAINT device_ospm12_pkey PRIMARY KEY (created_datetime,device_id));
                        SELECT create_hypertable('device_ospm12','created_datetime');


                        SELECT set_chunk_time_interval('device_ospm12', INTERVAL '6 months');


                        CREATE TABLE public.device_sapa12 (
                        created_datetime timestamptz NOT NULL,
                        device_id int4,
                        pm10 DOUBLE PRECISION,
                        pm25 DOUBLE PRECISION,
                        so2 DOUBLE PRECISION,
                        no2 DOUBLE PRECISION,
                        o3 DOUBLE PRECISION,
                        co DOUBLE PRECISION,
                        CONSTRAINT device_sapa12_pkey PRIMARY KEY (created_datetime,device_id));
                        SELECT create_hypertable('device_sapa12','created_datetime');


                        SELECT set_chunk_time_interval('device_sapa12', INTERVAL '6 months');

                        CREATE TABLE public.device_esps12 (
                        created_datetime timestamptz NOT NULL,
                        device_id int4,
                        pm10 DOUBLE PRECISION,
                        pm25 DOUBLE PRECISION,
                        CONSTRAINT device_esps12_pkey PRIMARY KEY (created_datetime,device_id));
                        SELECT create_hypertable('device_esps12','created_datetime');


                        SELECT set_chunk_time_interval('device_esps12', INTERVAL '6 months');


                        CREATE TABLE public.device_ospm24 (
                        created_datetime timestamptz NOT NULL,
                        device_id int4,
                        pm10 DOUBLE PRECISION,
                        pm25 DOUBLE PRECISION,
                        CONSTRAINT device_ospm24_pkey PRIMARY KEY (created_datetime,device_id));
                        SELECT create_hypertable('device_ospm24','created_datetime');


                        SELECT set_chunk_time_interval('device_ospm24', INTERVAL '6 months');


                        CREATE TABLE public.device_sapa24 (
                        created_datetime timestamptz NOT NULL,
                        device_id int4,
                        pm10 DOUBLE PRECISION,
                        pm25 DOUBLE PRECISION,
                        so2 DOUBLE PRECISION,
                        no2 DOUBLE PRECISION,
                        o3 DOUBLE PRECISION,
                        co DOUBLE PRECISION,
                        CONSTRAINT device_sapa24_pkey PRIMARY KEY (created_datetime,device_id));
                        SELECT create_hypertable('device_sapa24','created_datetime');


                        SELECT set_chunk_time_interval('device_sapa24', INTERVAL '6 months');

                        CREATE TABLE public.device_esps24 (
                        created_datetime timestamptz NOT NULL,
                        device_id int4,
                        pm10 DOUBLE PRECISION,
                        pm25 DOUBLE PRECISION,
                        CONSTRAINT device_esps24_pkey PRIMARY KEY (created_datetime,device_id));
                        SELECT create_hypertable('device_esps24','created_datetime');


                        SELECT set_chunk_time_interval('device_esps24', INTERVAL '6 months');






            """],
            reverse_sql=["  DROP TABLE public.device_sapa;\
                            DROP TABLE public.device_ospm;\
                            DROP TABLE public.device_esps;\
                            DROP TABLE public.device_sata;\
                            DROP TABLE public.device_sata2;\
                            DROP TABLE public.device_sapa12;\
                            DROP TABLE public.device_ospm12;\
                            DROP TABLE public.device_esps12;\
                            DROP TABLE public.device_sapa24;\
                            DROP TABLE public.device_ospm24;\
                            DROP TABLE public.device_esps24;\
                           "],
        )
    ]
