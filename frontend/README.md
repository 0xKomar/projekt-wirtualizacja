# Frontend

Static page served by nginx: a full-screen map of Poznań with the noise sensors, and cards on top of it
with the backend status, the sensor list and the legend. Each sensor also has its own details view,
and all events have their own view. "Map" and "Events" in the header switch between them.

## Views

The part of the address after `#` picks the view, without reloading the page (the browser's back button works).

| Address | View | Data from |
|---|---|---|
| `#/` | map with the sensor list | `GET /api/devices` |
| `#/sensors/{id}` | sensor details | `GET /api/devices/{id}`, `GET /api/devices/{id}/readings`, `GET /api/events?device_id={id}` |
| `#/events` | all events | `GET /api/events`, sensor names from `GET /api/devices` |

## Map

- Leaflet 1.9.4 from unpkg (pinned with an integrity hash) with OpenStreetMap tiles, shown in gray so the sensors stand out.
- Sensors come from `GET /api/devices`, refreshed every 10 seconds. Each marker shows the latest `db_avg` rounded.
- Color from the latest `db_avg`: below 55 green, 55-70 yellow, above 70 red,
  gray when the device is offline or has no readings yet.
- Hover shows the name, a click shows the latest reading (avg, min, max) and how long ago it was measured.
- The sensor list (loudest first) scrolls when there are many sensors; a click moves the map to that sensor.
  The arrow next to a sensor and the "Details" link in the popup open its details view.
- Light and dark theme: the button in the header switches it, the choice is kept in the browser.
  Without a saved choice the page follows the system setting.

## Sensor details

- Latest reading (avg, min, max), location, and whether the sensor is online. Refreshed every 10 seconds.
- Noise over time for the last 1 h, 6 h or 24 h (Chart.js 4.4.1 from unpkg, pinned with an integrity hash):
  the average line with a min-max band, grouped into 1, 5 or 15 minute buckets, plus the average, quietest
  and loudest value of the range. The chart is refreshed every minute.
- The last 20 events of the sensor: too loud for too long, went offline, back online.
  "Acknowledge" marks an event as seen (`PATCH /api/events/{id}`).
- The last 20 readings in a table.
- An unknown id shows "Sensor not found".

## Events

- All events, newest first: too loud for too long, went offline, back online. Refreshed every 10 seconds.
- Filters: sensor, type, and a time range ("From", "To" in local time). They go to the API as
  `device_id`, `type`, `from` and `to`, so the backend does the filtering.
- The first 50 events are shown, "Show more" loads 50 more (up to 1000, the API limit).
- Each event links to its sensor. "Acknowledge" marks it as seen, the count on top shows how many are not.

The values are uncalibrated sensor readings, not dB SPL.

## Files

- `public/` - the page (HTML, CSS, JS), no build step.
  - `theme.js` - light or dark theme.
  - `app.js` - backend and database status, checked every 10 seconds.
  - `map.js` - the map, the markers and the sensor list.
  - `details.js` - the sensor details view: latest reading, events, recent readings.
  - `history.js` - the noise chart in the details view.
  - `events.js` - the events view with its filters.
  - `router.js` - switches the view when the address after `#` changes.
  - `style.css` - layout and colors for both themes.
  - `favicon.svg` - tab icon, three bars in the noise level colors.
- `nginx/default.conf.template` - serves the page and forwards `/api/` to the backend.
  The official nginx image fills in `${BACKEND_URL}` when the container starts.

## Environment

| Variable | Example | Purpose |
|---|---|---|
| `BACKEND_URL` | `http://backend:8000` | where nginx sends `/api/` requests |

All data goes through this container. The browser never calls the backend or the database directly.
Only Leaflet, Chart.js and the map tiles come from the internet (unpkg, OpenStreetMap).

## Run

Started together with the rest by `docker compose up --build` (see the main README).
To see sensors on the map, start the simulator too: `docker compose --profile sim up --build`.
