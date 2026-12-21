// Plain functions without the page (no DOM, no fetch), shared by the views
// and tested with node --test (tests/logic.test.js).

// Text from the API for innerHTML templates. Quotes are encoded too, so it is
// also safe inside a quoted attribute like aria-label="...".
const HTML_CODES = { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" };
function escapeHtml(text) {
  return String(text ?? "").replace(/[&<>"']/g, (char) => HTML_CODES[char]);
}

// Level from the latest average: below 55 quiet, 55-70 medium, above 70 loud.
// The name is also the CSS class that gives the color.
function noiseLevel(device) {
  if (!device.online || !device.last_reading) {
    return "offline";
  }
  const value = device.last_reading.db_avg;
  if (value < 55) {
    return "quiet";
  }
  if (value <= 70) {
    return "medium";
  }
  return "loud";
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

// Hourly buckets from the API (GET /api/devices/{id}/readings/hourly) as the
// same points that toBuckets() makes.
function fromHourly(hours) {
  return hours.map((h) => ({ time: Date.parse(h.hour), avg: h.db_avg, min: h.db_min, max: h.db_max, count: h.count }));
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

// Readable text for a failed API call. The backend answers {"detail": "..."};
// a 409 means the item is still used, which gets its own hint.
function errorMessage(status, body, conflictHint = "") {
  const detail = typeof body?.detail === "string" ? body.detail : "";
  if (status === 409) {
    return [detail || "Still in use", conflictHint].filter(Boolean).join(". ");
  }
  if (status === 400 || status === 422) {
    return detail ? `Check the form: ${detail}` : "Check the form";
  }
  if (status === 404) {
    return "Not found, it may have been deleted already";
  }
  return detail || `Server error (HTTP ${status})`;
}

// "70 dB for 10 s" or "70 dB for 2 min".
function ruleCondition(rule) {
  const seconds = rule.min_duration_seconds;
  const time = seconds >= 60 && seconds % 60 === 0 ? `${seconds / 60} min` : `${seconds} s`;
  return `${rule.threshold_db} dB for ${time}`;
}

// HTTP headers allow only Latin-1 letters, so the name for X-Changed-By loses
// its accents ("Michał Jasiński" -> "Michal Jasinski"); other signs are dropped.
function headerName(name) {
  return String(name ?? "")
    .replace(/ł/g, "l")
    .replace(/Ł/g, "L")
    .normalize("NFD")
    .replace(/[\u0300-\u036f]/g, "")
    .replace(/[^\x20-\x7e]/g, "")
    .trim()
    .slice(0, 100);
}

// One history entry (GET .../{id}/history) -> the fields it touched as
// { field, old, new }. An update lists only the fields that really changed,
// a create has no old values and a delete no new ones.
function historyChanges(entry) {
  const oldValues = entry.changes.old || {};
  const newValues = entry.changes.new || {};
  const fields = [...new Set([...Object.keys(oldValues), ...Object.keys(newValues)])];
  return fields
    .filter((field) => entry.action !== "update" || oldValues[field] !== newValues[field])
    .map((field) => ({ field, old: oldValues[field], new: newValues[field] }));
}

// Lucide icon from icons.svg, e.g. icon("arrow-left").
function icon(name) {
  return `<svg class="icon" aria-hidden="true"><use href="icons.svg#${name}"></use></svg>`;
}

// Node (tests) loads this file as a module, the browser as a plain script.
if (typeof module === "object") {
  module.exports = {
    escapeHtml, noiseLevel, toBuckets, fromHourly, rangeStats, errorMessage, ruleCondition,
    headerName, historyChanges, icon,
  };
}
