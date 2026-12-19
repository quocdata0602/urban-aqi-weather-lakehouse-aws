# Đặc tả Bảng điều khiển Amazon QuickSight (`Urban AQI & Weather BI Dashboard`)

- **Region:** `ap-southeast-2` (Sydney)
- **Data Source:** `Athena - Urban AQI` (`primary` workgroup, database `urban_aqi_lakehouse`)
- **Theme:** `Rainier`
- **Nguồn truy vấn 3 tập dữ liệu SPICE:** xem [datasets.sql](./datasets.sql)

---

## 1. Cấu hình 3 tập dữ liệu SPICE và lịch cập nhật

| Dataset SPICE | Nguồn dữ liệu | Phạm vi | Cơ chế làm mới |
|---|---|---|---|
| `Hourly PM2.5 and Weather` | `fact_history_pm25_weather` + 5 bảng `dim_*` | 476.716 dòng PM2.5 (31 trạm Hà Nội + 2 trạm TP. Hồ Chí Minh) | Thủ công (**Refresh now**) khi có đợt nạp lịch sử mới |
| `Daily EPA AQI Tiers` | `fact_history_pm_daily_aqi` (`parameter = 'pm25'`) + `dim_*` | 6.098 ngày-trạm đạt chuẩn 24 giờ (`status = PASS`) | Thủ công (**Refresh now**) khi có đợt nạp lịch sử mới |
| `Daily 5 Cities AQI` | Đọc trực tiếp `gold_city_daily_summary` + `dim_city` | Tích lũy hằng ngày 5 thành phố từ `07/12/2026` trở đi | **Incremental Refresh** theo cột `Date`, cửa sổ lùi **3 ngày**, chạy tự động hằng ngày lúc **00:45 giờ Việt Nam** (`Asia/Ho_Chi_Minh`) |

---

## 2. Trang 1 — `Historical PM2.5 Analysis (2024–2026)`

- **Bộ lọc dùng chung (Cross-dataset Controls):** `City`, `Station` (*Show relevant values only* theo `City`), `Season`, `Date` (khoảng `A → B`), và nút `View By` (Parameter `pViewBy` với 4 giá trị `Year`, `Month`, `Week`, `Day`).
- **Trường tính toán `Time Period` cho trục thời gian linh hoạt:**
  ```text
  ifelse(
    ${pViewBy} = 'Year',  truncDate('YYYY', {Date}),
    ${pViewBy} = 'Month', truncDate('MM',   {Date}),
    ${pViewBy} = 'Week',  truncDate('WK',   {Date}),
    truncDate('DD', {Date})
  )
  ```
- **Hàng 1 — 4 thẻ chỉ số chính (KPI):**
  1. `Average PM2.5 (µg/m³)` — `AVG({PM2.5})`
  2. `Peak PM2.5 (µg/m³)` — `MAX({PM2.5})`
  3. `Clean Air Days (%)` — `AVG({Clean Air Day})` (định dạng `%`, `Daily AQI <= 50`)
  4. `Unhealthy Days (%)` — `AVG({Unhealthy Day})` (định dạng `%`, `Daily AQI > 100`)
- **Hàng 2:**
  - *Trái (65%):* Biểu đồ đường xu hướng PM2.5 theo `Time Period`, gắn 2 đường tham chiếu ngang: ngưỡng 24h WHO (`15 µg/m³`, `#10B981`) và ngưỡng US EPA (`35,4 µg/m³`, `#EF4444`).
  - *Phải (35%):* Biểu đồ Donut phân bố 5 mức chất lượng không khí chuẩn US EPA (trên 6.098 ngày-trạm PM2.5).
- **Hàng 3:**
  - *Trái (33%):* Xếp hạng Top 10 trạm đo có PM2.5 trung bình cao nhất (Horizontal Bar Chart).
  - *Giữa (33%):* Tác động của tốc độ gió lên PM2.5 (lọc `Weather Matched = 1`, 4 mức từ `Calm` đến `Strong`).
  - *Phải (34%):* Tác động của lượng mưa lên PM2.5 (lọc `Weather Matched = 1`, 3 mức `No Rain`, `Light Rain`, `Heavy Rain`).

---

## 3. Trang 2 — `5-City Daily Air Quality Tracker`

- **Bộ lọc:** `Date`, `Region`, `City` (*Show relevant values only* theo `Region`).
- **Hàng 1 — 4 thẻ chỉ số chính thuần AQI:**
  1. `Average AQI` — `AVG({Average AQI})`
  2. `Peak AQI (Max)` — `MAX({Max AQI})`
  3. `Lowest AQI (Min)` — `MIN({Min AQI})`
  4. `Unhealthy Days (%)` — `AVG({Unhealthy City-Day})` (định dạng `%`, `Average AQI > 100`)
- **Hàng 2:**
  - *Trái (60%):* Biểu đồ đường xu hướng `Average AQI` hằng ngày của 5 thành phố (đường tham chiếu ngang `50` và `100`).
  - *Phải (40%):* Biểu đồ thanh ngang biên độ dao động `Min AQI`, `Average AQI`, `Max AQI` theo từng thành phố.
- **Hàng 3:**
  - *Trái (40%):* Biểu đồ cột so sánh `Average AQI` theo 3 miền (`North`, `Central`, `South`).
  - *Phải (60%):* Bảng điểm hằng ngày (`Daily AQI Scorecard`: `Date`, `City`, `Region`, `Min AQI`, `Average AQI`, `Max AQI`, `Air Quality Level`) có tô màu có điều kiện (Conditional Formatting) theo cột `Average AQI`.

---

## 4. Bảng mã màu chuẩn US EPA dùng thống nhất trên cả 2 trang

| Mức chất lượng không khí | Khoảng AQI | Mã màu HEX |
|---|---|---|
| `1. Good` | `0 – 50` | `#00C853` |
| `2. Moderate` | `51 – 100` | `#FACC15` |
| `3. Unhealthy for Sensitive Groups` | `101 – 150` | `#FF7E00` |
| `4. Unhealthy` | `151 – 200` | `#EF4444` |
| `5. Very Unhealthy` | `201 – 300` | `#8F3F97` |
| `6. Hazardous` | `> 300` | `#7E0023` |
