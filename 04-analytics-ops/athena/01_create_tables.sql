-- ============================================================================
-- BƯỚC 1: TẠO DATABASE & 4 EXTERNAL TABLES TRÊN AMAZON ATHENA
-- Region bắt buộc: ap-southeast-2 (Sydney)
-- Lưu ý trước khi chạy:
--   Vào Athena -> Settings -> Manage -> Query result location:
--   s3://urban-aqi-weather-lakehouse-<AWS_ACCOUNT_ID>/athena-results/
--
-- HƯỚNG DẪN CHẠY TRÊN ATHENA CONSOLE:
--   Athena Console mỗi lần bấm "Run" chỉ chạy ĐƯỢC 1 CÂU LỆNH (1 khối kết thúc bằng dấu ;).
--   Bôi đen từng câu lệnh (từ CREATE ... đến dấu ;) rồi bấm Run lần lượt 5 câu dưới đây.
-- ============================================================================


-- ----------------------------------------------------------------------------
-- CÂU 1: Tạo Database logic trên AWS Glue Data Catalog
-- ----------------------------------------------------------------------------
CREATE DATABASE IF NOT EXISTS urban_aqi_lakehouse
COMMENT 'Serverless Urban AQI & Weather Data Lakehouse (ap-southeast-2)';


-- ----------------------------------------------------------------------------
-- CÂU 2: Bảng 1 — silver_aqi_weather (Dữ liệu hàng giờ từ AQICN + Open-Meteo)
-- Đọc từ: s3://urban-aqi-weather-lakehouse-<AWS_ACCOUNT_ID>/silver/aqi_weather/
-- Cấu trúc thư mục của TV2: city=<city>/date=<YYYY-MM-DD>/<hash>.parquet
--
-- Bật Partition Projection ('projection.enabled'='true'):
--   -> Athena tự suy luận đường dẫn S3 theo 5 thành phố và dải ngày mà không cần MSCK REPAIR TABLE.
--   -> Dùng 'NOW+1DAYS' vì Athena tính NOW theo UTC, cộng thêm 1 ngày để đủ ngày theo giờ VN (UTC+7).
--
-- LƯU Ý ĐƠN VỊ:
--   Các cột pm25_aqi, pm10_aqi... là CHỈ SỐ AQI THÀNH PHẦN của AQICN (không phải nồng độ ug/m3).
-- ----------------------------------------------------------------------------
CREATE EXTERNAL TABLE IF NOT EXISTS urban_aqi_lakehouse.silver_aqi_weather (
    `timestamp`          STRING COMMENT 'Thoi diem thu thap (ISO-8601 UTC+7)',
    lat                  DOUBLE,
    lon                  DOUBLE,
    station_id           STRING,
    station_name         STRING,
    aqi                  DOUBLE COMMENT 'Chi so AQI tong tu AQICN',
    aqi_time             STRING COMMENT 'Thoi diem do AQI (UTC+7)',
    weather_time         STRING COMMENT 'Thoi diem do thoi tiet (UTC+7)',
    source               STRING,
    pm25_aqi             DOUBLE COMMENT 'AQI thanh phan PM2.5 (AQICN sub-index)',
    pm10_aqi             DOUBLE,
    o3_aqi               DOUBLE,
    no2_aqi              DOUBLE,
    so2_aqi              DOUBLE,
    co_aqi               DOUBLE,
    temperature_2m       DOUBLE COMMENT 'Nhiet do 2m (do C)',
    relative_humidity_2m DOUBLE COMMENT 'Do am tuong doi (%)',
    wind_speed_10m       DOUBLE COMMENT 'Toc do gio 10m (km/h)',
    wind_direction_10m   DOUBLE COMMENT 'Huong gio (do)',
    precipitation        DOUBLE COMMENT 'Luong mua (mm)',
    surface_pressure     DOUBLE COMMENT 'Ap suat be mat (hPa)'
)
PARTITIONED BY (
    city                 STRING,
    `date`               STRING
)
STORED AS PARQUET
LOCATION 's3://urban-aqi-weather-lakehouse-<AWS_ACCOUNT_ID>/silver/aqi_weather/'
TBLPROPERTIES (
    'parquet.compression'               = 'SNAPPY',
    'projection.enabled'                = 'true',
    'projection.city.type'              = 'enum',
    'projection.city.values'            = 'hanoi,hochiminh,danang,haiphong,cantho',
    'projection.date.type'              = 'date',
    'projection.date.format'            = 'yyyy-MM-dd',
    'projection.date.range'             = '2026-12-01,NOW+1DAYS',
    'projection.date.interval'          = '1',
    'projection.date.interval.unit'     = 'DAYS',
    'storage.location.template'         = 's3://urban-aqi-weather-lakehouse-<AWS_ACCOUNT_ID>/silver/aqi_weather/city=${city}/date=${date}/'
);


-- ----------------------------------------------------------------------------
-- CÂU 3: Bảng 2 — gold_city_daily_summary (Thống kê ngày từ luồng AQICN)
-- Đọc từ: s3://urban-aqi-weather-lakehouse-<AWS_ACCOUNT_ID>/gold/city_daily_summary/
-- (Được Lambda urban-aqi-gold của Bảo cập nhật hằng ngày lúc 00:15 giờ VN)
--
-- Lưu ý kỹ thuật: Nếu về sau Bảo có ngày chỉ có thời tiết hoặc chỉ có AQI (outer join sinh NaN),
-- pandas có thể lưu cột *_observation_count thành double thay vì bigint. Nếu gặp lỗi HIVE_BAD_DATA
-- ở cột count, chỉ cần DROP TABLE và đổi BIGINT thành DOUBLE.
-- ----------------------------------------------------------------------------
CREATE EXTERNAL TABLE IF NOT EXISTS urban_aqi_lakehouse.gold_city_daily_summary (
    city                      STRING,
    `date`                    STRING COMMENT 'Ngay quan trac theo gio Viet Nam (YYYY-MM-DD)',
    aqi_observation_count     BIGINT,
    aqi_mean                  DOUBLE,
    aqi_max                   DOUBLE,
    aqi_min                   DOUBLE,
    weather_observation_count DOUBLE,
    temperature_mean_c        DOUBLE,
    humidity_mean_percent     DOUBLE
)
STORED AS PARQUET
LOCATION 's3://urban-aqi-weather-lakehouse-<AWS_ACCOUNT_ID>/gold/city_daily_summary/'
TBLPROPERTIES (
    'parquet.compression' = 'SNAPPY'
);


-- ----------------------------------------------------------------------------
-- CÂU 4: Bảng 3 — silver_openaq_weather_history (Dữ liệu lịch sử 2024–2026 ghép thời tiết)
-- Đọc từ: s3://urban-aqi-weather-lakehouse-<AWS_ACCOUNT_ID>/silver/openaq_weather/all/
--
-- LƯU Ý QUAN TRỌNG VỀ ĐƯỜNG DẪN:
--   Trên S3 hiện tồn tại song song thư mục cũ part2/ (9 trạm Hà Nội) và thư mục đầy đủ all/
--   (toàn bộ trạm Hà Nội + TP.HCM do TV2 cập nhật tại commit 21d5669).
--   BẮT BUỘC trỏ trực tiếp vào .../all/ để KHÔNG bị quét trùng dữ liệu với part2/!
--
-- LƯU Ý ĐƠN VỊ & LỌC DỮ LIỆU:
--   - Bảng ở dạng long format: cột parameter = 'pm25' | 'pm10' | 'o3' | 'no2' | 'so2' | 'co'
--   - Cột concentration là NỒNG ĐỘ VẬT LÝ (ug/m3)
--   - Khi phân tích tương quan thời tiết: BẮT BUỘC lọc WHERE weather_matched = true!
-- ----------------------------------------------------------------------------
CREATE EXTERNAL TABLE IF NOT EXISTS urban_aqi_lakehouse.silver_openaq_weather_history (
    city                            STRING,
    city_mapping_source             STRING,
    station_id                      STRING,
    sensor_id                       STRING,
    station_name                    STRING,
    `timestamp`                     STRING COMMENT 'Thoi diem do OpenAQ (ISO-8601 UTC+7)',
    `date`                          STRING COMMENT 'Ngay do (YYYY-MM-DD UTC+7)',
    lat                             DOUBLE,
    lon                             DOUBLE,
    parameter                       STRING COMMENT 'Chat o nhiem: pm25, pm10, o3, no2, so2, co',
    units                           STRING COMMENT 'Don vi: ug/m3',
    concentration                   DOUBLE COMMENT 'Nong do vat ly goc (ug/m3)',
    source                          STRING COMMENT 'openaq',
    source_file                     STRING,
    source_row                      BIGINT,
    weather_join_method             STRING,
    weather_time                    STRING COMMENT 'Thoi diem thoi tiet (ISO-8601 UTC+7)',
    weather_source_file             STRING,
    temperature_2m                  DOUBLE COMMENT 'Nhiet do 2m (do C)',
    relative_humidity_2m            DOUBLE COMMENT 'Do am tuong doi (%)',
    wind_speed_10m                  DOUBLE COMMENT 'Toc do gio 10m (km/h)',
    wind_direction_10m              DOUBLE COMMENT 'Huong gio (do)',
    precipitation                   DOUBLE COMMENT 'Luong mua (mm)',
    surface_pressure                DOUBLE COMMENT 'Ap suat be mat (hPa)',
    weather_matched                 BOOLEAN COMMENT 'true neu ghep duoc thoi tiet Open-Meteo',
    weather_time_difference_minutes DOUBLE
)
STORED AS PARQUET
LOCATION 's3://urban-aqi-weather-lakehouse-<AWS_ACCOUNT_ID>/silver/openaq_weather/all/'
TBLPROPERTIES (
    'parquet.compression' = 'SNAPPY'
);


-- ----------------------------------------------------------------------------
-- CÂU 5 (CẬP NHẬT TỪ BẢO COMMIT 21d5669): Bảng 4 — silver_openaq_pm_daily_aqi
-- Đọc từ: s3://urban-aqi-weather-lakehouse-<AWS_ACCOUNT_ID>/silver/openaq_pm_daily_aqi/all/
-- Nội dung: AQI thành phần PM2.5 / PM10 theo ngày chuẩn US EPA cho các ngày đủ 24 giờ
-- (toàn bộ dữ liệu lịch sử; trỏ thẳng vào /all/ để tránh quét trùng với /part2/).
--   - BẮT BUỘC lọc WHERE status = 'PASS' khi phân tích chỉ số AQI!
-- ----------------------------------------------------------------------------
CREATE EXTERNAL TABLE IF NOT EXISTS urban_aqi_lakehouse.silver_openaq_pm_daily_aqi (
    city                          STRING,
    station_id                    STRING,
    sensor_id                     STRING,
    `date`                        STRING COMMENT 'Ngay theo gio Viet Nam (YYYY-MM-DD)',
    parameter                     STRING COMMENT 'pm25 hoac pm10',
    units                         STRING COMMENT 'ug/m3',
    valid_hours                   BIGINT COMMENT 'So gio do hop le trong ngay',
    required_hours                BIGINT COMMENT 'So gio yeu cau (24)',
    source_sample_count           BIGINT,
    min_samples_per_observed_hour BIGINT,
    coverage_policy               STRING,
    mean_available_hours          DOUBLE COMMENT 'Trung binh nong do cua cac gio hien co',
    concentration_24h_truncated   DOUBLE COMMENT 'Nong do trung binh 24h da cat thap phan theo EPA (nullable)',
    aqi_subindex                  BIGINT COMMENT 'Chi so AQI thanh phan PM2.5/PM10 (nullable neu thieu gio)',
    status                        STRING COMMENT 'PASS hoac INSUFFICIENT_HOURS',
    timezone                      STRING COMMENT 'Asia/Ho_Chi_Minh',
    method                        STRING COMMENT 'EPA_PM_breakpoints_2026_hourly_mean_24bins',
    source                        STRING COMMENT 'openaq'
)
STORED AS PARQUET
LOCATION 's3://urban-aqi-weather-lakehouse-<AWS_ACCOUNT_ID>/silver/openaq_pm_daily_aqi/all/'
TBLPROPERTIES (
    'parquet.compression' = 'SNAPPY'
);
