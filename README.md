# projekt-wirtualizacja

Topic 38: IoT event monitoring. A noise sensor on an ESP32 and a map of Poznań.

Course project for *Virtualization Methods* (Poznań University of Technology, Cybersecurity, 3rd semester, 2026/2027).

## Idea

An ESP32 with a microphone measures the noise level and sends a reading to the backend about every 10 seconds.
The backend stores the readings in a database and detects events: noise above a threshold for too long,
and a sensor going offline or coming back online.
The frontend shows a map of Poznań with sensors coloured by their latest reading, plus reading history and a list of events.
A simulator adds a few virtual sensors around the city, so the map has more than one point
and the demo does not depend on the hardware.

The sensor never records or sends audio. It only sends sound levels in decibels.

## Architecture

```
ESP32 + microphone --.
                     |  HTTP POST /api/readings (JSON)
simulator -----------+
                     v
               +---------+   SQL   +------------+
               | backend | ------> |     db     |
               +---------+         | PostgreSQL |
                 ^    |            +------------+
                 |    |  cache     +-------+
                 |    '----------> | redis |
                 |                 +-------+
                     |  HTTP /api (JSON)
               +----------+         +------------+       +---------+
browser -----> | frontend |         | prometheus | ----> | grafana | <----- browser
               | (nginx)  |         +------------+       +---------+   (dashboard)
               +----------+               |
                                          '-- GET /metrics of every backend replica
```

Each part runs in its own container, managed with Docker Compose.
The frontend talks only to the backend, and the database is reachable only inside the Compose network.
Three networks are defined in `docker-compose.yml`: `frontend` (nginx, backend, simulator),
`backend` (backend, database and Redis) and `monitoring` (backend, Prometheus, Grafana),
so only the backend can reach the database and Redis.

## API endpoints

All endpoints use JSON. Through the frontend they are under `http://localhost:8080/api/`.
Details, request bodies and error codes: [backend/README.md](backend/README.md).

| Method and path | What it does |
| --- | --- |
| `GET /api/health` | backend and database status (`/health` works too) |
| `GET /api/locations` | list locations |
| `POST /api/locations` | add a location (name, `lat`, `lon`) |
| `GET /api/locations/{id}` | one location |
| `PUT /api/locations/{id}` | change a location |
| `DELETE /api/locations/{id}` | delete a location (409 while a device uses it) |
| `GET /api/devices` | list sensors with online status and the last reading |
| `POST /api/devices` | add a sensor; the answer has its key for `X-Device-Key` |
| `GET /api/devices/{id}` | one sensor |
| `PUT /api/devices/{id}` | change a sensor's name or location |
| `DELETE /api/devices/{id}` | delete a sensor (409 while it has readings, rules or events) |
| `POST /api/readings` | a sensor sends a reading (needs `X-Device-Key`) |
| `GET /api/devices/{id}/readings` | reading history (`from`, `to`, `limit`) |
| `GET /api/devices/{id}/readings/hourly` | hourly average, min and max (`hours`) |
| `GET /api/alert-rules` | list alert rules |
| `POST /api/alert-rules` | add a rule (noise threshold and duration) |
| `PUT /api/alert-rules/{id}` | change a rule |
| `DELETE /api/alert-rules/{id}` | delete a rule (409 when it already made events) |
| `GET /api/events` | events: too loud, sensor offline or back online (filters, `limit`, `offset`) |
| `PATCH /api/events/{id}` | acknowledge an event |
| `GET /api/locations/{id}/history` | change history of a location (also after delete) |
| `GET /api/devices/{id}/history` | change history of a sensor |
| `GET /api/alert-rules/{id}/history` | change history of an alert rule |

Changes (POST, PUT, DELETE) can send `X-Changed-By` with a name; it is saved in the history as given, not checked.
Errors: 400 for bad data, 401 for a wrong device key, 404 for an unknown record, 409 for a conflict.

## Repository layout

```
backend/     REST API (container)
frontend/    web app with the map (container, nginx)
firmware/    ESP32 sensor code
hardware/    3D-printed cases for the sensor and the keychain display
simulator/   virtual sensors for testing and demos
demo/        curl walkthrough of the API and a load test
db/          PostgreSQL schema and first-run seed
monitoring/  Prometheus config and the Grafana data source and dashboard
```

## How to run

You need Docker with Docker Compose.

```sh
git clone https://github.com/0xKomar/projekt-wirtualizacja.git
cd projekt-wirtualizacja
docker compose up --build
```

No `.env` is needed: every setting in `docker-compose.yml` has a default
(the same values as in `.env.example`). There is no default database password: on the first start
the `db-password` container makes a random one and keeps it in the `db_password` volume.

Compose starts `db`, `redis`, `backend`, `frontend`, `prometheus` and `grafana` (plus the one-shot `db-password`).
The backend waits until the database and Redis are healthy, the frontend and Prometheus until the backend is healthy.
On the first start with an empty `postgres_data` volume, PostgreSQL applies the
schema and seed scripts from `db/init/`. Existing volumes are not reset or
migrated by these scripts.

- Web page: http://localhost:8080
- Grafana dashboard: http://localhost:3000 (see [Monitoring](#monitoring))
- Backend health check: http://localhost:8000/api/health (published on localhost only)
- The database has no port on the host, only the backend can reach it.

To add the virtual sensors, start with the `sim` profile:

```sh
docker compose --profile sim up --build
```

Six sensors around Poznań then send a reading every 10 seconds (`SIM_INTERVAL` in `.env`).

To change a setting, copy `.env.example` to `.env` and edit it; git ignores `.env`, so real passwords
never reach the repository.
If port 8080 or 3000 is already in use, change `FRONTEND_PORT` or `GRAFANA_PORT` in `.env`.
If you change `BACKEND_PORT`, change the port in `BACKEND_URL` too.

Stop everything with `docker compose down`. The database stays in the `postgres_data` volume.
`docker compose down -v` deletes that volume and its data (and the random password with it);
use it only for disposable local data.

More details: [backend/README.md](backend/README.md), [frontend/README.md](frontend/README.md#tests),
[simulator/README.md](simulator/README.md).

## Deploy on a server

The same steps work on a server with Docker:

```sh
git clone https://github.com/0xKomar/projekt-wirtualizacja.git
cd projekt-wirtualizacja
cp .env.example .env    # optional: FRONTEND_PORT = the public port
docker compose up -d --build
```

If the server already has a database from an earlier version, keep its `.env` with the same `POSTGRES_PASSWORD`.
PostgreSQL sets the password only when it creates the database, so a new random one would not match.

- Open only `FRONTEND_PORT` (and `GRAFANA_PORT` for the dashboard) in the firewall. The backend listens on
  localhost only and the database and Prometheus have no port, so the API from outside goes through nginx and `/api/`.
- A device sends its readings to `http://<server>:<FRONTEND_PORT>/api/readings` with its `X-Device-Key`.
- `db`, `backend` and `frontend` come back on their own after a crash or a server reboot.
- Update to the latest version: `git pull`, then `docker compose up -d --build`.
- For demo data add `--profile sim` to the `up` command. The simulator is not restarted on its own.

## Scaling

The backend keeps no state in memory (everything is in the database), so it can run as several replicas.
nginx asks Docker's DNS for `backend`, gets all replicas and sends requests to them in turn.
`docker-compose.scale.yml` removes the backend host port, which the replicas cannot share:

```sh
docker compose -f docker-compose.yml -f docker-compose.scale.yml up -d --build --scale backend=3
python3 demo/load_test.py http://localhost:8080/api/devices 1000 20
```

The load test sends parallel requests and prints requests per second, latency and which replica answered
(nginx adds the `X-Backend` header). It ends with exit code 1 when any request did not get `200`.
The nginx log shows the same for every request:
`docker compose logs frontend` prints `backend=<replica address>` on each line.
In Grafana, "Backend replicas up" shows 3 and "Requests per second by replica" shows the traffic split
between them, because Prometheus finds every replica through Docker's DNS.

Our run on the 2-CPU server: 1000 requests to `/api/devices`, 20 at a time, all `200`,
split 351 / 329 / 320 between three replicas. Stopping one replica during a test gave no errors:
nginx retried the failed requests on another replica. Requests per second barely change on this server,
because the replicas, the database and the test share the same 2 CPUs; with more CPUs or servers the
replicas add capacity.

Back to one replica: run the normal `docker compose up -d` again.

## Cache (Redis)

The bonus module "cache": the backend keeps the answers of the two GET requests the page asks most often in Redis
(`backend/app/cache.py`).

| Request | Kept for | Why |
| --- | --- | --- |
| `GET /api/devices` | 5 s | every open page asks every 10 s; one database query per sensor |
| `GET /api/devices/{id}/readings/hourly` | 60 s | groups up to 7 days of readings; the chart refreshes once a minute |

- The answer shows `X-Cache: MISS` (from the database, now saved) or `HIT` (from Redis):
  `curl -si http://localhost:8080/api/devices | grep -i x-cache` twice in a row.
- A cached list can be up to 5 s old (an hourly chart up to 60 s). Any successful change to locations or devices
  (POST, PUT, DELETE) clears the cache at once, so the admin view never shows old names.
- If Redis stops, the API keeps working from the database (`X-Cache: BYPASS`) and the error is counted.
- Redis keeps nothing on disk and has a 64 MB limit (oldest keys go first); it has no published port.
- `/metrics` has `noise_cache_requests_total{result="hit|miss|error"}`; Grafana shows them in "Cache hits and misses".

## Monitoring

The bonus module Prometheus + Grafana starts with the normal `docker compose up`, nothing to set up by hand.

- The backend serves Prometheus metrics at `GET /metrics` (inside the Compose network only):
  `http_requests_total` and `http_request_duration_seconds` by method, route and status,
  and from the database `noise_devices{state}` (online, offline), `noise_level_db{device}` (latest average),
  `noise_readings_stored`, `noise_open_events` and `noise_database_up`.
- Prometheus (`monitoring/prometheus.yml`) scrapes every backend replica every 10 seconds and keeps 7 days of data.
- Grafana at http://localhost:3000 opens the "Noise monitor" dashboard without a login (read only).
  Panels: sensors online, open events, readings per minute, backend replicas up, noise level per sensor
  (with the 55 and 70 dB limits), requests per second by replica, response time (95th percentile),
  responses by status and cache hits and misses. The data source and the dashboard come from `monitoring/grafana/`.
- To log in as admin (user `admin`): the password is `GRAFANA_ADMIN_PASSWORD` from `.env` (set before the first start),
  or, without it, a random one made on the first start: `docker compose exec grafana cat /run/grafana_password/admin_password`.

Quick check without Grafana: `docker compose exec grafana wget -qO- http://backend:8000/metrics`.

## API demo

`demo/api.sh` walks through every endpoint with curl: health check, locations and devices
(add, list, change, delete), sending a reading and its history, and the errors for a wrong key (401),
bad data (400), an unknown device (404) and deleting something still in use (409).
Each step prints the command, the HTTP code and the answer.

```sh
demo/api.sh                                   # local stack, http://localhost:8080
demo/api.sh http://<server>:<FRONTEND_PORT>   # deployed app
```

It needs only bash and curl and ends with an error when a code differs from the expected one,
so it also works as a quick check after a deploy. The demo location and device it adds stay in the database
and show up on the map.

## Change history

This is the change requested by the client: who changed, added or deleted each record and when.
Successful creates, updates and deletes of locations, devices and alert rules are
saved with before/after values in the `change_history` table. Read it with `/api/locations/{id}/history`,
`/api/devices/{id}/history` or `/api/alert-rules/{id}/history`; deleted records
keep their history. `X-Changed-By` is an optional client declaration, not an
authenticated identity.
In the web page: Admin, "History" next to each location, sensor or rule; the "Your name" field
is sent as `X-Changed-By`.

## Tests

All automated tests run with one command (only Docker is needed):

```sh
./test.sh
```

It builds the test images and runs, in order, the backend API tests (pytest),
the simulator tests (unittest), the exit code of `demo/load_test.py` (unittest)
and the frontend logic tests (`node --test`).
It stops at the first failing suite and exits with a non-zero code.
How each suite works: [backend/README.md](backend/README.md#tests), [frontend/README.md](frontend/README.md#tests),
[simulator/README.md](simulator/README.md).

## AI usage

We used AI assistants as a helper during the project:

- naming and wording commit messages and pull request descriptions,
- writing and proofreading the documentation (README files) and code comments,
- explaining error messages (Docker, tests) and suggesting fixes,
- repetitive tasks: boilerplate code, configuration files, similar test cases and sample data,
- small refactors and reviewing changes for mistakes before merging,
- turning the course requirements into a checklist and splitting the work into tasks,
- writing and extending the automated tests and checking changes with them (`./test.sh`).

We designed the project and made the decisions ourselves. Every AI suggestion was read, tested
and, when needed, corrected by us before it went into the repository.

## Team

| Name | GitHub |
|---|---|
| Igor Komar | [0xKomar](https://github.com/0xKomar) |
| Michał Jasiński | [DontAskForAnything](https://github.com/DontAskForAnything) |
