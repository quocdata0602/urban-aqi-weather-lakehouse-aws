-- ============================================================================
-- AMAZON QUICKSIGHT — 3 CUSTOM SQL DATASETS (SPICE)
-- Data Source : Athena - Urban AQI (primary workgroup, ap-southeast-2)
-- Database    : urban_aqi_lakehouse
-- Ghi chú     : Tạo 3 Dataset RIÊNG BIỆT trong QuickSight, mỗi Dataset dán 1 khối SQL.
-- ============================================================================


-- ----------------------------------------------------------------------------
-- DATASET 1: Hourly PM2.5 and Weather (Phục vụ Sheet 1 — Historical PM2.5 Analysis)
-- Chế độ làm mới: Manual (Refresh now khi có đợt cập nhật dữ liệu lịch sử mới)
-- Lưu ý Calculated Field cho nút "View By" (Parameter: pViewBy = Year/Month/Week/Day):
--   ifelse(
--     ${pViewBy} = 'Year',  truncDate('YYYY', {Date}),
--     ${pViewBy} = 'Month', truncDate('MM',   {Date}),
--     ${pViewBy} = 'Week',  truncDate('WK',   {Date}),
--     truncDate('DD', {Date})
--   )
-- ----------------------------------------------------------------------------
SELECT
    c.city_name_en                                           AS "City",
    c.region_vn                                              AS "Region",
    st.station_name                                          AS "Station",
    d.full_date                                              AS "Date",
    d.year                                                   AS "Year",
    d.year_month                                             AS "Year Month",
    d.season_vn                                              AS "Season",
    CASE WHEN d.is_weekend THEN 'Weekend' ELSE 'Weekday' END AS "Day Type",
    t.hour_of_day                                            AS "Hour of Day",
    t.time_period                                            AS "Time Period",
    a.tier_name_en                                           AS "Air Quality Level",
    f.pm25_ugm3                                              AS "PM2.5",
    f.temperature_2m                                         AS "Temperature",
    f.relative_humidity_2m                                   AS "Humidity",
    f.wind_speed_10m                                         AS "Wind Speed Value",
    f.wind_bucket                                            AS "Wind Speed",
    f.precipitation                                          AS "Rainfall Value",
    CASE
        WHEN f.precipitation IS NULL THEN 'Unknown'
        WHEN f.precipitation = 0     THEN '1. No Rain'
        WHEN f.precipitation <= 2.5  THEN '2. Light Rain'
        ELSE '3. Heavy Rain'
    END                                                      AS "Rainfall",
    CASE WHEN f.weather_matched THEN 1 ELSE 0 END            AS "Weather Matched"
FROM urban_aqi_lakehouse.fact_history_pm25_weather f
LEFT JOIN urban_aqi_lakehouse.dim_city c         ON f.city_key = c.city_key
LEFT JOIN urban_aqi_lakehouse.dim_station st     ON f.station_id = st.station_id
LEFT JOIN urban_aqi_lakehouse.dim_date d         ON f.date_key = d.date_key
LEFT JOIN urban_aqi_lakehouse.dim_time_slot t    ON f.hour_key = t.hour_key
LEFT JOIN urban_aqi_lakehouse.dim_aqi_category a ON f.tier_key = a.tier_key;


-- ----------------------------------------------------------------------------
-- DATASET 2: Daily EPA AQI Tiers (Phục vụ Sheet 1 — KPI % & Biểu đồ Donut EPA 24h)
-- Chế độ làm mới: Manual (Refresh now khi có đợt cập nhật dữ liệu lịch sử mới)
-- Nguồn đã lọc sẵn status = 'PASS' ở tầng Gold; tại đây lọc riêng PM2.5 (6.098 ngày-trạm)
-- ----------------------------------------------------------------------------
SELECT
    c.city_name_en                                           AS "City",
    c.region_vn                                              AS "Region",
    st.station_name                                          AS "Station",
    d.full_date                                              AS "Date",
    d.year                                                   AS "Year",
    d.year_month                                             AS "Year Month",
    d.season_vn                                              AS "Season",
    a.tier_name_en                                           AS "Air Quality Level",
    a.color_hex                                              AS "Color Hex",
    f.concentration_24h_truncated                            AS "PM2.5 24h Concentration",
    f.aqi_subindex                                           AS "Daily AQI",
    CASE WHEN f.aqi_subindex <= 50  THEN 1 ELSE 0 END        AS "Clean Air Day",
    CASE WHEN f.aqi_subindex > 100  THEN 1 ELSE 0 END        AS "Unhealthy Day"
FROM urban_aqi_lakehouse.fact_history_pm_daily_aqi f
LEFT JOIN urban_aqi_lakehouse.dim_city c         ON f.city_key = c.city_key
LEFT JOIN urban_aqi_lakehouse.dim_station st     ON f.station_id = st.station_id
LEFT JOIN urban_aqi_lakehouse.dim_date d         ON f.date_key = d.date_key
LEFT JOIN urban_aqi_lakehouse.dim_aqi_category a ON f.tier_key = a.tier_key
WHERE f.parameter = 'pm25';


-- ----------------------------------------------------------------------------
-- DATASET 3: Daily 5 Cities AQI (Phục vụ Sheet 2 — 5-City Daily Air Quality Tracker)
-- Chế độ làm mới: Incremental Refresh — cột "Date", Lookback window: 3 Day,
--                 chạy tự động hằng ngày lúc 00:45 (Asia/Ho_Chi_Minh).
-- Đọc trực tiếp gold_city_daily_summary và ép CAST(g."date" AS DATE) để tự chạy tiếp
-- qua năm 2027 trở về sau mà không bị giới hạn bởi bảng lịch tĩnh.
-- ----------------------------------------------------------------------------
SELECT
    c.city_name_en                                           AS "City",
    c.region_vn                                              AS "Region",
    CAST(g."date" AS DATE)                                   AS "Date",
    g.aqi_observation_count                                  AS "Observation Count",
    g.aqi_mean                                               AS "Average AQI",
    g.aqi_max                                                AS "Max AQI",
    g.aqi_min                                                AS "Min AQI",
    CASE
        WHEN g.aqi_mean <= 50  THEN '1. Good'
        WHEN g.aqi_mean <= 100 THEN '2. Moderate'
        WHEN g.aqi_mean <= 150 THEN '3. Unhealthy for Sensitive Groups'
        WHEN g.aqi_mean <= 200 THEN '4. Unhealthy'
        WHEN g.aqi_mean <= 300 THEN '5. Very Unhealthy'
        ELSE '6. Hazardous'
    END                                                      AS "Air Quality Level",
    CASE WHEN g.aqi_mean > 100 THEN 1 ELSE 0 END             AS "Unhealthy City-Day"
FROM urban_aqi_lakehouse.gold_city_daily_summary g
LEFT JOIN urban_aqi_lakehouse.dim_city c ON g.city = c.city_code;
