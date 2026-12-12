-- ============================================================================
-- BƯỚC 2: BUILD PHYSICAL GOLD STAR SCHEMA (5 DIM + 3 FACT) BẰNG ATHENA CTAS
-- Region bắt buộc: ap-southeast-2 (Sydney)
-- Lưu vật lý dạng Parquet + Snappy tại:
--   s3://urban-aqi-weather-lakehouse-<AWS_ACCOUNT_ID>/gold/star_schema/<ten_bang>/
--
-- ĐIỀU KIỆN TRƯỚC KHI CHẠY:
--   Đã chạy đủ 5 câu trong file 01_create_tables.sql (2 bảng lịch sử trỏ /all/).
--
-- HƯỚNG DẪN CHẠY TRÊN ATHENA CONSOLE:
--   Bôi đen và bấm Run TỪNG CÂU MỘT theo đúng thứ tự:
--   5 bảng DIM trước (Câu 1 -> 5) -> 3 bảng FACT sau (Câu 6 -> 8) -> Kiểm chứng (Câu 9 -> 10).
--
-- LƯU Ý KHI CHẠY LẠI (REFRESH):
--   Athena CTAS yêu cầu thư mục đích trên S3 phải TRỐNG. Nếu cần build lại 1 bảng
--   (ví dụ khi TV2 cập nhật lại bản /all/), làm 3 bước:
--     1. Xóa metadata bảng trong Athena: DROP TABLE IF EXISTS urban_aqi_lakehouse.<ten_bang>;
--     2. Xóa thư mục cũ trên S3: s3://urban-aqi-weather-lakehouse-<AWS_ACCOUNT_ID>/gold/star_schema/<ten_bang>/
--     3. Chạy lại câu CTAS tương ứng bên dưới.
-- ============================================================================


-- ============================================================================
-- PHẦN 1: 5 BẢNG DIMENSION (CHIỀU PHÂN TÍCH DÙNG CHUNG — CONFORMED DIMENSIONS)
-- ============================================================================

-- ----------------------------------------------------------------------------
-- CÂU 1: dim_city — Danh mục 5 đô thị lớn Việt Nam (gắn thêm Vùng Bắc/Trung/Nam)
-- Lưu tại: s3://urban-aqi-weather-lakehouse-<AWS_ACCOUNT_ID>/gold/star_schema/dim_city/
-- ----------------------------------------------------------------------------
CREATE TABLE urban_aqi_lakehouse.dim_city
WITH (
    format              = 'PARQUET',
    parquet_compression = 'SNAPPY',
    external_location   = 's3://urban-aqi-weather-lakehouse-<AWS_ACCOUNT_ID>/gold/star_schema/dim_city/'
) AS
SELECT
    CAST(city_key AS INTEGER)     AS city_key,
    city_code,
    city_name_vi,
    city_name_en,
    region_vn,
    CAST(center_lat AS DOUBLE)    AS center_lat,
    CAST(center_lon AS DOUBLE)    AS center_lon
FROM (
    VALUES
        (1, 'hanoi',     'Hà Nội',         'Hanoi',            'North',   21.0285, 105.8542),
        (2, 'hochiminh', 'TP. Hồ Chí Minh','Ho Chi Minh City', 'South',   10.8231, 106.6297),
        (3, 'danang',    'Đà Nẵng',        'Da Nang',          'Central', 16.0544, 108.2022),
        (4, 'haiphong',  'Hải Phòng',      'Haiphong',         'North',   20.8449, 106.6881),
        (5, 'cantho',    'Cần Thơ',        'Can Tho',          'South',   10.0452, 105.7469)
) AS t(city_key, city_code, city_name_vi, city_name_en, region_vn, center_lat, center_lon);


-- ----------------------------------------------------------------------------
-- CÂU 2: dim_date — Bảng lịch chuẩn 2024–2026 (1.096 ngày)
-- Bổ sung thuộc tính: Quý, Tháng, Thứ, Cuối tuần (is_weekend), Mùa Khô/Mưa (season_vn)
-- Lưu tại: s3://urban-aqi-weather-lakehouse-<AWS_ACCOUNT_ID>/gold/star_schema/dim_date/
-- ----------------------------------------------------------------------------
CREATE TABLE urban_aqi_lakehouse.dim_date
WITH (
    format              = 'PARQUET',
    parquet_compression = 'SNAPPY',
    external_location   = 's3://urban-aqi-weather-lakehouse-<AWS_ACCOUNT_ID>/gold/star_schema/dim_date/'
) AS
SELECT
    CAST(date_format(full_date, '%Y%m%d') AS INTEGER) AS date_key,
    CAST(full_date AS DATE)                           AS full_date,
    CAST(year(full_date) AS INTEGER)                  AS year,
    CAST(quarter(full_date) AS INTEGER)               AS quarter,
    CAST(month(full_date) AS INTEGER)                 AS month,
    date_format(full_date, '%Y-%m')                   AS year_month,
    CAST(day_of_week(full_date) AS INTEGER)           AS day_of_week,
    date_format(full_date, '%W')                      AS day_name,
    CASE
        WHEN day_of_week(full_date) IN (6, 7) THEN true
        ELSE false
    END                                               AS is_weekend,
    CASE
        WHEN month(full_date) IN (11, 12, 1, 2, 3, 4) THEN 'Dry / Winter'
        ELSE 'Rainy / Summer'
    END                                               AS season_vn
FROM UNNEST(
    SEQUENCE(DATE '2024-01-01', CURRENT_DATE + INTERVAL '1' DAY, INTERVAL '1' DAY)
) AS t(full_date);


-- ----------------------------------------------------------------------------
-- CÂU 3: dim_time_slot — 24 khung giờ trong ngày theo giờ Việt Nam (0h–23h)
-- Bổ sung: Khung sinh hoạt (time_period) và Cờ giờ cao điểm giao thông (is_rush_hour)
-- Lưu tại: s3://urban-aqi-weather-lakehouse-<AWS_ACCOUNT_ID>/gold/star_schema/dim_time_slot/
-- ----------------------------------------------------------------------------
CREATE TABLE urban_aqi_lakehouse.dim_time_slot
WITH (
    format              = 'PARQUET',
    parquet_compression = 'SNAPPY',
    external_location   = 's3://urban-aqi-weather-lakehouse-<AWS_ACCOUNT_ID>/gold/star_schema/dim_time_slot/'
) AS
SELECT
    CAST(hour_of_day AS INTEGER)                      AS hour_key,
    CAST(hour_of_day AS INTEGER)                      AS hour_of_day,
    LPAD(CAST(hour_of_day AS VARCHAR), 2, '0') || ':00' AS hour_label,
    CASE
        WHEN hour_of_day BETWEEN 0 AND 5   THEN '1. Late Night (00-05h)'
        WHEN hour_of_day BETWEEN 6 AND 9   THEN '2. Morning Rush (06-09h)'
        WHEN hour_of_day BETWEEN 10 AND 15 THEN '3. Midday (10-15h)'
        WHEN hour_of_day BETWEEN 16 AND 19 THEN '4. Evening Rush (16-19h)'
        ELSE '5. Night (20-23h)'
    END                                               AS time_period,
    CASE
        WHEN (hour_of_day BETWEEN 7 AND 9) OR (hour_of_day BETWEEN 17 AND 19) THEN true
        ELSE false
    END                                               AS is_rush_hour
FROM UNNEST(SEQUENCE(0, 23)) AS t(hour_of_day);


-- ----------------------------------------------------------------------------
-- CÂU 4: dim_aqi_category — 6 mức chuẩn US EPA hiện hành (khớp 100% TV2 Bảo)
-- Ngưỡng PM2.5 (ug/m3): 0-9.0 | 9.1-35.4 | 35.5-55.4 | 55.5-125.4 | 125.5-225.4 | >225.4
-- Lưu tại: s3://urban-aqi-weather-lakehouse-<AWS_ACCOUNT_ID>/gold/star_schema/dim_aqi_category/
-- ----------------------------------------------------------------------------
CREATE TABLE urban_aqi_lakehouse.dim_aqi_category
WITH (
    format              = 'PARQUET',
    parquet_compression = 'SNAPPY',
    external_location   = 's3://urban-aqi-weather-lakehouse-<AWS_ACCOUNT_ID>/gold/star_schema/dim_aqi_category/'
) AS
SELECT
    CAST(tier_key AS INTEGER)      AS tier_key,
    tier_name_en,
    tier_name_vi,
    CAST(aqi_min AS INTEGER)       AS aqi_min,
    CAST(aqi_max AS INTEGER)       AS aqi_max,
    CAST(pm25_min_ugm3 AS DOUBLE)  AS pm25_min_ugm3,
    CAST(pm25_max_ugm3 AS DOUBLE)  AS pm25_max_ugm3,
    color_hex,
    health_advice
FROM (
    VALUES
        (1, '1. Good',                           'Tốt',        0,   50,   0.0,    9.0,    '#00E400', 'Air quality is satisfactory; outdoor activities are safe.'),
        (2, '2. Moderate',                       'Trung bình', 51,  100,  9.1,    35.4,   '#FFFF00', 'Acceptable quality; unusually sensitive people should reduce prolonged outdoor exertion.'),
        (3, '3. Unhealthy for Sensitive Groups', 'Kém',        101, 150,  35.5,   55.4,   '#FF7E00', 'Sensitive groups (children, elderly, asthma) should limit outdoor exertion.'),
        (4, '4. Unhealthy',                      'Xấu',        151, 200,  55.5,   125.4,  '#FF0000', 'Everyone may begin to experience health effects; wear N95 mask outdoors.'),
        (5, '5. Very Unhealthy',                 'Rất xấu',    201, 300,  125.5,  225.4,  '#8F3F97', 'Health alert: everyone should avoid prolonged outdoor exertion.'),
        (6, '6. Hazardous',                      'Nguy hại',   301, 500,  225.5,  9999.0, '#7E0023', 'Emergency conditions: stay indoors and use air purifiers.')
) AS t(tier_key, tier_name_en, tier_name_vi, aqi_min, aqi_max, pm25_min_ugm3, pm25_max_ugm3, color_hex, health_advice);


-- ----------------------------------------------------------------------------
-- CÂU 5: dim_station — Danh mục trạm quan trắc sạch từ OpenAQ + AQICN
-- Lưu ý: Đã loại bỏ file mẫu test d7b021...parquet khỏi silver_aqi_weather theo dặn dò của Bảo.
-- Lưu tại: s3://urban-aqi-weather-lakehouse-<AWS_ACCOUNT_ID>/gold/star_schema/dim_station/
-- ----------------------------------------------------------------------------
CREATE TABLE urban_aqi_lakehouse.dim_station
WITH (
    format              = 'PARQUET',
    parquet_compression = 'SNAPPY',
    external_location   = 's3://urban-aqi-weather-lakehouse-<AWS_ACCOUNT_ID>/gold/star_schema/dim_station/'
) AS
WITH raw_stations AS (
    SELECT
        station_id,
        station_name,
        city AS city_code,
        lat,
        lon,
        'openaq' AS source_system
    FROM urban_aqi_lakehouse.silver_openaq_weather_history
    WHERE station_id IS NOT NULL
    GROUP BY station_id, station_name, city, lat, lon

    UNION ALL

    SELECT
        station_id,
        station_name,
        city AS city_code,
        lat,
        lon,
        'aqicn' AS source_system
    FROM urban_aqi_lakehouse.silver_aqi_weather
    WHERE station_id IS NOT NULL
      AND "$path" NOT LIKE '%d7b02177c9fdaa21bfd94d065cf05a2e940f2f7cec82b4a37c870682afc7f6d9.parquet'
    GROUP BY station_id, station_name, city, lat, lon
),
dedup AS (
    SELECT
        station_id,
        station_name,
        city_code,
        lat,
        lon,
        source_system,
        ROW_NUMBER() OVER (PARTITION BY station_id ORDER BY source_system, station_name) AS rn
    FROM raw_stations
)
SELECT
    d.station_id,
    d.station_name,
    c.city_key,
    d.city_code,
    d.lat,
    d.lon,
    d.source_system
FROM dedup d
LEFT JOIN urban_aqi_lakehouse.dim_city c
    ON d.city_code = c.city_code
WHERE d.rn = 1;


-- ============================================================================
-- PHẦN 2: 3 BẢNG FACT (SỰ KIỆN & SỐ ĐO VẬT LÝ — PHÂN TÁCH RÕ 3 ĐỘ MỊN / GRAIN)
-- ============================================================================

-- ----------------------------------------------------------------------------
-- CÂU 6: fact_history_pm25_weather (Grain: Trạm × Cảm biến × Giờ — 2024–2026)
-- Nguồn: silver_openaq_weather_history (WHERE parameter = 'pm25')
-- Phân vùng vật lý theo city_code (cột cuối cùng trong SELECT theo chuẩn Athena CTAS)
-- Lưu ý: Giữ cột weather_matched; khi phân tích tương quan thời tiết nhớ lọc weather_matched = true!
-- Lưu tại: s3://urban-aqi-weather-lakehouse-<AWS_ACCOUNT_ID>/gold/star_schema/fact_history_pm25_weather/
-- ----------------------------------------------------------------------------
CREATE TABLE urban_aqi_lakehouse.fact_history_pm25_weather
WITH (
    format              = 'PARQUET',
    parquet_compression = 'SNAPPY',
    external_location   = 's3://urban-aqi-weather-lakehouse-<AWS_ACCOUNT_ID>/gold/star_schema/fact_history_pm25_weather/',
    partitioned_by      = ARRAY['city_code']
) AS
SELECT
    CAST(REPLACE(s."date", '-', '') AS INTEGER)            AS date_key,
    CAST(SUBSTR(s."timestamp", 12, 2) AS INTEGER)          AS hour_key,
    c.city_key,
    s.station_id,
    s.sensor_id,
    CASE
        WHEN s.concentration <= 9.0   THEN 1
        WHEN s.concentration <= 35.4  THEN 2
        WHEN s.concentration <= 55.4  THEN 3
        WHEN s.concentration <= 125.4 THEN 4
        WHEN s.concentration <= 225.4 THEN 5
        ELSE 6
    END                                                    AS tier_key,
    s.concentration                                        AS pm25_ugm3,
    s.temperature_2m,
    s.relative_humidity_2m,
    s.wind_speed_10m,
    s.wind_direction_10m,
    s.precipitation,
    s.surface_pressure,
    CASE
        WHEN s.wind_speed_10m IS NULL THEN 'Unknown'
        WHEN s.wind_speed_10m < 5     THEN '1. Calm (<5 km/h)'
        WHEN s.wind_speed_10m < 12    THEN '2. Light (5-12 km/h)'
        WHEN s.wind_speed_10m < 20    THEN '3. Moderate (12-20 km/h)'
        ELSE '4. Strong (>=20 km/h)'
    END                                                    AS wind_bucket,
    CASE
        WHEN s.precipitation IS NULL  THEN 'Unknown'
        WHEN s.precipitation > 0.1    THEN 'Rain (>0.1 mm/h)'
        ELSE 'No Rain'
    END                                                    AS rain_status,
    s.weather_matched,
    s.city                                                 AS city_code
FROM urban_aqi_lakehouse.silver_openaq_weather_history s
LEFT JOIN urban_aqi_lakehouse.dim_city c
    ON s.city = c.city_code
WHERE s.parameter = 'pm25';


-- ----------------------------------------------------------------------------
-- CÂU 7: fact_history_pm_daily_aqi (Grain: Ngày đủ 24h × Trạm × Cảm biến × PM2.5/PM10)
-- Nguồn: silver_openaq_pm_daily_aqi (CHỈ LẤY status = 'PASS' -> 10.862 bản ghi đạt chuẩn EPA 24h từ bản full /all/!)
-- Lưu tại: s3://urban-aqi-weather-lakehouse-<AWS_ACCOUNT_ID>/gold/star_schema/fact_history_pm_daily_aqi/
-- ----------------------------------------------------------------------------
CREATE TABLE urban_aqi_lakehouse.fact_history_pm_daily_aqi
WITH (
    format              = 'PARQUET',
    parquet_compression = 'SNAPPY',
    external_location   = 's3://urban-aqi-weather-lakehouse-<AWS_ACCOUNT_ID>/gold/star_schema/fact_history_pm_daily_aqi/'
) AS
SELECT
    CAST(REPLACE(p."date", '-', '') AS INTEGER) AS date_key,
    c.city_key,
    p.city                                      AS city_code,
    p.station_id,
    p.sensor_id,
    p.parameter,
    CASE
        WHEN p.aqi_subindex <= 50  THEN 1
        WHEN p.aqi_subindex <= 100 THEN 2
        WHEN p.aqi_subindex <= 150 THEN 3
        WHEN p.aqi_subindex <= 200 THEN 4
        WHEN p.aqi_subindex <= 300 THEN 5
        ELSE 6
    END                                         AS tier_key,
    CAST(p.valid_hours AS INTEGER)              AS valid_hours,
    p.concentration_24h_truncated,
    p.aqi_subindex
FROM urban_aqi_lakehouse.silver_openaq_pm_daily_aqi p
LEFT JOIN urban_aqi_lakehouse.dim_city c
    ON p.city = c.city_code
WHERE p.status = 'PASS';


-- ----------------------------------------------------------------------------
-- CÂU 8: fact_daily_city_summary (Grain: Thành phố × Ngày — Luồng vận hành AQICN)
-- Nguồn: ĐỌC TRỰC TIẾP từ gold/city_daily_summary/ của Bảo (KHÔNG ghi đè file của Bảo!)
-- Lưu ý: aqi_mean là trung bình các quan trắc trong ngày, không phải AQI ngày chính thức 24h.
-- Lưu tại: s3://urban-aqi-weather-lakehouse-<AWS_ACCOUNT_ID>/gold/star_schema/fact_daily_city_summary/
-- ----------------------------------------------------------------------------
CREATE TABLE urban_aqi_lakehouse.fact_daily_city_summary
WITH (
    format              = 'PARQUET',
    parquet_compression = 'SNAPPY',
    external_location   = 's3://urban-aqi-weather-lakehouse-<AWS_ACCOUNT_ID>/gold/star_schema/fact_daily_city_summary/'
) AS
SELECT
    CAST(REPLACE(g."date", '-', '') AS INTEGER) AS date_key,
    c.city_key,
    g.city                                      AS city_code,
    CASE
        WHEN g.aqi_mean <= 50  THEN 1
        WHEN g.aqi_mean <= 100 THEN 2
        WHEN g.aqi_mean <= 150 THEN 3
        WHEN g.aqi_mean <= 200 THEN 4
        WHEN g.aqi_mean <= 300 THEN 5
        ELSE 6
    END                                         AS tier_key,
    CAST(COALESCE(g.aqi_observation_count, 0) AS BIGINT)     AS aqi_observation_count,
    g.aqi_mean,
    g.aqi_max,
    g.aqi_min,
    CAST(COALESCE(g.weather_observation_count, 0) AS BIGINT) AS weather_observation_count,
    g.temperature_mean_c,
    g.humidity_mean_percent
FROM urban_aqi_lakehouse.gold_city_daily_summary g
LEFT JOIN urban_aqi_lakehouse.dim_city c
    ON g.city = c.city_code;


-- ============================================================================
-- PHẦN 3: KIỂM CHỨNG STAR SCHEMA (SMOKE TEST + TRUY VẤN JOIN CHUẨN DWH)
-- ============================================================================

-- CÂU 9: Kiểm tra số dòng toàn bộ 8 bảng Gold Star Schema (5 Dim + 3 Fact)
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


-- CÂU 10: Truy vấn thử Star Schema — So sánh PM2.5 theo Mùa (Khô vs Mưa) & Ngày thường vs Cuối tuần
-- (Chứng minh sức mạnh của Dim/Fact: kết hợp dim_city + dim_date + dim_time_slot + fact_history_pm25_weather!)
SELECT
    c.city_name_vi,
    d.season_vn,
    CASE WHEN d.is_weekend THEN 'Weekend (T7-CN)' ELSE 'Weekday (T2-T6)' END AS day_type,
    CASE WHEN t.is_rush_hour THEN 'Rush Hour' ELSE 'Off-Peak' END            AS traffic_slot,
    COUNT(*)                        AS sample_hours,
    ROUND(AVG(f.pm25_ugm3), 2)      AS avg_pm25_ugm3,
    ROUND(AVG(f.wind_speed_10m), 2) AS avg_wind_kmh
FROM urban_aqi_lakehouse.fact_history_pm25_weather f
JOIN urban_aqi_lakehouse.dim_city c      ON f.city_key = c.city_key
JOIN urban_aqi_lakehouse.dim_date d      ON f.date_key = d.date_key
JOIN urban_aqi_lakehouse.dim_time_slot t ON f.hour_key = t.hour_key
WHERE f.weather_matched = true
GROUP BY
    c.city_name_vi,
    d.season_vn,
    CASE WHEN d.is_weekend THEN 'Weekend (T7-CN)' ELSE 'Weekday (T2-T6)' END,
    CASE WHEN t.is_rush_hour THEN 'Rush Hour' ELSE 'Off-Peak' END
ORDER BY c.city_name_vi, d.season_vn, day_type, traffic_slot;
