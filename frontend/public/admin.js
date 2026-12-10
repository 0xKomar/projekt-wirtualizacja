// Admin view (#/admin): add, change and delete locations, sensors and alert
// rules. A new sensor's key is shown once, the backend keeps only its hash.
let admin = { locations: [], devices: [], rules: [] };

// Sends JSON to the backend. A failed call throws an Error with a readable
// message (errorMessage in logic.js), so the form can show it.
async function sendJson(method, url, body, conflictHint) {
  const res = await fetch(url, {
    method,
    headers: body ? { "Content-Type": "application/json" } : {},
    body: body ? JSON.stringify(body) : undefined,
    signal: AbortSignal.timeout(5000),
  });
  const data = res.status === 204 ? null : await res.json().catch(() => null);
  if (!res.ok) {
    throw new Error(errorMessage(res.status, data, conflictHint));
  }
  return data;
}

// The line under each form: what went wrong or what was saved.
function showMessage(form, text, ok = false) {
  const message = form.nextElementSibling;
  message.textContent = text;
  message.className = `form-message ${ok ? "ok" : "error"}`;
  message.hidden = !text;
}

function rowButtons(kind, id) {
  return `
    <td class="actions">
      <button type="button" data-action="edit" data-kind="${kind}" data-id="${id}">Edit</button>
      <button type="button" data-action="delete" data-kind="${kind}" data-id="${id}">Delete</button>
    </td>`;
}

function table(headers, rows, empty) {
  if (rows.length === 0) {
    return `<p class="muted">${empty}</p>`;
  }
  return `
    <div class="table-wrap">
      <table class="admin-table">
        <thead><tr>${headers.map((h) => `<th>${h}</th>`).join("")}<th></th></tr></thead>
        <tbody>${rows.join("")}</tbody>
      </table>
    </div>`;
}

function renderAdmin() {
  const locationName = Object.fromEntries(admin.locations.map((l) => [l.id, l.name]));
  const deviceName = Object.fromEntries(admin.devices.map((d) => [d.id, d.name]));

  document.getElementById("admin-locations").innerHTML = table(
    ["Name", "Latitude", "Longitude", "Sensors"],
    admin.locations.map((location) => `
      <tr>
        <td>${escapeHtml(location.name)}</td>
        <td>${location.lat.toFixed(4)}</td>
        <td>${location.lon.toFixed(4)}</td>
        <td>${admin.devices.filter((d) => d.location.id === location.id).length}</td>
        ${rowButtons("location", location.id)}
      </tr>`),
    "No locations yet",
  );

  document.getElementById("admin-devices").innerHTML = table(
    ["Name", "Location", "Status"],
    admin.devices.map((device) => `
      <tr>
        <td><a href="#/sensors/${device.id}">${escapeHtml(device.name)}</a></td>
        <td>${escapeHtml(device.location.name)}</td>
        <td><span class="badge ${device.online ? "quiet" : "offline"}">${device.online ? "online" : "offline"}</span></td>
        ${rowButtons("device", device.id)}
      </tr>`),
    "No sensors yet",
  );

  document.getElementById("admin-rules").innerHTML = table(
    ["Name", "Sensor", "Condition", "On"],
    admin.rules.map((rule) => `
      <tr class="${rule.enabled ? "" : "off"}">
        <td>${escapeHtml(rule.name)}</td>
        <td>${rule.device_id ? escapeHtml(deviceName[rule.device_id] || `Sensor ${rule.device_id}`) : "All sensors"}</td>
        <td>${ruleCondition(rule)}</td>
        <td><input type="checkbox" data-action="toggle" data-id="${rule.id}" ${rule.enabled ? "checked" : ""}
          aria-label="Rule ${escapeHtml(rule.name)} enabled"></td>
        ${rowButtons("rule", rule.id)}
      </tr>`),
    "No alert rules yet",
  );

  // Choices in the forms follow the lists, the current choice stays.
  fillSelect(document.getElementById("device-form").location_id, admin.locations, "");
  fillSelect(document.getElementById("rule-form").device_id, admin.devices, '<option value="">All sensors</option>');
}

function fillSelect(select, items, first) {
  const chosen = select.value;
  select.innerHTML = first + items
    .map((item) => `<option value="${item.id}">${escapeHtml(item.name)}</option>`)
    .join("");
  if ([...select.options].some((option) => option.value === chosen)) {
    select.value = chosen;
  }
}

async function loadAdmin() {
  try {
    const [locations, devices, rules] = await Promise.all([
      getJson("/api/locations"),
      getJson("/api/devices"),
      getJson("/api/alert-rules"),
    ]);
    admin = { locations: locations || [], devices: devices || [], rules: rules || [] };
    renderAdmin();
  } catch (error) {
    document.getElementById("admin-locations").innerHTML =
      `<p class="muted">Could not load data (${escapeHtml(error.message)})</p>`;
  }
}

// One form per kind: empty it adds, after "Edit" it saves that item (PUT).
const ADMIN_FORMS = {
  location: {
    form: "location-form",
    url: "/api/locations",
    list: () => admin.locations,
    body: (f) => ({ name: f.name.value, lat: Number(f.lat.value), lon: Number(f.lon.value) }),
    fill: (f, item) => { f.name.value = item.name; f.lat.value = item.lat; f.lon.value = item.lon; },
    conflict: "Delete or move its sensors first",
  },
  device: {
    form: "device-form",
    url: "/api/devices",
    list: () => admin.devices,
    body: (f) => ({ name: f.name.value, location_id: Number(f.location_id.value) }),
    fill: (f, item) => { f.name.value = item.name; f.location_id.value = item.location.id; },
    conflict: "Its readings and events are kept, rename or move it instead",
  },
  rule: {
    form: "rule-form",
    url: "/api/alert-rules",
    list: () => admin.rules,
    body: (f) => ({
      name: f.name.value,
      device_id: f.device_id.value ? Number(f.device_id.value) : null,
      threshold_db: Number(f.threshold_db.value),
      min_duration_seconds: Number(f.min_duration_seconds.value),
      enabled: f.enabled.checked,
    }),
    fill: (f, item) => {
      f.name.value = item.name;
      f.device_id.value = item.device_id ?? "";
      f.threshold_db.value = item.threshold_db;
      f.min_duration_seconds.value = item.min_duration_seconds;
      f.enabled.checked = item.enabled;
    },
    conflict: "Turn it off instead",
  },
};

function startEdit(kind, id) {
  const config = ADMIN_FORMS[kind];
  const form = document.getElementById(config.form);
  const item = config.list().find((x) => x.id === id);
  form.reset();
  config.fill(form, item);
  form.dataset.editId = id;
  form.querySelector("[type=submit]").textContent = "Save";
  form.querySelector("[type=reset]").hidden = false;
  form.elements[0].focus();
}

async function deleteItem(kind, id) {
  const config = ADMIN_FORMS[kind];
  const form = document.getElementById(config.form);
  const item = config.list().find((x) => x.id === id);
  if (!confirm(`Delete "${item.name}"?`)) {
    return;
  }
  try {
    await sendJson("DELETE", `${config.url}/${id}`, null, config.conflict);
    showMessage(form, `Deleted "${item.name}"`, true);
    await loadAdmin();
  } catch (error) {
    showMessage(form, error.message);
  }
}

async function toggleRule(input) {
  const rule = admin.rules.find((x) => x.id === Number(input.dataset.id));
  const { id, ...fields } = rule;
  try {
    await sendJson("PUT", `/api/alert-rules/${id}`, { ...fields, enabled: input.checked });
  } catch (error) {
    input.checked = !input.checked;
    showMessage(document.getElementById("rule-form"), error.message);
  }
  await loadAdmin();
}

// The key of a new sensor, shown once with a copy button.
function showKey(device) {
  document.getElementById("device-key").innerHTML = `
    <p><strong>Key for "${escapeHtml(device.name)}"</strong>, shown only now. The sensor sends it in <code>X-Device-Key</code>.</p>
    <div class="key-row">
      <code id="device-key-value">${escapeHtml(device.key)}</code>
      <button type="button" data-action="copy-key">Copy</button>
      <button type="button" data-action="hide-key">Done</button>
    </div>`;
  document.getElementById("device-key").hidden = false;
}

// The clipboard API works only over HTTPS or on localhost, so the key is
// also selected for Ctrl+C.
async function copyKey(button) {
  const code = document.getElementById("device-key-value");
  getSelection().selectAllChildren(code);
  try {
    await navigator.clipboard.writeText(code.textContent);
    button.textContent = "Copied";
  } catch {
    button.textContent = "Selected, press Ctrl+C";
  }
}

for (const [kind, config] of Object.entries(ADMIN_FORMS)) {
  const form = document.getElementById(config.form);
  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    const id = form.dataset.editId;
    try {
      const saved = await sendJson(id ? "PUT" : "POST", id ? `${config.url}/${id}` : config.url, config.body(form));
      form.reset();
      showMessage(form, id ? `Saved "${saved.name}"` : `Added "${saved.name}"`, true);
      if (kind === "device" && !id) {
        showKey(saved);
      }
      await loadAdmin();
    } catch (error) {
      showMessage(form, error.message);
    }
  });
  form.addEventListener("reset", () => {
    delete form.dataset.editId;
    showMessage(form, "");
    form.querySelector("[type=submit]").textContent = "Add";
    form.querySelector("[type=reset]").hidden = true;
  });
}

document.getElementById("admin-view").addEventListener("click", async (e) => {
  const target = e.target.closest("[data-action]");
  const action = target?.dataset.action;
  if (action === "edit") {
    startEdit(target.dataset.kind, Number(target.dataset.id));
  } else if (action === "delete") {
    deleteItem(target.dataset.kind, Number(target.dataset.id));
  } else if (action === "toggle") {
    toggleRule(target);
  } else if (action === "copy-key") {
    copyKey(target);
  } else if (action === "hide-key") {
    document.getElementById("device-key").hidden = true;
  }
});

function openAdmin() {
  const view = document.getElementById("admin-view");
  if (view.hidden) {
    view.hidden = false;
    loadAdmin();
  }
}

function closeAdmin() {
  document.getElementById("admin-view").hidden = true;
  document.getElementById("device-key").hidden = true; // The key is never shown again.
}
