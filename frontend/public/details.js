// Sensor details: latest reading, noise over time (history.js) and a table
// of the recent readings.
let detailsId = null;
let detailsTimer = null;
let historyTimer = null;

// "14:05:30" in the browser's time zone.
function clockTime(isoTime) {
  return new Date(isoTime).toLocaleTimeString("en-GB");
}

// GET from the backend, null on 404 so the view can say "not found".
async function getJson(url) {
  const res = await fetch(url, { cache: "no-store", signal: AbortSignal.timeout(5000) });
  if (res.status === 404) {
    return null;
  }
  if (!res.ok) {
    throw new Error(`HTTP ${res.status}`);
  }
  return res.json();
}

function detailsHeader(device) {
  const reading = device.last_reading;
  const level = noiseLevel(device);
  const seen = device.last_seen_at ? `last seen ${timeAgo(device.last_seen_at)}` : "never seen";
  return `
    <div class="details-head">
      <div>
        <h2>${escapeHtml(device.name)}</h2>
        <p class="muted">${escapeHtml(device.location.name)},
          ${device.location.lat.toFixed(4)}, ${device.location.lon.toFixed(4)}</p>
        <p class="muted">${device.online ? "Online" : "Offline"}, ${seen}</p>
      </div>
      <div class="now ${level}">
        <span class="value">${reading ? reading.db_avg.toFixed(1) : "-"} <small>dB</small></span>
        <span class="muted">${reading ? `min ${reading.db_min.toFixed(1)}, max ${reading.db_max.toFixed(1)}` : "No readings yet"}</span>
      </div>
    </div>`;
}

function readingsTable(readings) {
  if (readings.length === 0) {
    return '<p class="muted">No readings yet</p>';
  }
  const rows = readings
    .map((reading) => `
      <tr>
        <td>${clockTime(reading.measured_at)}</td>
        <td><span class="badge ${noiseLevel({ online: true, last_reading: reading })}">${reading.db_avg.toFixed(1)}</span></td>
        <td>${reading.db_min.toFixed(1)}</td>
        <td>${reading.db_max.toFixed(1)}</td>
      </tr>`)
    .join("");
  return `
    <table class="readings">
      <thead><tr><th>Time</th><th>Average</th><th>Min</th><th>Max</th></tr></thead>
      <tbody>${rows}</tbody>
    </table>`;
}

async function loadDetails() {
  const id = detailsId;
  const body = document.getElementById("details-body");
  try {
    const device = await getJson(`/api/devices/${id}`);
    if (id !== detailsId) {
      return; // The user already opened another view.
    }
    if (!device) {
      body.innerHTML = '<h2>Sensor not found</h2><p class="muted">It may have been removed.</p>';
      return;
    }
    const readings = await getJson(`/api/devices/${id}/readings?limit=20`);
    if (id !== detailsId) {
      return;
    }
    document.getElementById("details-info").innerHTML = detailsHeader(device);
    document.getElementById("details-table").innerHTML = readingsTable(readings || []);
  } catch {
    // Backend down: keep what is shown, the status badge says what is wrong.
  }
}

function openDetails(id) {
  if (id === detailsId) {
    return;
  }
  closeDetails();
  detailsId = id;
  document.getElementById("details").hidden = false;
  document.getElementById("details-body").innerHTML = `
    <section id="details-info"><p class="muted">Loading...</p></section>
    ${historySection()}
    <section>
      <h3>Recent readings</h3>
      <div id="details-table"></div>
    </section>`;
  loadDetails();
  detailsTimer = setInterval(loadDetails, 10000);
  setRange(historyHours);
  historyTimer = setInterval(loadHistory, 60000);
}

function closeDetails() {
  clearInterval(detailsTimer);
  clearInterval(historyTimer);
  stopHistory();
  detailsId = null;
  document.getElementById("details").hidden = true;
}
