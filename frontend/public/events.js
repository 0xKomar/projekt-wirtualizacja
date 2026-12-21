// Events view (#/events): all events, newest first, filtered by sensor, type
// and time, 50 per page. Uses eventsList() and acknowledge() from details.js.
const EVENTS_PAGE = 50;
let eventsPage = 0;
let eventsTimer = null;
let eventsRequest = 0;

// Filters from the form as API parameters.
function eventsParams() {
  const form = document.getElementById("events-filters");
  // One extra event tells whether there is an older page.
  const params = new URLSearchParams({ limit: EVENTS_PAGE + 1, offset: eventsPage * EVENTS_PAGE });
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
    const older = (found || []).length > EVENTS_PAGE;
    const events = (found || []).slice(0, EVENTS_PAGE);
    const names = Object.fromEntries((devices || []).map((device) => [device.id, device.name]));
    fillSensorSelect(devices || []);
    list.innerHTML = eventsList(events, names, "No events match these filters");
    if (eventsPage > 0 || older) {
      list.insertAdjacentHTML("beforeend", `
        <div class="pager"><div class="join">
          <button type="button" class="btn btn-sm join-item" data-page="-1"${eventsPage > 0 ? "" : " disabled"}>Newer</button>
          <span class="btn btn-sm join-item no-animation">Page ${eventsPage + 1}</span>
          <button type="button" class="btn btn-sm join-item" data-page="1"${older ? "" : " disabled"}>Older</button>
        </div></div>`);
    }
    const first = eventsPage * EVENTS_PAGE + 1;
    const unseen = events.filter((event) => !event.acknowledged).length;
    document.getElementById("events-count").textContent = events.length === 0 ? "" :
      `${first}-${first + events.length - 1} shown, ${unseen} of them not acknowledged`;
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

// Any filter change starts again from the first page.
const eventsForm = document.getElementById("events-filters");
eventsForm.addEventListener("change", () => {
  eventsPage = 0;
  loadEvents();
});
eventsForm.addEventListener("reset", () => {
  eventsPage = 0;
  setTimeout(loadEvents); // After the browser has cleared the inputs.
});
document.getElementById("events-list").addEventListener("click", (e) => {
  const button = e.target.closest("button");
  if (button?.classList.contains("ack")) {
    acknowledge(button, loadEvents);
  } else if (button?.dataset.page) {
    eventsPage = Math.max(0, eventsPage + Number(button.dataset.page));
    document.getElementById("events-view").scrollTop = 0; // New page starts at the top.
    loadEvents();
  }
});
