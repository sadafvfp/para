from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("core", "0009_refresh_air"),
    ]
    operations = [
        migrations.RunSQL(
            sql=["""
                        select add_continuous_aggregate_policy('hourly_ospl',
                        start_offset => INTERVAL '5 day',
                        end_offset => INTERVAL '1 second',
                        schedule_interval => INTERVAL '1 hour',
                        initial_start => '2000-01-01 00:00:01+03:30');

                        select add_continuous_aggregate_policy('nighttime_leq',
                        start_offset => INTERVAL '5 days',
                        end_offset => INTERVAL '4 minutes',
                        schedule_interval => INTERVAL '1 day',
                        initial_start => '2000-01-01 11:04:00+03:30');

                        select add_continuous_aggregate_policy('daytime_leq',
                        start_offset => INTERVAL '5 days',
                        end_offset => INTERVAL '4 minutes',
                        schedule_interval => INTERVAL '1 day',
                        initial_start => '2000-01-01 11:04:00+03:30');
                """],
            reverse_sql=[" SELECT remove_continuous_aggregate_policy('hourly_ospl');\
                  SELECT remove_continuous_aggregate_policy('nighttime_leq');\
                  SELECT remove_continuous_aggregate_policy('daytime_leq');\
                "],
        )
    ]
