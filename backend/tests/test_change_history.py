from datetime import datetime

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.database import Base
from app.main import create_app
from app.models import Location


def test_created_location_is_available_in_change_history(engine):
    with TestClient(create_app(engine=engine)) as client:
        created = client.post(
            "/api/locations",
            json={"name": "Stary Rynek", "lat": 52.4083, "lon": 16.9335},
            headers={"X-Changed-By": "Igor"},
        )
        history = client.get(f"/api/locations/{created.json()['id']}/history")

    assert created.status_code == 201
    assert history.status_code == 200
    entries = history.json()
    assert len(entries) == 1
    assert entries[0]["resource"] == "location"
    assert entries[0]["record_id"] == created.json()["id"]
    assert entries[0]["action"] == "create"
    assert entries[0]["changed_by"] == "Igor"
    assert entries[0]["changes"] == {
        "new": {"name": "Stary Rynek", "lat": 52.4083, "lon": 16.9335}
    }
    assert datetime.fromisoformat(
        entries[0]["changed_at"].replace("Z", "+00:00")
    ).tzinfo is not None


def test_location_update_history_contains_before_and_after_values(engine):
    with TestClient(create_app(engine=engine)) as client:
        created = client.post(
            "/api/locations",
            json={"name": "Stary Rynek", "lat": 52.4083, "lon": 16.9335},
        )
        location_id = created.json()["id"]
        updated = client.put(
            f"/api/locations/{location_id}",
            json={"name": "Malta", "lat": 52.4095, "lon": 16.9643},
            headers={"X-Changed-By": "Michal"},
        )
        history = client.get(f"/api/locations/{location_id}/history")

    assert updated.status_code == 200
    assert history.status_code == 200
    entries = history.json()
    assert [entry["action"] for entry in entries] == ["update", "create"]
    assert entries[0]["changed_by"] == "Michal"
    assert entries[0]["changes"] == {
        "old": {"name": "Stary Rynek", "lat": 52.4083, "lon": 16.9335},
        "new": {"name": "Malta", "lat": 52.4095, "lon": 16.9643},
    }
    assert entries[1]["changed_by"] == "unknown"


def test_location_delete_history_remains_readable_after_delete(engine):
    with TestClient(create_app(engine=engine)) as client:
        created = client.post(
            "/api/locations",
            json={"name": "Cytadela", "lat": 52.4218, "lon": 16.9587},
        )
        location_id = created.json()["id"]
        deleted = client.delete(
            f"/api/locations/{location_id}",
            headers={"X-Changed-By": "Igor"},
        )
        history = client.get(f"/api/locations/{location_id}/history")

    assert deleted.status_code == 204
    assert history.status_code == 200
    entries = history.json()
    assert [entry["action"] for entry in entries] == ["delete", "create"]
    assert entries[0]["changed_by"] == "Igor"
    assert entries[0]["changes"] == {
        "old": {"name": "Cytadela", "lat": 52.4218, "lon": 16.9587}
    }


def test_device_creation_history_does_not_store_device_key(engine):
    with TestClient(create_app(engine=engine)) as client:
        location = client.post(
            "/api/locations",
            json={"name": "Malta", "lat": 52.4095, "lon": 16.9643},
        ).json()
        created = client.post(
            "/api/devices",
            json={"name": "sensor-1", "location_id": location["id"]},
            headers={"X-Changed-By": "Demo operator"},
        )
        history = client.get(f"/api/devices/{created.json()['id']}/history")

    assert created.status_code == 201
    assert history.status_code == 200
    entries = history.json()
    assert len(entries) == 1
    assert entries[0]["resource"] == "device"
    assert entries[0]["record_id"] == created.json()["id"]
    assert entries[0]["action"] == "create"
    assert entries[0]["changed_by"] == "Demo operator"
    assert entries[0]["changes"] == {
        "new": {"name": "sensor-1", "location_id": location["id"]}
    }
    assert created.json()["key"] not in str(entries[0]["changes"])


def test_device_update_history_records_only_non_secret_fields(engine):
    with TestClient(create_app(engine=engine)) as client:
        old_location = client.post(
            "/api/locations",
            json={"name": "Stary Rynek", "lat": 52.4083, "lon": 16.9335},
        ).json()
        new_location = client.post(
            "/api/locations",
            json={"name": "Malta", "lat": 52.4095, "lon": 16.9643},
        ).json()
        created = client.post(
            "/api/devices",
            json={"name": "sensor-1", "location_id": old_location["id"]},
        ).json()
        updated = client.put(
            f"/api/devices/{created['id']}",
            json={"name": "sensor-2", "location_id": new_location["id"]},
            headers={"X-Changed-By": "Michal"},
        )
        history = client.get(f"/api/devices/{created['id']}/history")

    assert updated.status_code == 200
    assert history.status_code == 200
    entries = history.json()
    assert [entry["action"] for entry in entries] == ["update", "create"]
    assert entries[0]["changed_by"] == "Michal"
    assert entries[0]["changes"] == {
        "old": {"name": "sensor-1", "location_id": old_location["id"]},
        "new": {"name": "sensor-2", "location_id": new_location["id"]},
    }
    assert "key" not in str(entries[0]["changes"])
    assert "key_hash" not in str(entries[0]["changes"])


def test_device_delete_history_remains_readable_after_delete(engine):
    with TestClient(create_app(engine=engine)) as client:
        location = client.post(
            "/api/locations",
            json={"name": "Cytadela", "lat": 52.4218, "lon": 16.9587},
        ).json()
        created = client.post(
            "/api/devices",
            json={"name": "sensor-1", "location_id": location["id"]},
        ).json()
        deleted = client.delete(
            f"/api/devices/{created['id']}",
            headers={"X-Changed-By": "Igor"},
        )
        history = client.get(f"/api/devices/{created['id']}/history")

    assert deleted.status_code == 204
    assert history.status_code == 200
    entries = history.json()
    assert [entry["action"] for entry in entries] == ["delete", "create"]
    assert entries[0]["changes"] == {
        "old": {"name": "sensor-1", "location_id": location["id"]}
    }
    assert "key_hash" not in str(entries[0]["changes"])


def test_alert_rule_creation_is_recorded_in_history(engine):
    with TestClient(create_app(engine=engine)) as client:
        created = client.post(
            "/api/alert-rules",
            json={
                "name": "Noise demo",
                "device_id": None,
                "threshold_db": 70,
                "min_duration_seconds": 10,
                "enabled": True,
            },
            headers={"X-Changed-By": "Teacher"},
        )
        history = client.get(f"/api/alert-rules/{created.json()['id']}/history")

    assert created.status_code == 201
    assert history.status_code == 200
    entries = history.json()
    assert len(entries) == 1
    assert entries[0]["resource"] == "alert_rule"
    assert entries[0]["record_id"] == created.json()["id"]
    assert entries[0]["action"] == "create"
    assert entries[0]["changed_by"] == "Teacher"
    assert entries[0]["changes"] == {
        "new": {
            "name": "Noise demo",
            "device_id": None,
            "threshold_db": 70.0,
            "min_duration_seconds": 10,
            "enabled": True,
        }
    }


def test_alert_rule_update_history_contains_before_and_after_values(engine):
    with TestClient(create_app(engine=engine)) as client:
        created = client.post(
            "/api/alert-rules",
            json={
                "name": "Noise demo",
                "device_id": None,
                "threshold_db": 70,
                "min_duration_seconds": 10,
                "enabled": True,
            },
        ).json()
        updated = client.put(
            f"/api/alert-rules/{created['id']}",
            json={
                "name": "Evening demo",
                "device_id": None,
                "threshold_db": 65,
                "min_duration_seconds": 15,
                "enabled": False,
            },
            headers={"X-Changed-By": "Michal"},
        )
        history = client.get(f"/api/alert-rules/{created['id']}/history")

    assert updated.status_code == 200
    assert history.status_code == 200
    entries = history.json()
    assert [entry["action"] for entry in entries] == ["update", "create"]
    assert entries[0]["changed_by"] == "Michal"
    assert entries[0]["changes"] == {
        "old": {
            "name": "Noise demo",
            "device_id": None,
            "threshold_db": 70.0,
            "min_duration_seconds": 10,
            "enabled": True,
        },
        "new": {
            "name": "Evening demo",
            "device_id": None,
            "threshold_db": 65.0,
            "min_duration_seconds": 15,
            "enabled": False,
        },
    }


def test_alert_rule_delete_history_remains_readable_after_delete(engine):
    with TestClient(create_app(engine=engine)) as client:
        created = client.post(
            "/api/alert-rules",
            json={
                "name": "Noise demo",
                "device_id": None,
                "threshold_db": 70,
                "min_duration_seconds": 10,
                "enabled": True,
            },
        ).json()
        deleted = client.delete(
            f"/api/alert-rules/{created['id']}",
            headers={"X-Changed-By": "Igor"},
        )
        history = client.get(f"/api/alert-rules/{created['id']}/history")

    assert deleted.status_code == 204
    assert history.status_code == 200
    entries = history.json()
    assert [entry["action"] for entry in entries] == ["delete", "create"]
    assert entries[0]["changed_by"] == "Igor"
    assert entries[0]["changes"] == {
        "old": {
            "name": "Noise demo",
            "device_id": None,
            "threshold_db": 70.0,
            "min_duration_seconds": 10,
            "enabled": True,
        }
    }


def test_existing_database_gets_history_table_without_losing_records(
    tmp_path, monkeypatch
):
    database = create_engine(f"sqlite+pysqlite:///{tmp_path / 'existing.db'}")
    old_tables = [
        table for table in Base.metadata.sorted_tables if table.name != "change_history"
    ]
    Base.metadata.create_all(database, tables=old_tables)
    with Session(database) as session:
        existing = Location(name="Stary Rynek", lat=52.4083, lon=16.9335)
        session.add(existing)
        session.commit()
        existing_id = existing.id

    monkeypatch.setattr("app.main.Settings", lambda: None)
    monkeypatch.setattr("app.main.create_database_engine", lambda _settings: database)
    with TestClient(create_app()) as client:
        retained = client.get(f"/api/locations/{existing_id}")
        created = client.post(
            "/api/locations",
            json={"name": "Malta", "lat": 52.4095, "lon": 16.9643},
        )
        history = client.get(f"/api/locations/{created.json()['id']}/history")

    assert retained.status_code == 200
    assert retained.json()["id"] == existing_id
    assert created.status_code == 201
    assert history.status_code == 200
    assert [entry["action"] for entry in history.json()] == ["create"]
