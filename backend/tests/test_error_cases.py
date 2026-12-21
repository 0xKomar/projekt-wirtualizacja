"""Error codes that no other test file checks, so every endpoint has a test
for each of its error cases (the table in the main README)."""

import pytest
from fastapi.testclient import TestClient

from app.main import create_app

RULE = {"name": "Loud", "threshold_db": 70, "min_duration_seconds": 10}
INVALID = {"detail": "Invalid request data"}


@pytest.fixture
def client(engine):
    with TestClient(create_app(engine=engine)) as test_client:
        yield test_client


@pytest.mark.parametrize("location_id", ["0", "abc"])
def test_delete_location_with_bad_id_returns_400(client, location_id):
    response = client.delete(f"/api/locations/{location_id}")

    assert response.status_code == 400
    assert response.json() == INVALID


@pytest.mark.parametrize("kind", ["locations", "devices", "alert-rules"])
@pytest.mark.parametrize("record_id", ["0", "abc"])
def test_history_with_bad_id_returns_400(client, kind, record_id):
    response = client.get(f"/api/{kind}/{record_id}/history")

    assert response.status_code == 400
    assert response.json() == INVALID


def test_update_alert_rule_with_bad_data_returns_400(client):
    rule = client.post("/api/alert-rules", json=RULE).json()

    too_loud = client.put(f"/api/alert-rules/{rule['id']}", json={**RULE, "threshold_db": 200})
    bad_id = client.put("/api/alert-rules/0", json=RULE)

    assert too_loud.status_code == bad_id.status_code == 400
    assert too_loud.json() == bad_id.json() == INVALID
    assert client.get("/api/alert-rules").json()[0]["threshold_db"] == 70


def test_update_unknown_alert_rule_returns_404(client):
    response = client.put("/api/alert-rules/999", json=RULE)

    assert response.status_code == 404
    assert "detail" in response.json()


@pytest.mark.parametrize("rule_id", ["0", "abc"])
def test_delete_alert_rule_with_bad_id_returns_400(client, rule_id):
    response = client.delete(f"/api/alert-rules/{rule_id}")

    assert response.status_code == 400
    assert response.json() == INVALID


def test_delete_unknown_alert_rule_returns_404(client):
    response = client.delete("/api/alert-rules/999")

    assert response.status_code == 404
    assert "detail" in response.json()


@pytest.mark.parametrize(
    ("event_id", "body"),
    [("1", {"acknowledged": "maybe"}), ("1", {}), ("0", {"acknowledged": True})],
)
def test_acknowledge_event_with_bad_data_returns_400(client, event_id, body):
    response = client.patch(f"/api/events/{event_id}", json=body)

    assert response.status_code == 400
    assert response.json() == INVALID
