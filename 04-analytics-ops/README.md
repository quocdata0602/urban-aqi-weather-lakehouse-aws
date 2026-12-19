# 04 — Analytics & Operations (TV4)

Phần phân tích dữ liệu tầng Vàng (Amazon Athena + Gold Star Schema), trực quan hóa (Amazon QuickSight) và giám sát vận hành (Amazon CloudWatch) triển khai tại vùng **Asia Pacific (Sydney) — `ap-southeast-2`**.

> **Lưu ý trước khi chạy:** thay `<AWS_ACCOUNT_ID>` bằng mã tài khoản AWS (12 chữ số) của bạn trong các tệp SQL và `cloudwatch-dashboard.json`.

## Cấu trúc thư mục

```text
04-analytics-ops/
├── README.md
├── athena/
│   ├── 01_create_tables.sql           # Tạo database và 4 External Tables đọc Silver (/all/) & Gold
│   ├── 02_build_gold_star_schema.sql  # Build vật lý 8 bảng Gold Star Schema (5 Dim + 3 Fact) bằng CTAS
│   ├── 03_analytics_queries.sql       # 9 câu truy vấn kiểm chứng và phân tích trên tầng Gold & Silver
│   └── GOLD_STAR_SCHEMA.md            # Đặc tả mô hình lược đồ hình sao (ERD, grain, chiến lược refresh)
├── quicksight/
│   ├── datasets.sql                   # 3 câu Custom SQL nạp 3 tập dữ liệu SPICE cho QuickSight
│   └── DASHBOARD_SPEC.md              # Đặc tả 2 trang Dashboard, KPI, bộ lọc, mã màu EPA & Incremental Refresh
└── monitoring/
    └── cloudwatch-dashboard.json      # Cấu hình 11 widget của CloudWatch Dashboard urban-aqi-pj-dashboard
```

## Thứ tự triển khai

1. **Amazon Athena (`athena/`):**
   - Thiết lập Query result location: `s3://urban-aqi-weather-lakehouse-<AWS_ACCOUNT_ID>/athena-results/`.
   - Chạy lần lượt các câu lệnh trong [01_create_tables.sql](./athena/01_create_tables.sql) để tạo database `urban_aqi_lakehouse` và 4 bảng nguồn (2 bảng lịch sử trỏ thẳng vào `silver/openaq_weather/all/` và `silver/openaq_pm_daily_aqi/all/` để không quét trùng `part2/`).
   - Chạy lần lượt 5 bảng Dimension trước và 3 bảng Fact sau trong [02_build_gold_star_schema.sql](./athena/02_build_gold_star_schema.sql) để xuất vật lý Parquet + Snappy vào `s3://urban-aqi-weather-lakehouse-<AWS_ACCOUNT_ID>/gold/star_schema/`.
   - Chạy [03_analytics_queries.sql](./athena/03_analytics_queries.sql) để kiểm chứng số lượng bản ghi và kết quả phân tích.

2. **Amazon QuickSight (`quicksight/`):**
   - Cấp quyền QuickSight truy cập Amazon Athena và bucket `urban-aqi-weather-lakehouse-<AWS_ACCOUNT_ID>` (kèm quyền ghi Athena Workgroup).
   - Tạo Data Source `Athena - Urban AQI` và nạp 3 tập dữ liệu SPICE từ [datasets.sql](./quicksight/datasets.sql).
   - Cấu hình **Incremental Refresh** cho dataset `Daily 5 Cities AQI` (cột `Date`, cửa sổ lùi 3 ngày, lịch chạy hằng ngày `00:45` giờ Việt Nam).
   - Dựng 2 trang Dashboard theo [DASHBOARD_SPEC.md](./quicksight/DASHBOARD_SPEC.md).

3. **Giám sát vận hành (`monitoring/`):**
   - Trong Amazon CloudWatch (`ap-southeast-2`), tạo dashboard tên `urban-aqi-pj-dashboard`.
   - Chọn **Actions → View/edit source**, dán nội dung [cloudwatch-dashboard.json](./monitoring/cloudwatch-dashboard.json), bấm **Update → Save** và chuyển múi giờ hiển thị sang **Local timezone (`UTC+07:00`)**.

## Kết quả kiểm chứng trên tập dữ liệu đầy đủ (`/all/`)

- **Gold Star Schema (`s3://.../gold/star_schema/`):**
  - 5 Dim: `dim_city` (`5`), `dim_date` (`1.096`), `dim_time_slot` (`24`), `dim_aqi_category` (`6`), `dim_station` (`41`).
  - 3 Fact: `fact_history_pm25_weather` (`476.716`), `fact_history_pm_daily_aqi` (`10.862`, trong đó `6.098` ngày-trạm PM2.5), `fact_daily_city_summary` (`12`).
- **Kết quả phân tích PM2.5 (trên `474.932` giờ đã ghép thời tiết):**
  - Hà Nội mùa khô/đông (`47,12–47,19 µg/m³`) cao gấp ~1,6 lần mùa mưa/hè (`29,51–30,08 µg/m³`).
  - Mùa khô Hà Nội cao hơn TP. Hồ Chí Minh khoảng `10 µg/m³` (`47,1–47,2` so với `35,59–38,18 µg/m³`); mùa mưa hai thành phố tương đương nhau (`28,1–28,7` vs `29,5–30,1 µg/m³`).
- **Vận hành & Ngân sách:**
  - CloudWatch `urban-aqi-pj-dashboard` (11 widget): 4 hàm Lambda không phát sinh lỗi (`Errors = 0`), `urban-aqi-ingestion-dlq-alarm` ở trạng thái `OK`.
  - AWS Budgets: `Gioi-han-20-USD` (`$0.00` thực tế / `$0.02` dự báo) và `My Monthly Cost Budget` (`$0.06` thực tế / `$0.08` dự báo) đều ở trạng thái `OK`. Riêng Amazon QuickSight tính phí theo người dùng (`$24/tháng` cho Author, `$40/tháng` cho Author Pro) — cần hủy đăng ký ngay sau khi hoàn tất đánh giá.
