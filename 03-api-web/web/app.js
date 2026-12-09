(function () {
  const config = window.APP_CONFIG || {};
  const API_BASE_URL = String(config.API_BASE_URL || "").replace(/\/+$/, "");
  let selectedCity = config.DEFAULT_CITY || "hanoi";
  let aqiChart = null;

  const el = {
    configWarning: document.getElementById("configWarning"),
    errorBanner: document.getElementById("errorBanner"),
    latencyBadge: document.getElementById("latencyBadge"),
    refreshBtn: document.getElementById("refreshBtn"),
    cityButtons: Array.from(document.querySelectorAll(".city-btn")),
    cityTitle: document.getElementById("cityTitle"),
    stationInfo: document.getElementById("stationInfo"),
    aqiBox: document.getElementById("aqiBox"),
    aqiValue: document.getElementById("aqiValue"),
    aqiLevelBadge: document.getElementById("aqiLevelBadge"),
    adviceBox: document.getElementById("adviceBox"),
    adviceText: document.getElementById("adviceText"),
    observedAt: document.getElementById("observedAt"),
    updatedAt: document.getElementById("updatedAt"),
    valPm25: document.getElementById("valPm25"),
    valPm10: document.getElementById("valPm10"),
    valO3: document.getElementById("valO3"),
    valNo2: document.getElementById("valNo2"),
    valSo2: document.getElementById("valSo2"),
    valCo: document.getElementById("valCo"),
    valTemp: document.getElementById("valTemp"),
    valHumidity: document.getElementById("valHumidity"),
    valWindSpeed: document.getElementById("valWindSpeed"),
    valWindDir: document.getElementById("valWindDir"),
    valPrecip: document.getElementById("valPrecip"),
    valPressure: document.getElementById("valPressure"),
    historyCount: document.getElementById("historyCount"),
    chartCanvas: document.getElementById("aqiHistoryChart"),
    chartEmptyState: document.getElementById("chartEmptyState"),
    comparisonBody: document.getElementById("comparisonBody"),
  };

  function isValidNumber(value) {
    return value !== null && value !== undefined && value !== "" && Number.isFinite(Number(value));
  }

  function formatNumber(value, suffix = "", digits = 1) {
    if (!isValidNumber(value)) {
      return "--";
    }
    const num = Number(value);
    const formatted = Number.isInteger(num) ? String(num) : num.toFixed(digits);
    return suffix ? `${formatted} ${suffix}` : formatted;
  }

  function formatWindDirection(deg) {
    if (!isValidNumber(deg)) {
      return "--";
    }
    const num = ((Number(deg) % 360) + 360) % 360;
    const dirs = ["B", "ĐB", "Đ", "ĐN", "N", "TN", "T", "TB"];
    const idx = Math.round(num / 45) % 8;
    return `${Math.round(num)}° (${dirs[idx]})`;
  }

  function formatTimeVN(isoStr) {
    if (!isoStr) {
      return "--";
    }
    const date = new Date(isoStr);
    if (Number.isNaN(date.getTime())) {
      return isoStr;
    }
    return date.toLocaleString("vi-VN", {
      timeZone: "Asia/Ho_Chi_Minh",
      day: "2-digit",
      month: "2-digit",
      hour: "2-digit",
      minute: "2-digit",
    });
  }

  function formatHourLabel(isoStr) {
    if (!isoStr) {
      return "--";
    }
    const date = new Date(isoStr);
    if (Number.isNaN(date.getTime())) {
      return isoStr.slice(11, 16) || isoStr;
    }
    return date.toLocaleTimeString("vi-VN", {
      timeZone: "Asia/Ho_Chi_Minh",
      hour: "2-digit",
      minute: "2-digit",
    });
  }

  function showError(message) {
    el.errorBanner.textContent = message;
    el.errorBanner.classList.remove("hidden");
  }

  function clearError() {
    el.errorBanner.textContent = "";
    el.errorBanner.classList.add("hidden");
  }

  function setActiveCityButtons(city) {
    el.cityButtons.forEach((btn) => {
      btn.classList.toggle("active", btn.dataset.city === city);
    });
  }

  function renderCityDetail(payload) {
    const current = payload.current || {};
    const epa = current.epa || {
      label_vi: "Chưa có dữ liệu",
      color: "#9CA3AF",
      text_color: "#111827",
      advice: "Chưa có dữ liệu quan trắc.",
    };

    el.cityTitle.textContent = payload.city_name || current.city_name || payload.city || "--";
    const stationName = current.station_name || "--";
    const stationId = current.station_id ? ` (#${current.station_id})` : "";
    el.stationInfo.textContent = `Trạm quan trắc: ${stationName}${stationId}`;

    el.aqiValue.textContent = formatNumber(current.aqi, "", 0);
    el.aqiLevelBadge.textContent = epa.label_vi;
    el.aqiBox.style.backgroundColor = epa.color;
    el.aqiBox.style.color = epa.text_color;

    el.adviceText.textContent = epa.advice;
    el.adviceBox.style.borderLeftColor = epa.color;

    el.observedAt.textContent = formatTimeVN(current.aqi_time || current.timestamp);
    el.updatedAt.textContent = formatTimeVN(payload.updated_at || current.updated_at);

    el.valPm25.textContent = formatNumber(current.pm25_aqi, "", 0);
    el.valPm10.textContent = formatNumber(current.pm10_aqi, "", 0);
    el.valO3.textContent = formatNumber(current.o3_aqi, "", 1);
    el.valNo2.textContent = formatNumber(current.no2_aqi, "", 1);
    el.valSo2.textContent = formatNumber(current.so2_aqi, "", 1);
    el.valCo.textContent = formatNumber(current.co_aqi, "", 1);

    el.valTemp.textContent = formatNumber(current.temperature_2m, "°C", 1);
    el.valHumidity.textContent = formatNumber(current.relative_humidity_2m, "%", 0);
    el.valWindSpeed.textContent = formatNumber(current.wind_speed_10m, "km/h", 1);
    el.valWindDir.textContent = formatWindDirection(current.wind_direction_10m);
    el.valPrecip.textContent = formatNumber(current.precipitation, "mm", 1);
    el.valPressure.textContent = formatNumber(current.surface_pressure, "hPa", 1);

    renderHistoryChart(payload.history_24h || []);
  }

  function renderHistoryChart(history) {
    el.historyCount.textContent = `${history.length} mốc dữ liệu`;

    if (!history.length) {
      el.chartEmptyState.classList.remove("hidden");
      if (aqiChart) {
        aqiChart.destroy();
        aqiChart = null;
      }
      return;
    }

    el.chartEmptyState.classList.add("hidden");

    const labels = history.map((item) => formatHourLabel(item.timestamp));
    const values = history.map((item) => (isValidNumber(item.aqi) ? Number(item.aqi) : null));
    const pointColors = history.map((item) => (item.epa && item.epa.color ? item.epa.color : "#1d4ed8"));

    if (aqiChart) {
      aqiChart.destroy();
    }

    if (typeof window.Chart !== "function") {
      showError("Không tải được thư viện Chart.js từ CDN. Vui lòng kiểm tra kết nối mạng.");
      return;
    }

    aqiChart = new window.Chart(el.chartCanvas, {
      type: "line",
      data: {
        labels,
        datasets: [
          {
            label: "AQI (US EPA)",
            data: values,
            borderColor: "#1d4ed8",
            backgroundColor: "rgba(29, 78, 216, 0.1)",
            borderWidth: 2.5,
            tension: 0.3,
            fill: true,
            pointRadius: 5,
            pointHoverRadius: 7,
            pointBackgroundColor: pointColors,
            pointBorderColor: "#0f172a",
            pointBorderWidth: 1,
          },
        ],
      },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        interaction: { mode: "index", intersect: false },
        plugins: {
          legend: { display: false },
          tooltip: {
            callbacks: {
              afterBody: (items) => {
                const idx = items[0] ? items[0].dataIndex : -1;
                const row = history[idx];
                if (!row) return [];
                const level = row.epa ? row.epa.label_vi : "--";
                return [
                  `Mức: ${level}`,
                  `PM2.5 AQI: ${formatNumber(row.pm25_aqi, "", 0)}`,
                  `Nhiệt độ: ${formatNumber(row.temperature_2m, "°C", 1)}`,
                  `Độ ẩm: ${formatNumber(row.relative_humidity_2m, "%", 0)}`,
                ];
              },
            },
          },
        },
        scales: {
          y: {
            beginAtZero: true,
            title: { display: true, text: "Chỉ số AQI" },
            grid: { color: "#e2e8f0" },
          },
          x: {
            grid: { display: false },
          },
        },
      },
    });
  }

  function renderComparisonTable(cities) {
    if (!cities || !cities.length) {
      el.comparisonBody.innerHTML =
        '<tr><td colspan="8" class="muted text-center">Chưa có dữ liệu tổng hợp 5 thành phố.</td></tr>';
      return;
    }

    el.comparisonBody.innerHTML = "";
    cities.forEach((item) => {
      const epa = item.epa || { label_vi: "--", color: "#9CA3AF", text_color: "#111827" };
      const tr = document.createElement("tr");
      if (item.city === selectedCity) {
        tr.classList.add("selected-row");
      }

      tr.innerHTML = `
        <td><strong>${escapeHtml(item.city_name || item.city)}</strong></td>
        <td><strong>${formatNumber(item.aqi, "", 0)}</strong></td>
        <td>
          <span class="epa-pill" style="background:${epa.color};color:${epa.text_color}">
            ${escapeHtml(epa.label_vi)}
          </span>
        </td>
        <td>${formatNumber(item.pm25_aqi, "", 0)}</td>
        <td>${formatNumber(item.temperature_2m, "°C", 1)}</td>
        <td>${formatNumber(item.relative_humidity_2m, "%", 0)}</td>
        <td>${formatNumber(item.wind_speed_10m, "km/h", 1)}</td>
        <td>${escapeHtml(formatTimeVN(item.aqi_time || item.timestamp))}</td>
      `;

      tr.addEventListener("click", () => {
        if (item.city && item.city !== selectedCity) {
          selectedCity = item.city;
          loadDashboard();
        }
      });

      el.comparisonBody.appendChild(tr);
    });
  }

  function escapeHtml(text) {
    return String(text ?? "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  async function fetchJson(url) {
    const response = await fetch(url, { headers: { Accept: "application/json" } });
    const data = await response.json().catch(() => ({}));
    if (!response.ok) {
      throw new Error(data.error || `API trả về lỗi HTTP ${response.status}`);
    }
    return data;
  }

  async function loadDashboard() {
    setActiveCityButtons(selectedCity);
    clearError();

    if (!API_BASE_URL || API_BASE_URL.includes("REPLACE_WITH_YOUR_API_ID")) {
      el.configWarning.classList.remove("hidden");
      el.latencyBadge.textContent = "Chưa cấu hình API";
      return;
    }

    el.configWarning.classList.add("hidden");
    el.latencyBadge.textContent = "Đang tải...";
    const clientStart = performance.now();

    try {
      const [cityPayload, allPayload] = await Promise.all([
        fetchJson(`${API_BASE_URL}/aqi?city=${encodeURIComponent(selectedCity)}`),
        fetchJson(`${API_BASE_URL}/aqi?city=all`),
      ]);

      const totalMs = Math.round(performance.now() - clientStart);
      const lambdaMs = cityPayload.latency_ms ?? "--";
      el.latencyBadge.textContent = `Lambda ${lambdaMs} ms · Tổng ${totalMs} ms`;

      renderCityDetail(cityPayload);
      renderComparisonTable(allPayload.cities || []);
    } catch (err) {
      el.latencyBadge.textContent = "Lỗi kết nối";
      showError(`Không thể tải dữ liệu từ API: ${err.message}. Kiểm tra Invoke URL và cấu hình CORS trên API Gateway.`);
    }
  }

  el.cityButtons.forEach((btn) => {
    btn.addEventListener("click", () => {
      const city = btn.dataset.city;
      if (city && city !== selectedCity) {
        selectedCity = city;
        loadDashboard();
      }
    });
  });

  el.refreshBtn.addEventListener("click", () => {
    loadDashboard();
  });

  document.addEventListener("DOMContentLoaded", () => {
    loadDashboard();
  });
})();
