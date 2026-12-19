from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("core", "0002_cagg_air"),
    ]
    operations = [
        migrations.RunSQL(
            sql=["""
                        select add_continuous_aggregate_policy('hourly_sapa',
                        start_offset => INTERVAL '5 day',
                        end_offset => INTERVAL '1 second',
                        schedule_interval => INTERVAL '1 hour',
                        initial_start => '2000-01-01 00:00:01+03:30');

                        select add_continuous_aggregate_policy('hourly_ospm',
                        start_offset => INTERVAL '5 day',
                        end_offset => INTERVAL '1 second',
                        schedule_interval => INTERVAL '1 hour',
                        initial_start => '2000-01-01 00:00:01+03:30');

                        select add_continuous_aggregate_policy('hourly_esps',
                        start_offset => INTERVAL '5 day',
                        end_offset => INTERVAL '1 second',
                        schedule_interval => INTERVAL '1 hour',
                        initial_start => '2000-01-01 00:00:01+03:30');


                        select add_continuous_aggregate_policy('eight_hour_sapa',
                        start_offset => INTERVAL '5 days',
                        end_offset => INTERVAL '2 minutes',
                        schedule_interval => INTERVAL '8 hours',
                        initial_start => '2000-01-01 10:02:00+03:30');

                        select add_continuous_aggregate_policy('daily_sapa',
                        start_offset => INTERVAL '5 days',
                        end_offset => INTERVAL '4 minutes',
                        schedule_interval => INTERVAL '1 day',
                        initial_start => '2000-01-01 11:04:00+03:30');

                        select add_continuous_aggregate_policy('daily_ospm',
                        start_offset => INTERVAL '5 days',
                        end_offset => INTERVAL '4 minutes',
                        schedule_interval => INTERVAL '1 day',
                        initial_start => '2000-01-01 11:04:00+03:30');

                        select add_continuous_aggregate_policy('daily_esps',
                        start_offset => INTERVAL '5 days',
                        end_offset => INTERVAL '4 minutes',
                        schedule_interval => INTERVAL '1 day',
                        initial_start => '2000-01-01 11:04:00+03:30');




                """],
            reverse_sql=[
                "SELECT remove_continuous_aggregate_policy('daily__sapa');\
                 SELECT remove_continuous_aggregate_policy('daily_ospm');\
                 SELECT remove_continuous_aggregate_policy('daily_esps');\
                 SELECT remove_continuous_aggregate_policy('eight_hour_sapa');\
                 SELECT remove_continuous_aggregate_policy('daily_ospm');\
                 SELECT remove_continuous_aggregate_policy('daily_esps');\
                 SELECT remove_continuous_aggregate_policy('eight_hour_sapa');"
            ],
        )
    ]
