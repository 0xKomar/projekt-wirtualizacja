from datetime import datetime, timedelta, timezone

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.main import create_app
from app.models import Event


def create_device(client: TestClient) -> dict:
    location = client.post(
        "/api/locations",
        json={"name": "Hourly test", "lat": 52.4, "lon": 16.9},
    ).json()
    return client.post(
        "/api/devices",
        json={"name": "sensor", "location_id": location["id"]},
    ).json()


def test_hourly_readings_aggregates_measurements_into_utc_hours(engine):
    with TestClient(create_app(engine=engine)) as client:
        device = create_device(client)
        now = datetime.now(timezone.utc).replace(minute=0, second=0, microsecond=0)
        bucket_start = now - timedelta(hours=1)
        samples = [
            (bucket_start + timedelta(minutes=10), 50, 45, 54),
            (bucket_start + timedelta(minutes=20), 60, 53, 65),
        ]
        for measured_at, avg, low, high in samples:
            response = client.post(
                "/api/readings",
                json={
                    "measured_at": measured_at.isoformat(),
                    "db_avg": avg,
                    "db_min": low,
                    "db_max": high,
                },
                headers={"X-Device-Key": device["key"]},
            )
            assert response.status_code == 201

        response = client.get(
            f"/api/devices/{device['id']}/readings/hourly", params={"hours": 24}
        )
        devices = client.get("/api/devices")

    bucket = bucket_start
    assert response.status_code == 200
    assert response.json() == [
        {
            "hour": bucket.isoformat().replace("+00:00", "Z"),
            "db_avg": 55.0,
            "db_min": 45.0,
            "db_max": 65.0,
            "count": 2,
        }
    ]
    assert set(devices.json()[0]) == {
        "id", "name", "location", "online", "last_seen_at", "last_reading"
    }


def test_hourly_readings_groups_offset_timestamps_by_utc_hour(engine):
    with TestClient(create_app(engine=engine)) as client:
        device = create_device(client)
        current_utc_hour = datetime.now(timezone.utc).replace(
            minute=0, second=0, microsecond=0
        ) - timedelta(hours=1)
        measured_at = current_utc_hour + timedelta(minutes=5)
        response = client.post(
            "/api/readings",
            json={
                "measured_at": measured_at.astimezone(timezone(timedelta(hours=2))).isoformat(),
                "db_avg": 51,
                "db_min": 49,
                "db_max": 53,
            },
            headers={"X-Device-Key": device["key"]},
        )
        assert response.status_code == 201
        result = client.get(
            f"/api/devices/{device['id']}/readings/hourly", params={"hours": 24}
        )

    assert result.status_code == 200
    assert result.json()[0]["hour"] == current_utc_hour.isoformat().replace(
        "+00:00", "Z"
    )


def test_hourly_readings_rejects_invalid_hours_and_missing_device(engine):
    with TestClient(create_app(engine=engine)) as client:
        invalid = client.get("/api/devices/1/readings/hourly", params={"hours": 0})
        missing = client.get("/api/devices/999/readings/hourly")

    assert invalid.status_code == 400
    assert missing.status_code == 404


def test_hourly_readings_documents_utc_bucket_contract(engine):
    with TestClient(create_app(engine=engine)) as client:
        schema = client.get("/openapi.json").json()

    operation = schema["paths"]["/api/devices/{device_id}/readings/hourly"]["get"]
    assert {"200", "400", "404"} <= operation["responses"].keys()
    parameters = {item["name"]: item for item in operation["parameters"]}
    assert set(parameters) == {"device_id", "hours"}
    assert parameters["hours"]["schema"]["default"] == 24
    assert parameters["hours"]["schema"]["minimum"] == 1
    assert parameters["hours"]["schema"]["maximum"] == 168


def test_event_offset_returns_next_page_in_stable_newest_first_order(engine):
    with TestClient(create_app(engine=engine)) as client:
        device = create_device(client)
        with Session(engine) as session:
            for index in range(5):
                started_at = datetime.now(timezone.utc) - timedelta(minutes=index)
                session.add(
                    Event(
                        device_id=device["id"],
                        type="device_offline",
                        started_at=started_at,
                        description=f"event-{index}",
                        dedupe_key=f"test-pagination:{device['id']}:{index}",
                    )
                )
            session.commit()

        first_page = client.get("/api/events", params={"limit": 2})
        second_page = client.get("/api/events", params={"limit": 2, "offset": 2})
        all_events = client.get("/api/events", params={"limit": 10})

    assert first_page.status_code == second_page.status_code == 200
    assert [event["id"] for event in first_page.json() + second_page.json()] == [
        event["id"] for event in all_events.json()[:4]
    ]
    assert not ({event["id"] for event in first_page.json()} & {
        event["id"] for event in second_page.json()
    })


def test_event_offset_defaults_to_zero_and_rejects_negative_values(engine):
    with TestClient(create_app(engine=engine)) as client:
        default_page = client.get("/api/events", params={"limit": 1})
        explicit_page = client.get("/api/events", params={"limit": 1, "offset": 0})
        invalid = client.get("/api/events", params={"offset": -1})
        schema = client.get("/openapi.json").json()

    assert default_page.status_code == explicit_page.status_code == 200
    assert default_page.json() == explicit_page.json()
    assert invalid.status_code == 400
    parameters = {
        parameter["name"]: parameter
        for parameter in schema["paths"]["/api/events"]["get"]["parameters"]
    }
    assert parameters["offset"]["schema"]["default"] == 0
    assert parameters["offset"]["schema"]["minimum"] == 0
