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

// A color from style.css ("#6b7280") as rgba with the given opacity,
// because the canvas does not understand CSS variables.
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

function cssColor(name, alpha = 1) {
  const hex = getComputedStyle(document.documentElement).getPropertyValue(name).trim();
  const [r, g, b] = [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16));
  return `rgba(${r}, ${g}, ${b}, ${alpha})`;
}

function drawChart() {
  const canvas = document.getElementById("history-chart");
  if (!canvas) {
    return;
  }
  if (historyChart) {
    historyChart.destroy();
  }
  const text = cssColor("--text");
  const muted = cssColor("--muted");
  const grid = cssColor("--text", 0.08);
  const line = (key) => historyPoints.map((p) => ({ x: p.time, y: p[key] }));
  historyChart = new Chart(canvas, {
    type: "line",
    data: {
      datasets: [
        // Gray band from min to max, the average as a line on top.
        { label: "Max", data: line("max"), borderWidth: 0, pointRadius: 0 },
        {
          label: "Min",
          data: line("min"),
          borderWidth: 0,
          pointRadius: 0,
          fill: "-1",
          backgroundColor: cssColor("--muted", 0.22),
        },
        {
          label: "Average",
          data: line("avg"),
          borderColor: text,
          borderWidth: 2,
          pointRadius: 0,
          tension: 0.25,
        },
      ],
    },
    options: {
      animation: false,
      maintainAspectRatio: false,
      interaction: { mode: "index", intersect: false },
      plugins: {
        legend: { display: false },
        tooltip: {
          callbacks: {
            title: (items) => new Date(items[0].parsed.x).toLocaleString("en-GB"),
            label: (item) => `${item.dataset.label}: ${item.parsed.y.toFixed(1)} dB`,
          },
        },
      },
      scales: {
        x: {
          type: "linear",
          min: Date.now() - historyHours * 3600 * 1000,
          max: Date.now(),
          grid: { color: grid },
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
          ticks: { color: muted },
        },
      },
    },
  });
}

function showStats() {
  const box = document.getElementById("history-stats");
  if (historyPoints.length === 0) {
    box.innerHTML = '<p class="muted">No readings in this range</p>';
    return;
  }
  const stats = rangeStats(historyPoints);
  box.innerHTML = `
    <span><small>Average</small>${stats.avg.toFixed(1)} dB</span>
    <span><small>Quietest</small>${stats.min.toFixed(1)} dB</span>
    <span><small>Loudest</small>${stats.max.toFixed(1)} dB</span>
    <span><small>Readings</small>${stats.count}</span>`;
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
    button.classList.toggle("active", Number(button.dataset.hours) === hours);
  }
  loadHistory();
}

// Section with range buttons, stats and the chart.
function historySection() {
  const buttons = Object.keys(RANGES)
    .map((hours) => `<button type="button" data-hours="${hours}" onclick="setRange(${hours})">${rangeLabel(hours)}</button>`)
    .join("");
  return `
    <section>
      <div class="section-head">
        <h3>Noise over time</h3>
        <div class="ranges">${buttons}</div>
      </div>
      <div id="history-stats" class="stats"></div>
      <div class="chart"><canvas id="history-chart"></canvas></div>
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
