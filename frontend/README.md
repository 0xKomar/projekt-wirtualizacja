# Frontend

Static page served by nginx: a full-screen map of Poznań with the noise sensors, and cards on top of it
with the backend status, the sensor list and the legend. Each sensor also has its own details view,
all events have their own view, and the admin view manages the data. "Map", "Events" and "Admin"
in the header switch between them.

## Views

The part of the address after `#` picks the view, without reloading the page (the browser's back button works).

| Address | View | Data from |
|---|---|---|
| `#/` | map with the sensor list | `GET /api/devices` |
| `#/sensors/{id}` | sensor details | `GET /api/devices/{id}`, `GET /api/devices/{id}/readings`, `GET /api/events?device_id={id}` |
| `#/events` | all events | `GET /api/events`, sensor names from `GET /api/devices` |
| `#/admin` | locations, sensors, alert rules | `GET`, `POST`, `PUT`, `DELETE` on `/api/locations`, `/api/devices`, `/api/alert-rules` |

## Look

- Buttons, tabs, badges, inputs, tables and the light and dark themes come from daisyUI 5.8.3
  (one CSS file from jsDelivr, pinned with an integrity hash, no build step). `style.css` sets our colors
  (green, yellow and red for the noise levels) and the layout on top of it.
- Icons are Lucide icons (ISC license) in `icons.svg`, used as `<svg class="icon"><use href="icons.svg#map"></use></svg>`
  or `icon("map")` from `logic.js` in the scripts.

## Map

- Leaflet 1.9.4 from unpkg (pinned with an integrity hash) with OpenStreetMap tiles, shown in gray so the sensors stand out.
- Sensors come from `GET /api/devices`, refreshed every 10 seconds. Each marker shows the latest `db_avg` rounded.
- Color from the latest `db_avg`: below 55 green, 55-70 yellow, above 70 red,
  gray when the device is offline or has no readings yet.
- Hover shows the name, a click shows the latest reading (avg, min, max) and how long ago it was measured.
- The sensor list (loudest first) scrolls when there are many sensors; a click moves the map to that sensor.
  The chevron next to a sensor and the "Details" button in the popup open its details view.
- Light and dark theme: the button in the header switches it, the choice is kept in the browser.
  Without a saved choice the page follows the system setting.

## Sensor details

- Latest reading (avg, min, max), location, and whether the sensor is online. Refreshed every 10 seconds.
- Noise over time for the last 1 h, 6 h, 24 h or 7 days (Chart.js 4.4.1 from unpkg, pinned with an integrity hash):
  the average line with a min-max band, both colored by level (green below 55 dB, yellow up to 70 dB, red above)
  with dashed lines at 55 and 70 dB, plus the average, quietest and loudest value of the range.
  1 h and 6 h group the raw readings into 1 or 5 minute buckets in the browser; 24 h and 7 days use the
  hourly buckets from `GET /api/devices/{id}/readings/hourly`, so they need one small request.
  The chart is refreshed every minute.
- The last 20 events of the sensor: too loud for too long, went offline, back online.
  "Acknowledge" marks an event as seen (`PATCH /api/events/{id}`).
- The last 20 readings in a table.
- An unknown id shows "Sensor not found".

## Events

- All events, newest first: too loud for too long, went offline, back online. Refreshed every 10 seconds.
- Filters: sensor, type, and a time range ("From", "To" in local time). They go to the API as
  `device_id`, `type`, `from` and `to`, so the backend does the filtering.
- 50 events per page, "Newer" and "Older" move between pages (`limit` and `offset` in the API).
- Each event links to its sensor. "Acknowledge" marks it as seen, the count on top shows how many are not.

## Admin

- Three tables with a form under each: locations, sensors and alert rules.
- "Edit" fills the form with the item and the button saves it (`PUT`), "Cancel" goes back to adding.
- A new sensor's key is shown once, with a copy button. The backend keeps only its hash, so the key
  can't be shown again; a lost key means adding the sensor again.
- An alert rule is for all sensors or one, and can be turned off with the checkbox.
- "Delete" asks first. When the backend refuses (409: a location with sensors, a sensor with readings,
  a rule with events), the message says why and what to do instead.
- "History" opens a window (modal) with every change of an item, newest first: when, who, what (added, changed, deleted)
  and the old and new values (`GET /api/{locations|devices|alert-rules}/{id}/history`).
  The history of a deleted item stays readable while it is open. Esc or a click outside closes it.
- "Your name" on top is sent with every change as `X-Changed-By` and saved in the history.
  It is remembered in the browser. Headers allow only Latin-1, so accents are dropped ("Michał" -> "Michal").
  The backend does not check it, so it is a label, not a login.
- Like the API, the panel has no login. Anyone who can open the page can change the data.

The values are uncalibrated sensor readings, not dB SPL.

## Tests

`public/logic.js` holds the plain functions (noise level, chart buckets, error messages) without the page,
so they are tested with Node's built-in test runner, no packages needed:

```sh
docker build --target test -t noise-frontend-test frontend
docker run --rm noise-frontend-test
```

Or with Node 22 installed: `cd frontend && node --test`.

## Files

- `public/` - the page (HTML, CSS, JS), no build step.
  - `theme.js` - light or dark theme.
  - `logic.js` - plain functions shared by the views, covered by `tests/`.
  - `app.js` - backend and database status, checked every 10 seconds.
  - `map.js` - the map, the markers and the sensor list.
  - `details.js` - the sensor details view: latest reading, events, recent readings.
  - `history.js` - the noise chart in the details view.
  - `events.js` - the events view with its filters.
  - `admin.js` - the admin view: forms and tables for locations, sensors and rules.
  - `router.js` - switches the view when the address after `#` changes.
  - `style.css` - our colors and the layout on top of daisyUI.
  - `icons.svg` - the Lucide icons used on the page.
  - `favicon.svg` - tab icon, three bars in the noise level colors.
- `tests/logic.test.js` - tests for `logic.js` (`node --test`).
- `tests/scripts.test.js` - checks that no two scripts define the same top-level name (they share one scope).
- `Dockerfile` - the `test` stage runs the tests, the last stage is the nginx image Compose uses.
- `nginx/default.conf.template` - serves the page and forwards `/api/` to the backend.
  The official nginx image fills in `${BACKEND_URL}` when the container starts.

## Environment

| Variable | Example | Purpose |
|---|---|---|
| `BACKEND_URL` | `http://backend:8000` | where nginx sends `/api/` requests |

All data goes through this container. The browser never calls the backend or the database directly.
Only Leaflet, Chart.js, daisyUI and the map tiles come from the internet (unpkg, jsDelivr, OpenStreetMap).

## Run

Started together with the rest by `docker compose up --build` (see the main README).
To see sensors on the map, start the simulator too: `docker compose --profile sim up --build`.
