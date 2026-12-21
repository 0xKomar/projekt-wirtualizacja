// Noise over time for the details view: 1 h, 6 h, 24 h or 7 days on a Chart.js chart.
// Each point is a time bucket with its average, min and max. Short ranges group
// the raw readings here, long ones use the hourly buckets from the backend.
// Hours -> bucket size in minutes (or hourly) and the step between time labels.
const RANGES = {
  1: { bucket: 1, step: 10 },
  6: { bucket: 5, step: 60 },
  24: { hourly: true, step: 240 },
  168: { hourly: true, step: 1440 },
};

let historyHours = 1;
let historyChart = null;
let historyPoints = [];
let historyRequest = 0;

// The API gives at most 1000 readings per call, newest first, so for a long
// range we ask again for the older part until everything is loaded.
async function fetchReadings(id, hours) {
  const from = new Date(Date.now() - hours * 3600 * 1000).toISOString();
  let url = `/api/devices/${id}/readings?from=${from}&limit=1000`;
  const all = [];
  for (let page = 0; page < 10; page++) {
    const readings = (await getJson(url)) || [];
    all.push(...readings);
    if (readings.length < 1000) {
      break;
    }
    const oldest = new Date(readings[readings.length - 1].measured_at);
    const before = new Date(oldest.getTime() - 1).toISOString();
    url = `/api/devices/${id}/readings?from=${from}&to=${before}&limit=1000`;
  }
  return all;
}

async function fetchPoints(id, hours) {
  if (RANGES[hours].hourly) {
    return fromHourly((await getJson(`/api/devices/${id}/readings/hourly?hours=${hours}`)) || []);
  }
  return toBuckets(await fetchReadings(id, hours), RANGES[hours].bucket);
}

function rangeLabel(hours) {
  return hours >= 48 ? `${hours / 24} d` : `${hours} h`;
}

// Time label on the x axis: the day for the 7 day range, the hour otherwise.
function tickLabel(value) {
  const date = new Date(value);
  if (RANGES[historyHours].step >= 1440) {
    return date.toLocaleDateString("en-GB", { weekday: "short", day: "numeric" });
  }
  return date.toLocaleTimeString("en-GB", { hour: "2-digit", minute: "2-digit" });
}

// A CSS variable from style.css as an rgba() color with the given opacity.
// The canvas does not understand CSS variables, so the browser paints one
// pixel in that color and we read it back.
function cssColor(name, alpha = 1) {
  const value = getComputedStyle(document.documentElement).getPropertyValue(name).trim();
  const context = document.createElement("canvas").getContext("2d", { willReadFrequently: true });
  context.fillStyle = value || "#888";
  context.fillRect(0, 0, 1, 1);
  const [r, g, b] = context.getImageData(0, 0, 1, 1).data;
  return `rgba(${r}, ${g}, ${b}, ${alpha})`;
}

// Vertical gradient in the noise level colors: green below 55 dB, yellow
// up to 70 dB, red above, placed by the chart's own dB axis.
function levelGradient(chart, alpha) {
  const { ctx, chartArea, scales } = chart;
  if (!chartArea) {
    return cssColor("--quiet", alpha); // First draw, the axes are not ready yet.
  }
  const gradient = ctx.createLinearGradient(0, chartArea.bottom, 0, chartArea.top);
  const at = (db) => {
    const share = (chartArea.bottom - scales.y.getPixelForValue(db)) / (chartArea.bottom - chartArea.top);
    return Math.min(1, Math.max(0, share));
  };
  const quiet = cssColor("--quiet", alpha);
  const medium = cssColor("--medium", alpha);
  const loud = cssColor("--loud", alpha);
  gradient.addColorStop(0, quiet);
  gradient.addColorStop(at(55), quiet);
  gradient.addColorStop(at(55), medium);
  gradient.addColorStop(at(70), medium);
  gradient.addColorStop(at(70), loud);
  gradient.addColorStop(1, loud);
  return gradient;
}

// Color of one value: green, yellow or red (for points and the tooltip).
function levelColor(db) {
  const level = noiseLevel({ online: true, last_reading: { db_avg: db } });
  return cssColor(`--${level}`);
}

// Dot on hover in the color of its own value, with a ring in the card color.
function hoverPoint(context) {
  return levelColor(context.parsed?.y ?? 0);
}

// Dashed lines at the 55 and 70 dB limits.
const limitLines = {
  id: "limitLines",
  beforeDatasetsDraw(chart) {
    const { ctx, chartArea, scales } = chart;
    ctx.save();
    ctx.setLineDash([4, 4]);
    ctx.lineWidth = 1;
    ctx.font = "11px system-ui, sans-serif";
    for (const [db, name] of [[55, "--medium"], [70, "--loud"]]) {
      const y = scales.y.getPixelForValue(db);
      if (y < chartArea.top || y > chartArea.bottom) {
        continue;
      }
      ctx.strokeStyle = cssColor(name, 0.7);
      ctx.beginPath();
      ctx.moveTo(chartArea.left, y);
      ctx.lineTo(chartArea.right, y);
      ctx.stroke();
      ctx.fillStyle = cssColor(name);
      ctx.fillText(`${db} dB`, chartArea.left + 4, y - 4);
    }
    ctx.restore();
  },
};

function drawChart() {
  const canvas = document.getElementById("history-chart");
  if (!canvas) {
    return;
  }
  if (historyChart) {
    historyChart.destroy();
  }
  const muted = cssColor("--muted");
  const grid = cssColor("--line");
  const card = cssColor("--color-base-100");
  const line = (key) => historyPoints.map((p) => ({ x: p.time, y: p[key] }));
  historyChart = new Chart(canvas, {
    type: "line",
    data: {
      datasets: [
        // Band from min to max and the average on top, both in the level colors.
        {
          label: "Max",
          data: line("max"),
          borderWidth: 0,
          pointRadius: 0,
          pointHoverRadius: 4,
          pointHoverBackgroundColor: hoverPoint,
          pointHoverBorderColor: card,
          pointHoverBorderWidth: 2,
        },
        {
          label: "Min",
          data: line("min"),
          borderWidth: 0,
          pointRadius: 0,
          pointHoverRadius: 4,
          pointHoverBackgroundColor: hoverPoint,
          pointHoverBorderColor: card,
          pointHoverBorderWidth: 2,
          fill: "-1",
          backgroundColor: (context) => levelGradient(context.chart, 0.18),
        },
        {
          label: "Average",
          data: line("avg"),
          borderColor: (context) => levelGradient(context.chart, 1),
          borderWidth: 2.5,
          pointRadius: 0,
          pointHoverRadius: 5,
          pointHoverBackgroundColor: hoverPoint,
          pointHoverBorderColor: card,
          pointHoverBorderWidth: 2,
          tension: 0.3,
        },
      ],
    },
    plugins: [limitLines],
    options: {
      animation: false,
      maintainAspectRatio: false,
      interaction: { mode: "index", intersect: false },
      plugins: {
        legend: { display: false },
        tooltip: {
          // Highest value on top: max, average, min.
          itemSort: (a, b) => b.parsed.y - a.parsed.y,
          callbacks: {
            title: (items) => new Date(items[0].parsed.x).toLocaleString("en-GB"),
            label: (item) => `${item.dataset.label}: ${item.parsed.y.toFixed(1)} dB`,
            labelColor: (item) => {
              const color = levelColor(item.parsed.y);
              return { borderColor: color, backgroundColor: color };
            },
          },
        },
      },
      scales: {
        x: {
          type: "linear",
          min: Date.now() - historyHours * 3600 * 1000,
          max: Date.now(),
          grid: { color: grid },
          border: { display: false },
          // Labels on round local times (14:00, 14:10..., midnight for days),
          // not wherever the range starts.
          afterBuildTicks: (axis) => {
            const step = RANGES[historyHours].step * 60 * 1000;
            const shift = new Date().getTimezoneOffset() * 60 * 1000;
            axis.ticks = [];
            for (let time = Math.ceil((axis.min - shift) / step) * step + shift; time <= axis.max; time += step) {
              axis.ticks.push({ value: time });
            }
          },
          ticks: {
            color: muted,
            callback: tickLabel,
          },
        },
        y: {
          title: { display: true, text: "dB", color: muted },
          grid: { color: grid },
          border: { display: false },
          ticks: { color: muted },
        },
      },
    },
  });
}

// One box: label, value and the level color for dB values.
function statBox(label, db) {
  const level = noiseLevel({ online: true, last_reading: { db_avg: db } });
  return `<div class="${level}"><small>${label}</small><strong>${db.toFixed(1)} dB</strong></div>`;
}

function showStats() {
  const box = document.getElementById("history-stats");
  if (historyPoints.length === 0) {
    box.innerHTML = '<p class="muted">No readings in this range</p>';
    return;
  }
  const stats = rangeStats(historyPoints);
  box.innerHTML = `
    ${statBox("Average", stats.avg)}
    ${statBox("Quietest", stats.min)}
    ${statBox("Loudest", stats.max)}
    <div><small>Readings</small><strong>${stats.count}</strong></div>`;
}

async function loadHistory() {
  const id = detailsId;
  const request = ++historyRequest;
  try {
    const points = await fetchPoints(id, historyHours);
    if (request !== historyRequest || id !== detailsId) {
      return; // A newer request or another view took over.
    }
    historyPoints = points;
    showStats();
    drawChart();
  } catch {
    // Backend down: keep the last chart.
  }
}

function setRange(hours) {
  historyHours = hours;
  for (const button of document.querySelectorAll(".ranges button")) {
    button.classList.toggle("tab-active", Number(button.dataset.hours) === hours);
  }
  loadHistory();
}

// Section with range buttons, stats and the chart.
function historySection() {
  const buttons = Object.keys(RANGES)
    .map((hours) => `<button type="button" class="tab" data-hours="${hours}" onclick="setRange(${hours})">${rangeLabel(hours)}</button>`)
    .join("");
  return `
    <section>
      <div class="section-head">
        <h3>${icon("audio-lines")}Noise over time</h3>
        <div class="ranges tabs tabs-box tabs-sm" role="tablist">${buttons}</div>
      </div>
      <div id="history-stats" class="range-stats"></div>
      <div class="chart"><canvas id="history-chart"></canvas></div>
      <div class="chart-legend">
        <span class="quiet">below 55 dB</span>
        <span class="medium">55-70 dB</span>
        <span class="loud">above 70 dB</span>
        <span class="note">line: average, band: min to max</span>
      </div>
    </section>`;
}

function stopHistory() {
  historyRequest++;
  if (historyChart) {
    historyChart.destroy();
    historyChart = null;
  }
}

// The chart reads its colors from CSS, so draw it again after a theme switch.
new MutationObserver(() => {
  if (historyChart) {
    drawChart();
  }
}).observe(document.documentElement, { attributes: true, attributeFilter: ["data-theme"] });
