// Noise over time for the details view: 1 h, 6 h or 24 h on a Chart.js chart.
// Readings are grouped into time buckets, each with its average, min and max.
// Hours -> bucket size and the step between time labels, in minutes.
const RANGES = {
  1: { bucket: 1, step: 10 },
  6: { bucket: 5, step: 60 },
  24: { bucket: 15, step: 240 },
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

// Readings -> one point per bucket, oldest first. A plain mean of the dB
// values, which is good enough to show the trend.
function toBuckets(readings, minutes) {
  const size = minutes * 60 * 1000;
  const buckets = new Map();
  for (const reading of readings) {
    const start = Math.floor(new Date(reading.measured_at).getTime() / size) * size;
    const bucket = buckets.get(start) || { time: start, sum: 0, count: 0, min: Infinity, max: -Infinity };
    bucket.sum += reading.db_avg;
    bucket.count += 1;
    bucket.min = Math.min(bucket.min, reading.db_min);
    bucket.max = Math.max(bucket.max, reading.db_max);
    buckets.set(start, bucket);
  }
  return [...buckets.values()]
    .sort((a, b) => a.time - b.time)
    .map((b) => ({ time: b.time, avg: b.sum / b.count, min: b.min, max: b.max, count: b.count }));
}

// Average, quietest and loudest over the whole range.
function rangeStats(points) {
  const count = points.reduce((total, p) => total + p.count, 0);
  const sum = points.reduce((total, p) => total + p.avg * p.count, 0);
  return {
    avg: sum / count,
    min: Math.min(...points.map((p) => p.min)),
    max: Math.max(...points.map((p) => p.max)),
    count,
  };
}

// A color from style.css ("#6b7280") as rgba with the given opacity,
// because the canvas does not understand CSS variables.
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
          // Labels on round times (14:00, 14:10...), not wherever the range starts.
          afterBuildTicks: (axis) => {
            const step = RANGES[historyHours].step * 60 * 1000;
            axis.ticks = [];
            for (let time = Math.ceil(axis.min / step) * step; time <= axis.max; time += step) {
              axis.ticks.push({ value: time });
            }
          },
          ticks: {
            color: muted,
            callback: (value) => new Date(value).toLocaleTimeString("en-GB", { hour: "2-digit", minute: "2-digit" }),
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
    const readings = await fetchReadings(id, historyHours);
    if (request !== historyRequest || id !== detailsId) {
      return; // A newer request or another view took over.
    }
    historyPoints = toBuckets(readings, RANGES[historyHours].bucket);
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
    .map((hours) => `<button type="button" data-hours="${hours}" onclick="setRange(${hours})">${hours} h</button>`)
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
