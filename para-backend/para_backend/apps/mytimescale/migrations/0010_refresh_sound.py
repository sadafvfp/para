from django.db import migrations


class Migration(migrations.Migration):
    atomic = False
    dependencies = [
        ("mytimescale", "0009_refresh_air"),
    ]

    operations = [
        migrations.RunSQL(
            sql=[
                # 1. 30-min online index refreshes every 30 min (:00:01 / :30:01)
                """
                SELECT add_continuous_aggregate_policy(
                    'thirty_min_ospl',
                    start_offset => INTERVAL '5 days',
                    end_offset => INTERVAL '1 second',
                    schedule_interval => INTERVAL '30 minutes',
                    initial_start => ((date_trunc('hour', now() AT TIME ZONE 'Asia/Tehran') + INTERVAL '1 hour 1 second') AT TIME ZONE 'Asia/Tehran'),
                    if_not_exists => TRUE
                );
                """,
                # 2. Hierarchical 1-hour CAGG refreshes at :02:00 (after thirty_min_ospl)
                """
                SELECT add_continuous_aggregate_policy(
                    'hourly_ospl',
                    start_offset => INTERVAL '5 days',
                    end_offset => INTERVAL '2 minutes',
                    schedule_interval => INTERVAL '1 hour',
                    initial_start => ((date_trunc('hour', now() AT TIME ZONE 'Asia/Tehran') + INTERVAL '1 hour 2 minutes') AT TIME ZONE 'Asia/Tehran'),
                    if_not_exists => TRUE
                );
                """,
                # 3. Nighttime (07:00 origin) & daytime (22:00 origin) CAGGs refresh
                #    hourly at :04:00 so nighttime materializes right at 07:04 AM,
                #    daytime + daily_leq Ldn materialize right at 22:04 PM, and late
                #    historical batches are picked up within an hour.
                """
                SELECT add_continuous_aggregate_policy(
                    'nighttime_leq_cagg',
                    start_offset => INTERVAL '5 days',
                    end_offset => INTERVAL '4 minutes',
                    schedule_interval => INTERVAL '5 hours',
                    initial_start => ((date_trunc('hour', now() AT TIME ZONE 'Asia/Tehran') + INTERVAL '1 hour 4 minutes') AT TIME ZONE 'Asia/Tehran'),
                    if_not_exists => TRUE
                );
                """,
                """
                SELECT add_continuous_aggregate_policy(
                    'daytime_leq_cagg',
                    start_offset => INTERVAL '5 days',
                    end_offset => INTERVAL '4 minutes',
                    schedule_interval => INTERVAL '5 hours',
                    initial_start => ((date_trunc('hour', now() AT TIME ZONE 'Asia/Tehran') + INTERVAL '1 hour 4 minutes') AT TIME ZONE 'Asia/Tehran'),
                    if_not_exists => TRUE
                );
                """,
            ],
            reverse_sql=[
                "SELECT remove_continuous_aggregate_policy('daytime_leq_cagg', if_exists => TRUE);",
                "SELECT remove_continuous_aggregate_policy('nighttime_leq_cagg', if_exists => TRUE);",
                "SELECT remove_continuous_aggregate_policy('hourly_ospl', if_exists => TRUE);",
                "SELECT remove_continuous_aggregate_policy('thirty_min_ospl', if_exists => TRUE);",
            ],
        )
    ]
