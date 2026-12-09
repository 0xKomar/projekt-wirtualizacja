// Plain functions without the page (no DOM, no fetch), shared by the views
// and tested with node --test (tests/logic.test.js).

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

// Node (tests) loads this file as a module, the browser as a plain script.
if (typeof module === "object") {
  module.exports = { noiseLevel, toBuckets, rangeStats };
}
