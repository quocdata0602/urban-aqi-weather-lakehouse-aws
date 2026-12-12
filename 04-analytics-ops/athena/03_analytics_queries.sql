-- ============================================================================
-- BỘ CÂU TRUY VẤN PHÂN TÍCH & KIỂM CHỨNG TRÊN AMAZON ATHENA
-- Region: ap-southeast-2 (Sydney) | Database: urban_aqi_lakehouse
-- Chạy từng câu một (kết thúc bằng dấu ;) trên Athena Query Editor.
-- ============================================================================


-- ----------------------------------------------------------------------------
-- QUERY 1: Kiểm tra dữ liệu nguồn lớp Silver (/all/) theo thành phố & khoảng ngày
-- ----------------------------------------------------------------------------
SELECT
    city,
    COUNT(DISTINCT station_id)                           AS stations,
    COUNT(*)                                             AS total_rows,
    SUM(CASE WHEN parameter = 'pm25' THEN 1 ELSE 0 END)  AS pm25_rows,
    MIN("date")                                          AS min_date,
    MAX("date")                                          AS max_date
FROM urban_aqi_lakehouse.silver_openaq_weather_history
GROUP BY city
ORDER BY total_rows DESC;


-- ----------------------------------------------------------------------------
-- QUERY 2: Kiểm tra số lượng bản ghi của cả 8 bảng Gold Star Schema (5 Dim + 3 Fact)
-- ----------------------------------------------------------------------------
SELECT 'dim_city'                   AS gold_table, COUNT(*) AS row_count FROM urban_aqi_lakehouse.dim_city
UNION ALL
SELECT 'dim_date'                   AS gold_table, COUNT(*) AS row_count FROM urban_aqi_lakehouse.dim_date
UNION ALL
SELECT 'dim_time_slot'              AS gold_table, COUNT(*) AS row_count FROM urban_aqi_lakehouse.dim_time_slot
UNION ALL
SELECT 'dim_aqi_category'           AS gold_table, COUNT(*) AS row_count FROM urban_aqi_lakehouse.dim_aqi_category
UNION ALL
SELECT 'dim_station'                AS gold_table, COUNT(*) AS row_count FROM urban_aqi_lakehouse.dim_station
UNION ALL
SELECT 'fact_history_pm25_weather'  AS gold_table, COUNT(*) AS row_count FROM urban_aqi_lakehouse.fact_history_pm25_weather
UNION ALL
SELECT 'fact_history_pm_daily_aqi'  AS gold_table, COUNT(*) AS row_count FROM urban_aqi_lakehouse.fact_history_pm_daily_aqi
UNION ALL
SELECT 'fact_daily_city_summary'    AS gold_table, COUNT(*) AS row_count FROM urban_aqi_lakehouse.fact_daily_city_summary;


-- ----------------------------------------------------------------------------
-- QUERY 3: So sánh nồng độ PM2.5 theo Thành phố × Mùa × Ngày thường / Cuối tuần
-- (Chỉ lấy bản ghi đã ghép khớp thời tiết: weather_matched = true)
-- ----------------------------------------------------------------------------
SELECT
    c.city_name_vi,
    d.season_vn,
    CASE WHEN d.is_weekend THEN 'Weekend (T7-CN)' ELSE 'Weekday (T2-T6)' END AS day_type,
    COUNT(*)                        AS sample_hours,
    ROUND(AVG(f.pm25_ugm3), 2)      AS avg_pm25_ugm3,
    ROUND(MAX(f.pm25_ugm3), 2)      AS peak_pm25_ugm3,
    ROUND(AVG(f.wind_speed_10m), 2) AS avg_wind_kmh
FROM urban_aqi_lakehouse.fact_history_pm25_weather f
JOIN urban_aqi_lakehouse.dim_city c ON f.city_key = c.city_key
JOIN urban_aqi_lakehouse.dim_date d ON f.date_key = d.date_key
WHERE f.weather_matched = true
GROUP BY
    c.city_name_vi,
    d.season_vn,
    CASE WHEN d.is_weekend THEN 'Weekend (T7-CN)' ELSE 'Weekday (T2-T6)' END
ORDER BY c.city_name_vi, d.season_vn, day_type;


-- ----------------------------------------------------------------------------
-- QUERY 4: Hệ số tương quan Pearson giữa PM2.5 và 4 biến thời tiết theo thành phố
-- ----------------------------------------------------------------------------
SELECT
    c.city_name_vi,
    COUNT(*)                                          AS matched_hours,
    ROUND(CORR(f.pm25_ugm3, f.wind_speed_10m), 4)     AS corr_pm25_wind,
    ROUND(CORR(f.pm25_ugm3, f.precipitation), 4)      AS corr_pm25_rain,
    ROUND(CORR(f.pm25_ugm3, f.temperature_2m), 4)     AS corr_pm25_temp,
    ROUND(CORR(f.pm25_ugm3, f.relative_humidity_2m), 4) AS corr_pm25_humidity
FROM urban_aqi_lakehouse.fact_history_pm25_weather f
JOIN urban_aqi_lakehouse.dim_city c ON f.city_key = c.city_key
WHERE f.weather_matched = true
GROUP BY c.city_name_vi
ORDER BY matched_hours DESC;


-- ----------------------------------------------------------------------------
-- QUERY 5: Tác động của cấp tốc độ gió và mưa lên nồng độ PM2.5
-- ----------------------------------------------------------------------------
SELECT
    f.wind_bucket,
    f.rain_status,
    COUNT(*)                   AS sample_hours,
    ROUND(AVG(f.pm25_ugm3), 2) AS avg_pm25_ugm3
FROM urban_aqi_lakehouse.fact_history_pm25_weather f
WHERE f.weather_matched = true
  AND f.wind_bucket <> 'Unknown'
  AND f.rain_status <> 'Unknown'
GROUP BY f.wind_bucket, f.rain_status
ORDER BY f.wind_bucket, f.rain_status;


-- ----------------------------------------------------------------------------
-- QUERY 6: Top 10 điểm nóng ô nhiễm PM2.5 theo trạm quan trắc
-- ----------------------------------------------------------------------------
SELECT
    c.city_name_vi,
    st.station_name,
    COUNT(*)                   AS sample_hours,
    ROUND(AVG(f.pm25_ugm3), 2) AS avg_pm25_ugm3,
    ROUND(MAX(f.pm25_ugm3), 2) AS peak_pm25_ugm3
FROM urban_aqi_lakehouse.fact_history_pm25_weather f
JOIN urban_aqi_lakehouse.dim_city c     ON f.city_key = c.city_key
JOIN urban_aqi_lakehouse.dim_station st ON f.station_id = st.station_id
GROUP BY c.city_name_vi, st.station_name
ORDER BY avg_pm25_ugm3 DESC
LIMIT 10;


-- ----------------------------------------------------------------------------
-- QUERY 7: Phân bố 6 mức chất lượng không khí chuẩn US EPA 24h (PM2.5)
-- (fact_history_pm_daily_aqi đã lọc sẵn status = 'PASS')
-- ----------------------------------------------------------------------------
SELECT
    c.city_name_vi,
    a.tier_name_en,
    a.tier_name_vi,
    COUNT(*) AS valid_station_days,
    ROUND(100.0 * COUNT(*) / SUM(COUNT(*)) OVER (PARTITION BY c.city_name_vi), 2) AS pct_of_city
FROM urban_aqi_lakehouse.fact_history_pm_daily_aqi f
JOIN urban_aqi_lakehouse.dim_city c         ON f.city_key = c.city_key
JOIN urban_aqi_lakehouse.dim_aqi_category a ON f.tier_key = a.tier_key
WHERE f.parameter = 'pm25'
GROUP BY c.city_name_vi, a.tier_key, a.tier_name_en, a.tier_name_vi
ORDER BY c.city_name_vi, a.tier_key;


-- ----------------------------------------------------------------------------
-- QUERY 8: Theo dõi tổng hợp AQI hằng ngày của cả 5 thành phố (luồng AQICN)
-- ----------------------------------------------------------------------------
SELECT
    CAST(g."date" AS DATE) AS obs_date,
    c.city_name_vi,
    c.region_vn,
    g.aqi_observation_count,
    ROUND(g.aqi_min, 1)    AS aqi_min,
    ROUND(g.aqi_mean, 1)   AS aqi_mean,
    ROUND(g.aqi_max, 1)    AS aqi_max
FROM urban_aqi_lakehouse.gold_city_daily_summary g
JOIN urban_aqi_lakehouse.dim_city c ON g.city = c.city_code
ORDER BY obs_date DESC, aqi_mean DESC;


-- ----------------------------------------------------------------------------
-- QUERY 9: Kiểm tra luồng theo giờ silver_aqi_weather (đã loại file mẫu kiểm thử)
-- ----------------------------------------------------------------------------
SELECT
    city,
    "date",
    COUNT(*)             AS hourly_records,
    ROUND(AVG(aqi), 1)   AS avg_aqi,
    ROUND(MAX(aqi), 1)   AS max_aqi
FROM urban_aqi_lakehouse.silver_aqi_weather
WHERE "$path" NOT LIKE '%d7b02177c9fdaa21bfd94d065cf05a2e940f2f7cec82b4a37c870682afc7f6d9.parquet'
GROUP BY city, "date"
ORDER BY "date" DESC, city;
