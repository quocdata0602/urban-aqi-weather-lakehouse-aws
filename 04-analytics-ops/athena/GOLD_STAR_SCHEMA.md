# THIẾT KẾ TẦNG GOLD — PHYSICAL STAR SCHEMA (5 DIM + 3 FACT)

> **Hệ thống:** Serverless Urban Air Quality (AQI) & Weather Data Lakehouse trên AWS (`ap-southeast-2`)  
> **Thư mục vật lý trên S3:** `s3://urban-aqi-weather-lakehouse-<AWS_ACCOUNT_ID>/gold/star_schema/`  
> **Định dạng lưu trữ:** Apache Parquet nén Snappy (khởi tạo vật lý bằng **Amazon Athena `CTAS`**)  
> **Nguyên tắc an toàn:** Tách biệt hoàn toàn khỏi ngăn `gold/city_daily_summary/` của Bảo (TV2) — chỉ **đọc** từ tầng Silver (`/all/`) và `gold/city_daily_summary/`, **không ghi đè** bất kỳ file nào của TV1/TV2/TV3.

---

## 1. TẠI SAO THIẾT KẾ ĐÚNG MÔ HÌNH STAR SCHEMA NÀY?

1. **Tôn trọng tuyệt đối độ mịn (Grain) của 3 nguồn dữ liệu — tránh lỗi nhân bản/sai số (Fan-out):**
   - Trong dữ liệu TV2 bàn giao có **3 loại sự kiện ở 3 mức chi tiết hoàn toàn khác nhau**:
     - **Lịch sử đo bụi + thời tiết** ở mức **Trạm × Cảm biến × Giờ** (`silver/openaq_weather/all/` — nồng độ `µg/m³`).
     - **Lịch sử AQI ngày chuẩn US EPA** ở mức **Ngày × Trạm × Cảm biến × Chất bụi (`pm25`/`pm10`)** (`silver/openaq_pm_daily_aqi/all/` — chỉ tính ngày đủ 24 giờ, `status = 'PASS'`).
     - **Thống kê vận hành 5 thành phố** ở mức **Thành phố × Ngày** (`gold/city_daily_summary/` — từ luồng AQICN hiện tại).
   - Không bao giờ được gộp bừa 3 độ mịn khác nhau vào 1 bảng! Mô hình **Star Schema (Kimball)** tách thành **3 bảng Fact riêng biệt** nối chung vào **5 bảng Dimension dùng chung (Conformed Dimensions)**.
2. **Thống nhất 100% thang đo chuẩn US EPA hiện hành với Bảo (TV2):**
   - Bảng `dim_aqi_category` sử dụng đúng **bảng ngưỡng US EPA cập nhật** mà Bảo đã cài trong `calculate_history_pm_aqi.py` (PM2.5: Good `0–9.0`, Moderate `9.1–35.4`, USG `35.5–55.4`, Unhealthy `55.5–125.4`, Very Unhealthy `125.5–225.4`, Hazardous `>225.4 µg/m³`) → đảm bảo **Single Source of Truth** toàn hệ thống.
3. **Lưu vật lý (Materialized Parquet) tối ưu cho BI (QuickSight / Athena):**
   - Loại bỏ toàn bộ cột chuỗi debug nặng của tầng Silver (`source_file`, `weather_source_file`, `source_row`, `units`, `timezone`...), thay bằng các **khóa số nguyên nhỏ gọn** (`city_key`, `date_key`, `hour_key`, `tier_key`) và nén cột Parquet Snappy → giảm mạnh dung lượng quét Athena và tăng tốc độ nạp QuickSight SPICE.
4. **Sẵn sàng mở rộng toàn quốc (63 tỉnh/thành Việt Nam):**
   - Khi mở rộng từ 5 lên 63 tỉnh và hàng nghìn trạm đo, mọi thay đổi về tên trạm, phân vùng địa lý, hay ngưỡng khuyến nghị sức khỏe chỉ cần cập nhật **1 dòng duy nhất trong bảng `dim_*`**, không phải ghi đè lại hàng trăm triệu dòng lịch sử ở bảng `fact_*`.

---

## 2. SƠ ĐỒ QUAN HỆ STAR SCHEMA (ERD)

```mermaid
erDiagram
    dim_city ||--o{ fact_history_pm25_weather : "city_key (1:N)"
    dim_station ||--o{ fact_history_pm25_weather : "station_id (1:N)"
    dim_date ||--o{ fact_history_pm25_weather : "date_key (1:N)"
    dim_time_slot ||--o{ fact_history_pm25_weather : "hour_key (1:N)"
    dim_aqi_category ||--o{ fact_history_pm25_weather : "tier_key (1:N)"

    dim_city ||--o{ fact_history_pm_daily_aqi : "city_key (1:N)"
    dim_station ||--o{ fact_history_pm_daily_aqi : "station_id (1:N)"
    dim_date ||--o{ fact_history_pm_daily_aqi : "date_key (1:N)"
    dim_aqi_category ||--o{ fact_history_pm_daily_aqi : "tier_key (1:N)"

    dim_city ||--o{ fact_daily_city_summary : "city_key (1:N)"
    dim_date ||--o{ fact_daily_city_summary : "date_key (1:N)"
    dim_aqi_category ||--o{ fact_daily_city_summary : "tier_key (1:N)"

    dim_city {
        int city_key PK
        string city_code
        string city_name_vi
        string city_name_en
        string region_vn
        double center_lat
        double center_lon
    }

    dim_station {
        string station_id PK
        string station_name
        int city_key FK
        string city_code
        double lat
        double lon
        string source_system
    }

    dim_date {
        int date_key PK
        date full_date
        int year
        int quarter
        int month
        string year_month
        int day_of_week
        string day_name
        boolean is_weekend
        string season_vn
    }

    dim_time_slot {
        int hour_key PK
        int hour_of_day
        string hour_label
        string time_period
        boolean is_rush_hour
    }

    dim_aqi_category {
        int tier_key PK
        string tier_name_en
        string tier_name_vi
        int aqi_min
        int aqi_max
        double pm25_min_ugm3
        double pm25_max_ugm3
        string color_hex
        string health_advice
    }

    fact_history_pm25_weather {
        int date_key FK
        int hour_key FK
        string station_id FK
        string sensor_id
        int tier_key FK
        double pm25_ugm3
        double temperature_2m
        double relative_humidity_2m
        double wind_speed_10m
        double wind_direction_10m
        double precipitation
        double surface_pressure
        string wind_bucket
        string rain_status
        boolean weather_matched
        int city_key FK
    }

    fact_history_pm_daily_aqi {
        int date_key FK
        int city_key FK
        string station_id FK
        string sensor_id
        string parameter
        int tier_key FK
        int valid_hours
        double concentration_24h_truncated
        bigint aqi_subindex
    }

    fact_daily_city_summary {
        int date_key FK
        int city_key FK
        int tier_key FK
        bigint aqi_observation_count
        double aqi_mean
        double aqi_max
        double aqi_min
        bigint weather_observation_count
        double temperature_mean_c
        double humidity_mean_percent
    }
```

---

## 3. CHI TIẾT TỪNG BẢNG (CÓ GÌ? NGUỒN ĐÂU? PHỤC VỤ QUYẾT ĐỊNH GÌ?)

### A. 5 Bảng Dimension (`dim_*`) — Chiều mô tả & lọc đa chiều

| # | Tên bảng & Đường dẫn S3 | Nguồn tạo | Khóa chính (`PK`) | Các cột chính | Phục vụ phân tích / Quyết định |
|---|---|---|---|---|---|
| 1 | **`dim_city`**<br>`gold/star_schema/dim_city/` | Danh mục chuẩn 5 đô thị VN (từ `handler.py`) | `city_key` (`1..5`) | `city_code` (`hanoi`..`cantho`), `city_name_vi`, `city_name_en`, `region_vn` (`North` / `Central` / `South`), `center_lat`, `center_lon` | Lọc & so sánh ô nhiễm theo thành phố hoặc theo **vùng miền Bắc / Trung / Nam**. |
| 2 | **`dim_station`**<br>`gold/star_schema/dim_station/` | Tổng hợp `DISTINCT` từ `silver_openaq_weather_history` + `silver_aqi_weather` *(đã loại file mẫu `d7b021...`)* | `station_id` | `station_name`, `city_key`, `city_code`, `lat`, `lon`, `source_system` (`openaq` / `aqicn`) | Xác định **điểm nóng cấp trạm/quận** (ví dụ so sánh Minh Khai vs An Khánh vs Cầu Diễn) và vẽ bản đồ tọa độ (Map Visual). |
| 3 | **`dim_date`**<br>`gold/star_schema/dim_date/` | Sinh tự động bằng SQL `SEQUENCE(2024-01-01..2026-12-31)` (1.096 ngày) | `date_key` (`YYYYMMDD`, vd `20261209`) | `full_date`, `year`, `quarter`, `month`, `year_month`, `day_of_week`, `day_name`, `is_weekend`, `season_vn` (`Dry/Winter` vs `Rainy/Summer`) | Phân tích xu hướng **theo mùa (Khô vs Mưa)** và so sánh **Ngày đi làm vs Cuối tuần** để nhận diện tác động giao thông. |
| 4 | **`dim_time_slot`**<br>`gold/star_schema/dim_time_slot/` | Sinh tự động `0..23` (giờ Việt Nam `UTC+7`) | `hour_key` (`0..23`) | `hour_of_day`, `hour_label` (`00:00`..`23:00`), `time_period` (`Late Night`, `Morning Rush`, `Midday`, `Evening Rush`, `Night`), `is_rush_hour` | Vẽ **Heatmap khung giờ 0h–23h** và đo chênh lệch ô nhiễm giữa **Giờ cao điểm** với ngoài giờ cao điểm. |
| 5 | **`dim_aqi_category`**<br>`gold/star_schema/dim_aqi_category/` | Chuẩn **US EPA hiện hành** (khớp 100% `calculate_history_pm_aqi.py` của Bảo) | `tier_key` (`1..6`) | `tier_name_en`, `tier_name_vi`, `aqi_min`, `aqi_max`, `pm25_min_ugm3` (`0.0, 9.1, 35.5, 55.5, 125.5, 225.5`), `pm25_max_ugm3`, `color_hex`, `health_advice` | Quy chuẩn duy nhất cho Biểu đồ tỷ lệ 6 mức chất lượng không khí & mã màu đồng bộ giữa Web (TV3) và BI (TV4). |

---

### B. 3 Bảng Fact (`fact_*`) — Bảng sự kiện & số đo vật lý

| # | Tên bảng & Đường dẫn S3 | Grain (1 dòng = gì?) | Nguồn đầu vào & Điều kiện lọc | Khóa nối (`FK`) | Chỉ số đo chính (`Measures`) | Phục vụ Biểu đồ QuickSight |
|---|---|---|---|---|---|---|
| 1 | **`fact_history_pm25_weather`**<br>`gold/star_schema/fact_history_pm25_weather/`<br>*(Phân vùng theo `city_code`)* | 1 lần đo **PM2.5 theo giờ** tại 1 cảm biến/trạm, kèm 6 biến thời tiết cùng giờ | `silver_openaq_weather_history` (`/all/`)<br>`WHERE parameter = 'pm25'` *(476.716 dòng; BI lọc `weather_matched = true` khi phân tích thời tiết)* | `date_key`, `hour_key`, `station_id`, `city_key`, `tier_key` | `pm25_ugm3`, `temperature_2m`, `relative_humidity_2m`, `wind_speed_10m`, `wind_direction_10m`, `precipitation`, `surface_pressure`, `wind_bucket`, `rain_status`, `weather_matched` | **Sheet 1:** KPI Average/Peak PM2.5, Trendline, Top 10 trạm, tác động Gió và Mưa |
| 2 | **`fact_history_pm_daily_aqi`**<br>`gold/star_schema/fact_history_pm_daily_aqi/` | 1 **ngày đủ 24 giờ** × 1 cảm biến/trạm × 1 chất bụi (`pm25` hoặc `pm10`) đạt chuẩn US EPA | `silver_openaq_pm_daily_aqi` (`/all/`)<br>**`WHERE status = 'PASS'`** *(10.862 bản ghi đạt chuẩn, trong đó 6.098 ngày-trạm PM2.5)* | `date_key`, `city_key`, `station_id`, `tier_key` | `valid_hours` (`= 24`), `concentration_24h_truncated`, `aqi_subindex` | **Sheet 1:** KPI Clean Air Days / Unhealthy Days (%) và Biểu đồ Donut 5 mức US EPA |
| 3 | **`fact_daily_city_summary`**<br>`gold/star_schema/fact_daily_city_summary/` | 1 **thành phố × 1 ngày** (từ luồng vận hành AQICN hiện tại) | `gold_city_daily_summary` *(file `gold/city_daily_summary/` của Bảo)* | `date_key`, `city_key`, `tier_key` | `aqi_observation_count`, `aqi_mean`, `aqi_max`, `aqi_min`, `weather_observation_count`, `temperature_mean_c`, `humidity_mean_percent` | Snapshot tổng hợp ngày *(riêng Sheet 2 QuickSight đọc trực tiếp `gold_city_daily_summary` bằng Incremental Refresh hằng đêm lúc 00:45)* |

> **Ghi chú trung thực về mặt chuyên môn (theo bàn giao của Bảo):**
> - Trong `fact_daily_city_summary`, `aqi_mean` là **trung bình các lần quan trắc AQICN thu thập được trong ngày**, không phải AQI ngày chính thức 24h.
> - Trong `fact_history_pm_daily_aqi`, `aqi_subindex` là **chỉ số AQI thành phần PM2.5 / PM10 đạt chuẩn 24h đủ giờ (`status = 'PASS'`)** — chưa bao gồm các chất khí (O3, NO2, SO2, CO) và không phải AQI tổng hợp.

---

## 4. CHIẾN LƯỢC CẬP NHẬT DỮ LIỆU (REFRESH STRATEGY)

| Nhóm bảng | Tần suất cập nhật | Cách thực hiện |
|---|---|---|
| **4 Dim tĩnh** (`dim_city`, `dim_date`, `dim_time_slot`, `dim_aqi_category`) | **1 lần khi khởi tạo** | Chạy Athena `CTAS` 1 lần (`dim_date` dùng `CURRENT_DATE + INTERVAL '1' DAY` để mở rộng theo ngày chạy). |
| **Lịch sử `/all/`** (`dim_station`, `fact_history_pm25_weather`, `fact_history_pm_daily_aqi`) | **Theo đợt nạp lịch sử** | Khi TV2 cập nhật bản `/all/`, chỉ cần `DROP TABLE` 3 bảng này, xóa 3 thư mục con trong `gold/star_schema/`, chạy lại CTAS và bấm **Refresh now** trong QuickSight. |
| **Vận hành hằng ngày 5 thành phố** (`gold_city_daily_summary`) | **Tự động hằng ngày `00:45` VN** | Lambda `urban-aqi-gold` của TV2 chạy lúc `00:15`; QuickSight Dataset `Daily 5 Cities AQI` đọc trực tiếp `gold_city_daily_summary` bằng **Incremental Refresh** (cửa sổ lùi 3 ngày) lúc `00:45` hằng đêm. |
