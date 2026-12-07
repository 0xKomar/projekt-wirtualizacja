// Events view (#/events): all events, newest first, filtered by sensor, type
// and time. Uses eventsList() and acknowledge() from details.js.
const EVENTS_STEP = 50;
let eventsLimit = EVENTS_STEP;
let eventsTimer = null;
let eventsRequest = 0;

// Filters from the form as API parameters.
function eventsParams() {
  const form = document.getElementById("events-filters");
  const params = new URLSearchParams({ limit: eventsLimit });
  if (form.device.value) {
    params.set("device_id", form.device.value);
  }
  if (form.type.value) {
    params.set("type", form.type.value);
  }
  // The inputs are local time, the API wants ISO with an offset.
  if (form.from.value) {
    params.set("from", new Date(form.from.value).toISOString());
  }
  if (form.to.value) {
    params.set("to", new Date(form.to.value).toISOString());
  }
  return params;
}

// Keeps the chosen sensor when the list is refreshed.
function fillSensorSelect(devices) {
  const select = document.getElementById("events-filters").device;
  const chosen = select.value;
  select.innerHTML = '<option value="">All sensors</option>' + devices
    .map((device) => `<option value="${device.id}">${escapeHtml(device.name)}</option>`)
    .join("");
  select.value = chosen;
}

async function loadEvents() {
  const request = ++eventsRequest;
  const list = document.getElementById("events-list");
  const form = document.getElementById("events-filters");
  if (form.from.value && form.to.value && form.from.value > form.to.value) {
    list.innerHTML = '<p class="muted">"From" must be before "To"</p>';
    document.getElementById("events-count").textContent = "";
    return;
  }
  try {
    const [devices, found] = await Promise.all([
      getJson("/api/devices"),
      getJson(`/api/events?${eventsParams()}`),
    ]);
    if (request !== eventsRequest) {
      return; // Filters changed while waiting, a newer request is on its way.
    }
    const events = found || [];
    const names = Object.fromEntries((devices || []).map((device) => [device.id, device.name]));
    fillSensorSelect(devices || []);
    list.innerHTML = eventsList(events, names, "No events match these filters");
    const more = events.length === eventsLimit && eventsLimit < 1000;
    if (more) {
      list.insertAdjacentHTML("beforeend", '<button class="more-events" type="button">Show more</button>');
    }
    const unseen = events.filter((event) => !event.acknowledged).length;
    document.getElementById("events-count").textContent =
      `${events.length}${more ? "+" : ""} shown, ${unseen} not acknowledged`;
  } catch (error) {
    if (request === eventsRequest) {
      list.innerHTML = `<p class="muted">Could not load events (${escapeHtml(error.message)})</p>`;
    }
  }
}

function openEvents() {
  const view = document.getElementById("events-view");
  if (!view.hidden) {
    return;
  }
  view.hidden = false;
  loadEvents();
  eventsTimer = setInterval(loadEvents, 10000);
}

function closeEvents() {
  clearInterval(eventsTimer);
  document.getElementById("events-view").hidden = true;
}

// Any filter change starts again from the first EVENTS_STEP events.
const eventsForm = document.getElementById("events-filters");
eventsForm.addEventListener("change", () => {
  eventsLimit = EVENTS_STEP;
  loadEvents();
});
eventsForm.addEventListener("reset", () => {
  eventsLimit = EVENTS_STEP;
  setTimeout(loadEvents); // After the browser has cleared the inputs.
});
document.getElementById("events-list").addEventListener("click", (e) => {
  const button = e.target.closest("button");
  if (button?.classList.contains("ack")) {
    acknowledge(button, loadEvents);
  } else if (button?.classList.contains("more-events")) {
    eventsLimit = Math.min(eventsLimit + EVENTS_STEP, 1000);
    loadEvents();
  }
});
