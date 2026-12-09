// Run with: node --test (see frontend/README.md).
const test = require("node:test");
const assert = require("node:assert/strict");
const { noiseLevel, toBuckets, rangeStats } = require("../public/logic.js");

const reading = (time, avg, min = avg - 2, max = avg + 2) =>
  ({ measured_at: time, db_avg: avg, db_min: min, db_max: max });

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

test("rangeStats weights each bucket by its number of readings", () => {
  const stats = rangeStats([
    { avg: 50, min: 40, max: 60, count: 3 },
    { avg: 70, min: 65, max: 90, count: 1 },
  ]);
  assert.deepEqual(stats, { avg: 55, min: 40, max: 90, count: 4 });
});
