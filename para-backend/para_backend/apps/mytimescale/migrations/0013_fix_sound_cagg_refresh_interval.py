from django.db import migrations


class Migration(migrations.Migration):
    atomic = False
    dependencies = [
        ("mytimescale", "0012_hypertables_air_rolling"),
    ]

    operations = [
        migrations.RunSQL(
            sql=[
                "SELECT remove_continuous_aggregate_policy('nighttime_leq_cagg', if_exists => TRUE);",
                """
                SELECT add_continuous_aggregate_policy(
                    'nighttime_leq_cagg',
                    start_offset => INTERVAL '5 days',
                    end_offset => INTERVAL '4 minutes',
                    schedule_interval => INTERVAL '1 hour',
                    initial_start => ((date_trunc('hour', now() AT TIME ZONE 'Asia/Tehran') + INTERVAL '1 hour 4 minutes') AT TIME ZONE 'Asia/Tehran'),
                    if_not_exists => TRUE
                );
                """,
                "SELECT remove_continuous_aggregate_policy('daytime_leq_cagg', if_exists => TRUE);",
                """
                SELECT add_continuous_aggregate_policy(
                    'daytime_leq_cagg',
                    start_offset => INTERVAL '5 days',
                    end_offset => INTERVAL '4 minutes',
                    schedule_interval => INTERVAL '1 hour',
                    initial_start => ((date_trunc('hour', now() AT TIME ZONE 'Asia/Tehran') + INTERVAL '1 hour 4 minutes') AT TIME ZONE 'Asia/Tehran'),
                    if_not_exists => TRUE
                );
                """,
            ],
            reverse_sql=migrations.RunSQL.noop,
        )
    ]
