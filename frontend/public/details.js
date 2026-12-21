// Sensor details: latest reading, noise over time (history.js), the sensor's
// events and a table of the recent readings.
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
  const status = device.online
    ? '<span class="badge badge-soft badge-success badge-sm"><span class="status status-success"></span>online</span>'
    : '<span class="badge badge-soft badge-sm level offline">offline</span>';
  return `
    <div class="details-head">
      <div>
        <h2>${escapeHtml(device.name)}</h2>
        <div class="meta">
          ${status}
          <span>${icon("map-pin")}${escapeHtml(device.location.name)},
            ${device.location.lat.toFixed(4)}, ${device.location.lon.toFixed(4)}</span>
          <span>${icon("clock")}${seen}</span>
        </div>
      </div>
      <div class="now ${level}">
        <span class="value">${reading ? reading.db_avg.toFixed(1) : "-"} <small>dB</small></span>
        <span class="muted">${reading ? `min ${reading.db_min.toFixed(1)}, max ${reading.db_max.toFixed(1)}` : "No readings yet"}</span>
      </div>
    </div>`;
}

// Event types from the backend and how they are shown.
const EVENT_TYPES = {
  noise_threshold: { label: "Too loud", level: "loud" },
  device_offline: { label: "Went offline", level: "offline" },
  device_online: { label: "Back online", level: "quiet" },
};

// "1 Dec, 14:05" in the browser's time zone.
function shortDate(isoTime) {
  return new Date(isoTime).toLocaleString("en-GB", {
    day: "numeric", month: "short", hour: "2-digit", minute: "2-digit",
  });
}

// With sensor names (id -> name) each event also links to its sensor.
function eventsList(events, names = null, empty = "No events yet") {
  if (events.length === 0) {
    return `<p class="muted">${empty}</p>`;
  }
  const rows = events
    .map((event) => {
      const type = EVENT_TYPES[event.type] || { label: event.type, level: "offline" };
      const action = event.acknowledged
        ? '<span class="muted">Acknowledged</span>'
        : `<button class="ack btn btn-xs btn-outline" data-id="${event.id}">${icon("check")}Acknowledge</button>`;
      const sensor = names
        ? `<a href="#/sensors/${event.device_id}">${escapeHtml(names[event.device_id] || `Sensor ${event.device_id}`)}</a>, `
        : "";
      return `
        <li class="${event.acknowledged ? "done" : ""}">
          <span class="badge badge-soft level ${type.level}">${escapeHtml(type.label)}</span>
          <div>
            <div>${escapeHtml(event.description || "")}</div>
            <small class="muted">${sensor}${shortDate(event.started_at)}</small>
          </div>
          ${action}
        </li>`;
    })
    .join("");
  return `<ul class="events">${rows}</ul>`;
}

// Marks an event as seen, then reloads the view with reload().
async function acknowledge(button, reload) {
  button.disabled = true;
  try {
    const res = await fetch(`/api/events/${button.dataset.id}`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ acknowledged: true }),
      signal: AbortSignal.timeout(5000),
    });
    if (!res.ok) {
      throw new Error(`HTTP ${res.status}`);
    }
    await reload();
  } catch {
    button.disabled = false;
    button.textContent = "Try again";
  }
}

function readingsTable(readings) {
  if (readings.length === 0) {
    return '<p class="muted">No readings yet</p>';
  }
  const rows = readings
    .map((reading) => `
      <tr>
        <td>${clockTime(reading.measured_at)}</td>
        <td><span class="badge badge-soft badge-sm level ${noiseLevel({ online: true, last_reading: reading })}">${reading.db_avg.toFixed(1)}</span></td>
        <td>${reading.db_min.toFixed(1)}</td>
        <td>${reading.db_max.toFixed(1)}</td>
      </tr>`)
    .join("");
  return `
    <table class="table table-sm">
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
    const [readings, events] = await Promise.all([
      getJson(`/api/devices/${id}/readings?limit=20`),
      getJson(`/api/events?device_id=${id}&limit=20`),
    ]);
    if (id !== detailsId) {
      return;
    }
    document.getElementById("details-info").innerHTML = detailsHeader(device);
    document.getElementById("details-events").innerHTML = eventsList(events || []);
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
      <h3>${icon("bell")}Events</h3>
      <div id="details-events"></div>
    </section>
    <section>
      <h3>${icon("activity")}Recent readings</h3>
      <div id="details-table"></div>
    </section>`;
  document.getElementById("details-events").addEventListener("click", (e) => {
    const button = e.target.closest("button.ack");
    if (button) {
      acknowledge(button, loadDetails);
    }
  });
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
