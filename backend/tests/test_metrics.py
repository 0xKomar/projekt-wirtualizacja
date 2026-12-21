from fastapi.testclient import TestClient
from sqlalchemy.exc import OperationalError

from app.main import create_app


def metric_lines(client: TestClient) -> list[str]:
    response = client.get("/metrics")
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/plain")
    return response.text.splitlines()


def test_metrics_count_requests_by_route_template(engine):
    with TestClient(create_app(engine=engine)) as client:
        client.get("/api/locations")
        client.get("/api/locations/999")
        client.get("/api/locations/998")
        lines = metric_lines(client)

    assert 'http_requests_total{method="GET",path="/api/locations",status="200"} 1.0' in lines
    assert (
        'http_requests_total{method="GET",path="/api/locations/{location_id}",status="404"} 2.0'
        in lines
    )
    assert any(
        line.startswith('http_request_duration_seconds_count{method="GET",path="/api/locations"}')
        for line in lines
    )


def test_metrics_show_sensors_and_their_latest_level(engine):
    with TestClient(create_app(engine=engine)) as client:
        location = client.post(
            "/api/locations", json={"name": "Rynek", "lat": 52.4, "lon": 16.9}
        ).json()
        quiet = client.post(
            "/api/devices", json={"name": "quiet", "location_id": location["id"]}
        ).json()
        client.post(
            "/api/devices", json={"name": "never-sent", "location_id": location["id"]}
        )
        for avg in (50.0, 62.5):
            response = client.post(
                "/api/readings",
                headers={"X-Device-Key": quiet["key"]},
                json={"db_avg": avg, "db_min": avg - 5, "db_max": avg + 5},
            )
            assert response.status_code == 201
        lines = metric_lines(client)

    assert 'noise_devices{state="online"} 1.0' in lines
    assert 'noise_devices{state="offline"} 1.0' in lines
    assert 'noise_level_db{device="quiet"} 62.5' in lines
    assert not any(line.startswith('noise_level_db{device="never-sent"}') for line in lines)
    assert "noise_readings_stored 2.0" in lines
    assert "noise_open_events 0.0" in lines
    assert "noise_database_up 1.0" in lines


def test_metrics_still_answer_when_the_database_is_down(engine, monkeypatch):
    with TestClient(create_app(engine=engine)) as client:
        client.get("/api/locations")

        def unavailable():
            raise OperationalError("connect", {}, OSError("connection refused"))

        monkeypatch.setattr(engine, "connect", unavailable)
        lines = metric_lines(client)

    assert "noise_database_up 0.0" in lines
    assert not any(line.startswith("noise_devices") for line in lines)
    assert 'http_requests_total{method="GET",path="/api/locations",status="200"} 1.0' in lines
