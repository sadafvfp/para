from django.db import migrations


class Migration(migrations.Migration):
    atomic = False
    dependencies = [
        ("mytimescale", "0008_cagg_sound"),
    ]

    operations = [
        migrations.RunSQL(
            sql=[
                # --------------------------------------------------------------
                # Hourly Air AQI CAGGs (refresh every hour at :00:01+03:30)
                # --------------------------------------------------------------
                """
                SELECT add_continuous_aggregate_policy(
                    'hourly_sapa',
                    start_offset => INTERVAL '5 days',
                    end_offset => INTERVAL '1 second',
                    schedule_interval => INTERVAL '1 hour',
                    initial_start => ((date_trunc('hour', now() AT TIME ZONE 'Asia/Tehran') + INTERVAL '1 hour 1 second') AT TIME ZONE 'Asia/Tehran'),
                    if_not_exists => TRUE
                );
                """,
                """
                SELECT add_continuous_aggregate_policy(
                    'hourly_sata',
                    start_offset => INTERVAL '5 days',
                    end_offset => INTERVAL '1 second',
                    schedule_interval => INTERVAL '1 hour',
                    initial_start => ((date_trunc('hour', now() AT TIME ZONE 'Asia/Tehran') + INTERVAL '1 hour 1 second') AT TIME ZONE 'Asia/Tehran'),
                    if_not_exists => TRUE
                );
                """,
                """
                SELECT add_continuous_aggregate_policy(
                    'hourly_ospm',
                    start_offset => INTERVAL '5 days',
                    end_offset => INTERVAL '1 second',
                    schedule_interval => INTERVAL '1 hour',
                    initial_start => ((date_trunc('hour', now() AT TIME ZONE 'Asia/Tehran') + INTERVAL '1 hour 1 second') AT TIME ZONE 'Asia/Tehran'),
                    if_not_exists => TRUE
                );
                """,
                """
                SELECT add_continuous_aggregate_policy(
                    'hourly_esps',
                    start_offset => INTERVAL '5 days',
                    end_offset => INTERVAL '1 second',
                    schedule_interval => INTERVAL '1 hour',
                    initial_start => ((date_trunc('hour', now() AT TIME ZONE 'Asia/Tehran') + INTERVAL '1 hour 1 second') AT TIME ZONE 'Asia/Tehran'),
                    if_not_exists => TRUE
                );
                """,
                # --------------------------------------------------------------
                # Daily Particle CAGGs (10:00->10:00 AQI day; runs daily at 10:04+03:30)
                # Note: daily_sapa, daily_sata, and daily_aqi are live SQL views
                # over hourly_sapa/hourly_sata/daily_ospm/daily_esps.
                # --------------------------------------------------------------
                """
                SELECT add_continuous_aggregate_policy(
                    'daily_ospm',
                    start_offset => INTERVAL '5 days',
                    end_offset => INTERVAL '4 minutes',
                    schedule_interval => INTERVAL '1 day',
                    initial_start => ((date_trunc('day', now() AT TIME ZONE 'Asia/Tehran') + INTERVAL '1 day 10 hours 4 minutes') AT TIME ZONE 'Asia/Tehran'),
                    if_not_exists => TRUE
                );
                """,
                """
                SELECT add_continuous_aggregate_policy(
                    'daily_esps',
                    start_offset => INTERVAL '5 days',
                    end_offset => INTERVAL '4 minutes',
                    schedule_interval => INTERVAL '1 day',
                    initial_start => ((date_trunc('day', now() AT TIME ZONE 'Asia/Tehran') + INTERVAL '1 day 10 hours 4 minutes') AT TIME ZONE 'Asia/Tehran'),
                    if_not_exists => TRUE
                );
                """,
                # --------------------------------------------------------------
                # Calendar-Day Temperature & Humidity CAGGs (00:00+03:30)
                # --------------------------------------------------------------
                """
                SELECT add_continuous_aggregate_policy(
                    'hourly_ospm_temp',
                    start_offset => INTERVAL '5 days',
                    end_offset => INTERVAL '1 second',
                    schedule_interval => INTERVAL '1 hour',
                    initial_start => ((date_trunc('hour', now() AT TIME ZONE 'Asia/Tehran') + INTERVAL '1 hour 1 second') AT TIME ZONE 'Asia/Tehran'),
                    if_not_exists => TRUE
                );
                """,
                """
                SELECT add_continuous_aggregate_policy(
                    'hourly_sapa_temp',
                    start_offset => INTERVAL '5 days',
                    end_offset => INTERVAL '1 second',
                    schedule_interval => INTERVAL '1 hour',
                    initial_start => ((date_trunc('hour', now() AT TIME ZONE 'Asia/Tehran') + INTERVAL '1 hour 1 second') AT TIME ZONE 'Asia/Tehran'),
                    if_not_exists => TRUE
                );
                """,
                """
                SELECT add_continuous_aggregate_policy(
                    'hourly_esps_temp',
                    start_offset => INTERVAL '5 days',
                    end_offset => INTERVAL '1 second',
                    schedule_interval => INTERVAL '1 hour',
                    initial_start => ((date_trunc('hour', now() AT TIME ZONE 'Asia/Tehran') + INTERVAL '1 hour 1 second') AT TIME ZONE 'Asia/Tehran'),
                    if_not_exists => TRUE
                );
                """,
                """
                SELECT add_continuous_aggregate_policy(
                    'hourly_sata_temp',
                    start_offset => INTERVAL '5 days',
                    end_offset => INTERVAL '1 second',
                    schedule_interval => INTERVAL '1 hour',
                    initial_start => ((date_trunc('hour', now() AT TIME ZONE 'Asia/Tehran') + INTERVAL '1 hour 1 second') AT TIME ZONE 'Asia/Tehran'),
                    if_not_exists => TRUE
                );
                """,
                """
                SELECT add_continuous_aggregate_policy(
                    'daily_ospm_temp',
                    start_offset => INTERVAL '5 days',
                    end_offset => INTERVAL '4 minutes',
                    schedule_interval => INTERVAL '1 day',
                    initial_start => ((date_trunc('day', now() AT TIME ZONE 'Asia/Tehran') + INTERVAL '1 day 4 minutes') AT TIME ZONE 'Asia/Tehran'),
                    if_not_exists => TRUE
                );
                """,
                """
                SELECT add_continuous_aggregate_policy(
                    'daily_sapa_temp',
                    start_offset => INTERVAL '5 days',
                    end_offset => INTERVAL '4 minutes',
                    schedule_interval => INTERVAL '1 day',
                    initial_start => ((date_trunc('day', now() AT TIME ZONE 'Asia/Tehran') + INTERVAL '1 day 4 minutes') AT TIME ZONE 'Asia/Tehran'),
                    if_not_exists => TRUE
                );
                """,
                """
                SELECT add_continuous_aggregate_policy(
                    'daily_esps_temp',
                    start_offset => INTERVAL '5 days',
                    end_offset => INTERVAL '4 minutes',
                    schedule_interval => INTERVAL '1 day',
                    initial_start => ((date_trunc('day', now() AT TIME ZONE 'Asia/Tehran') + INTERVAL '1 day 4 minutes') AT TIME ZONE 'Asia/Tehran'),
                    if_not_exists => TRUE
                );
                """,
                """
                SELECT add_continuous_aggregate_policy(
                    'daily_sata_temp',
                    start_offset => INTERVAL '5 days',
                    end_offset => INTERVAL '4 minutes',
                    schedule_interval => INTERVAL '1 day',
                    initial_start => ((date_trunc('day', now() AT TIME ZONE 'Asia/Tehran') + INTERVAL '1 day 4 minutes') AT TIME ZONE 'Asia/Tehran'),
                    if_not_exists => TRUE
                );
                """,
            ],
            reverse_sql=[
                "SELECT remove_continuous_aggregate_policy('daily_sata_temp', if_exists => TRUE);",
                "SELECT remove_continuous_aggregate_policy('daily_esps_temp', if_exists => TRUE);",
                "SELECT remove_continuous_aggregate_policy('daily_sapa_temp', if_exists => TRUE);",
                "SELECT remove_continuous_aggregate_policy('daily_ospm_temp', if_exists => TRUE);",
                "SELECT remove_continuous_aggregate_policy('hourly_sata_temp', if_exists => TRUE);",
                "SELECT remove_continuous_aggregate_policy('hourly_esps_temp', if_exists => TRUE);",
                "SELECT remove_continuous_aggregate_policy('hourly_sapa_temp', if_exists => TRUE);",
                "SELECT remove_continuous_aggregate_policy('hourly_ospm_temp', if_exists => TRUE);",
                "SELECT remove_continuous_aggregate_policy('daily_esps', if_exists => TRUE);",
                "SELECT remove_continuous_aggregate_policy('daily_ospm', if_exists => TRUE);",
                "SELECT remove_continuous_aggregate_policy('hourly_esps', if_exists => TRUE);",
                "SELECT remove_continuous_aggregate_policy('hourly_ospm', if_exists => TRUE);",
                "SELECT remove_continuous_aggregate_policy('hourly_sata', if_exists => TRUE);",
                "SELECT remove_continuous_aggregate_policy('hourly_sapa', if_exists => TRUE);",
            ],
        )
    ]
