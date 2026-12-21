// Run with: node --test (see frontend/README.md).
const test = require("node:test");
const assert = require("node:assert/strict");
const {
  escapeHtml, noiseLevel, toBuckets, fromHourly, rangeStats, errorMessage, ruleCondition,
  headerName, historyChanges, icon,
} = require("../public/logic.js");

const reading = (time, avg, min = avg - 2, max = avg + 2) =>
  ({ measured_at: time, db_avg: avg, db_min: min, db_max: max });

test("escapeHtml encodes markup and quotes", () => {
  const name = `Night "quiet" <img src=x onerror=alert(1)> & co's`;
  assert.equal(escapeHtml(name), "Night &quot;quiet&quot; &lt;img src=x onerror=alert(1)&gt; &amp; co&#39;s");
  assert.ok(!escapeHtml('x" onfocus="alert(1)').includes('"'));
  assert.equal(escapeHtml(null), "");
  assert.equal(escapeHtml(42), "42");
});

test("noiseLevel uses the 55 and 70 dB limits", () => {
  const level = (value) => noiseLevel({ online: true, last_reading: { db_avg: value } });
  assert.equal(level(54.9), "quiet");
  assert.equal(level(55), "medium");
  assert.equal(level(70), "medium");
  assert.equal(level(70.1), "loud");
});

test("noiseLevel is offline without a reading or when the sensor is offline", () => {
  assert.equal(noiseLevel({ online: true, last_reading: null }), "offline");
  assert.equal(noiseLevel({ online: false, last_reading: { db_avg: 80 } }), "offline");
});

test("toBuckets groups readings by time, oldest first", () => {
  const points = toBuckets([
    reading("2026-12-05T10:06:10Z", 70, 65, 80),
    reading("2026-12-05T10:01:00Z", 50, 45, 55),
    reading("2026-12-05T10:04:59Z", 60, 58, 61),
  ], 5);
  assert.equal(points.length, 2);
  assert.deepEqual(points[0], { time: Date.parse("2026-12-05T10:00:00Z"), avg: 55, min: 45, max: 61, count: 2 });
  assert.deepEqual(points[1], { time: Date.parse("2026-12-05T10:05:00Z"), avg: 70, min: 65, max: 80, count: 1 });
});

test("toBuckets of no readings is empty", () => {
  assert.deepEqual(toBuckets([], 1), []);
});

test("fromHourly turns API buckets into chart points", () => {
  const points = fromHourly([
    { hour: "2026-12-08T05:00:00Z", db_avg: 56.5, db_min: 43.6, db_max: 82.2, count: 358 },
    { hour: "2026-12-08T06:00:00Z", db_avg: 60.7, db_min: 49.2, db_max: 84.1, count: 200 },
  ]);
  assert.deepEqual(points[1], { time: Date.parse("2026-12-08T06:00:00Z"), avg: 60.7, min: 49.2, max: 84.1, count: 200 });
  assert.equal(rangeStats(points).count, 558);
});

test("rangeStats weights each bucket by its number of readings", () => {
  const stats = rangeStats([
    { avg: 50, min: 40, max: 60, count: 3 },
    { avg: 70, min: 65, max: 90, count: 1 },
  ]);
  assert.deepEqual(stats, { avg: 55, min: 40, max: 90, count: 4 });
});

test("errorMessage explains a 409 with the backend detail and a hint", () => {
  assert.equal(
    errorMessage(409, { detail: "Location has devices" }, "Delete or move its sensors first"),
    "Location has devices. Delete or move its sensors first",
  );
  assert.equal(errorMessage(409, null), "Still in use");
});

test("errorMessage for bad data, a missing item and other errors", () => {
  assert.equal(errorMessage(400, { detail: "lat must be at most 90" }), "Check the form: lat must be at most 90");
  assert.equal(errorMessage(400, {}), "Check the form");
  assert.equal(errorMessage(404, { detail: "Location not found" }), "Not found, it may have been deleted already");
  assert.equal(errorMessage(503, { detail: "Database unavailable" }), "Database unavailable");
  assert.equal(errorMessage(502, null), "Server error (HTTP 502)");
});

test("ruleCondition shows whole minutes as minutes", () => {
  assert.equal(ruleCondition({ threshold_db: 70, min_duration_seconds: 10 }), "70 dB for 10 s");
  assert.equal(ruleCondition({ threshold_db: 65.5, min_duration_seconds: 120 }), "65.5 dB for 2 min");
  assert.equal(ruleCondition({ threshold_db: 60, min_duration_seconds: 90 }), "60 dB for 90 s");
});

test("headerName keeps a Polish name readable in Latin-1", () => {
  assert.equal(headerName("Michał Jasiński"), "Michal Jasinski");
  assert.equal(headerName("  ŁUKASZ Żółć  "), "LUKASZ Zolc");
  assert.equal(headerName("Igor 🎧"), "Igor");
  assert.equal(headerName(null), "");
  assert.equal(headerName("x".repeat(150)).length, 100);
});

test("historyChanges lists only changed fields of an update", () => {
  const entry = {
    action: "update",
    changes: { old: { name: "Rynek", lat: 52.4, lon: 16.9 }, new: { name: "Stary Rynek", lat: 52.4, lon: 16.9 } },
  };
  assert.deepEqual(historyChanges(entry), [{ field: "name", old: "Rynek", new: "Stary Rynek" }]);
});

test("historyChanges shows the values of a create and a delete", () => {
  const created = historyChanges({ action: "create", changes: { new: { name: "A", enabled: true } } });
  assert.deepEqual(created, [
    { field: "name", old: undefined, new: "A" },
    { field: "enabled", old: undefined, new: true },
  ]);
  const deleted = historyChanges({ action: "delete", changes: { old: { name: "A" } } });
  assert.deepEqual(deleted, [{ field: "name", old: "A", new: undefined }]);
});

test("icon points to a symbol in icons.svg", () => {
  assert.match(icon("map"), /<use href="icons.svg#map"><\/use>/);
});
