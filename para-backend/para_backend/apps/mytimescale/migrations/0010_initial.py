"""




SELECT timescaledb_experimental.time_bucket_ng('08:00:00'::interval, hourly_average_sapa.hour, '2000-01-01 10:00:00'::timestamp without time zone) AS hourr,
    device_id,
    sum(pm10_avg) as pm10_sum,
    count(pm10_avg) as pm10_count,
    sum(pm25_avg) as pm25_sum,
    count(pm25_avg) as pm25_count,
    avg(co_avg) AS co_avg,
    max (no2_avg) as no2_max,
    max(so2_avg) as so2_max,
    sum(so2_avg) as so2_sum,
    count(so2_avg) as so2_count,
    avg(o3_avg) AS o3_avg,
    max(o3_avg) AS o3_max
FROM hourly_sapa
GROUP BY (timescaledb_experimental.time_bucket_ng('08:00:00'::interval, hourly_average_sapa.hour, '2000-01-01 10:00:00'::timestamp without time zone)), hourly_average_sapa.device_id;







 SELECT timescaledb_experimental.time_bucket_ng('24:00:00'::interval, eight_hour_average_sapa.hourr, '2000-01-01 10:00:00'::timestamp without time zone) AS day,
    eight_hour_average_sapa.device_id,
    sum(eight_hour_average_sapa.pm10_sum)/sum(eight_hour_average_sapa.pm10_count) as pm10_avg,
    sum(eight_hour_average_sapa.pm25_sum)/sum(eight_hour_average_sapa.pm25_count) as pm25_avg,
    max(eight_hour_average_sapa.co_8_avg) AS co_max,
    max(eight_hour_average_sapa.no2_max) AS no2_max,
    max(eight_hour_average_sapa.so2_max) AS so2_max,
    sum(eight_hour_average_sapa.so2_sum)/sum(eight_hour_average_sapa.so2_count) as so2_avg,
    max(eight_hour_average_sapa.o3_avg) AS o3_max_8,
    max(eight_hour_average_sapa.o3_max) AS o3_max_1,





    max(eight_hour_average_sapa.o3_8_hour) AS o3_max
   FROM eight_hour_average_sapa
  GROUP BY (timescaledb_experimental.time_bucket_ng('24:00:00'::interval, eight_hour_average_sapa.hourr, '2000-01-01 10:00:00'::timestamp without time zone)), eight_hour_average_sapa.device_id;
"""
