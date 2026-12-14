from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("mytimescale", "0001_hypertables_air"),
    ]
    operations = [
        migrations.RunSQL(
            sql=["""
                        CREATE TABLE public.device_ospl (
						created_datetime timestamptz NOT NULL,
						device_id int4,
                        spl DOUBLE PRECISION,
                        spl_min DOUBLE PRECISION,
                        spl_max DOUBLE PRECISION,
                        leq DOUBLE PRECISION,
                        pressure DOUBLE PRECISION,
                        temperature DOUBLE PRECISION,
                        humidity DOUBLE PRECISION,
                        status smallint,
                        CONSTRAINT device_ospl_pkey PRIMARY KEY (created_datetime,device_id));
                        SELECT create_hypertable('device_ospl','created_datetime');

                        SELECT set_chunk_time_interval('device_ospl', INTERVAL '6 months');


                        CREATE TABLE public.device_osplc1 (
                        created_datetime timestamptz NOT NULL,
                        device_id int4,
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
                        lleq_8h DOUBLE PRECISION,
                        current DOUBLE PRECISION,
                        fleq_24h DOUBLE PRECISION,
                        rleq_24h DOUBLE PRECISION,
                        voltage DOUBLE PRECISION,
                        daily_index DOUBLE PRECISION,
                        night_index DOUBLE PRECISION,
                        online_index DOUBLE PRECISION,
                        pressure DOUBLE PRECISION,
                        lzs_min DOUBLE PRECISION,
                        lzs_max DOUBLE PRECISION
                        status SMALLINT,
                        CONSTRAINT device_osplc1_pkey PRIMARY KEY (created_datetime,device_id));
                        SELECT create_hypertable('device_osplc1','created_datetime');


                        SELECT set_chunk_time_interval('device_osplc1', INTERVAL '6 months');


            """],
            reverse_sql=["  DROP TABLE public.device_osplc1;\
                            DROP TABLE public.device_ospl;\
                           "],
        )
    ]
