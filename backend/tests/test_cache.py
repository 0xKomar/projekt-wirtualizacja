import fnmatch

from fastapi.testclient import TestClient

from app.main import create_app


class MemoryRedis:
    """The few redis.asyncio calls app/cache.py uses, kept in a dict."""

    def __init__(self):
        self.data = {}
        self.ttl = {}

    async def get(self, key):
        return self.data.get(key)

    async def set(self, key, value, ex=None):
        self.data[key] = value
        self.ttl[key] = ex

    async def scan_iter(self, match="*"):
        for key in list(self.data):
            if fnmatch.fnmatch(key, match):
                yield key

    async def delete(self, *keys):
        for key in keys:
            self.data.pop(key, None)


class BrokenRedis:
    """Redis that does not answer."""

    async def get(self, key):
        raise ConnectionError("redis is down")

    async def set(self, key, value, ex=None):
        raise ConnectionError("redis is down")

    async def scan_iter(self, match="*"):
        raise ConnectionError("redis is down")
        yield  # pragma: no cover

    async def delete(self, *keys):
        raise ConnectionError("redis is down")


def add_device(client):
    location = client.post(
        "/api/locations", json={"name": "Rynek", "lat": 52.4, "lon": 16.9}
    ).json()
    return client.post(
        "/api/devices", json={"name": "sensor-1", "location_id": location["id"]}
    ).json()


def test_device_list_comes_from_the_cache_the_second_time(engine):
    cache = MemoryRedis()
    with TestClient(create_app(engine=engine, cache_client=cache)) as client:
        add_device(client)
        first = client.get("/api/devices")
        second = client.get("/api/devices")

    assert first.headers["x-cache"] == "MISS"
    assert second.headers["x-cache"] == "HIT"
    assert first.json() == second.json()
    assert second.headers["content-type"] == "application/json"
    assert cache.ttl == {"noise:cache:/api/devices?": 5}


def test_a_change_clears_the_cache(engine):
    with TestClient(create_app(engine=engine, cache_client=MemoryRedis())) as client:
        device = add_device(client)
        client.get("/api/devices")
        client.put(
            f"/api/devices/{device['id']}",
            json={"name": "renamed", "location_id": client.get("/api/locations").json()[0]["id"]},
        )
        after = client.get("/api/devices")

    assert after.headers["x-cache"] == "MISS"
    assert after.json()[0]["name"] == "renamed"


def test_hourly_readings_are_cached_per_device_and_range(engine):
    cache = MemoryRedis()
    with TestClient(create_app(engine=engine, cache_client=cache)) as client:
        device = add_device(client)
        url = f"/api/devices/{device['id']}/readings/hourly"
        day = client.get(url + "?hours=24")
        day_again = client.get(url + "?hours=24")
        week = client.get(url + "?hours=168")
        missing = client.get("/api/devices/999/readings/hourly")

    assert [day.headers["x-cache"], day_again.headers["x-cache"]] == ["MISS", "HIT"]
    assert week.headers["x-cache"] == "MISS"
    assert missing.status_code == 404
    assert f"noise:cache:{url}?hours=168" in cache.data
    assert not any("/999/" in key for key in cache.data)  # errors are not cached
    assert cache.ttl[f"noise:cache:{url}?hours=24"] == 60


def test_other_requests_are_not_cached(engine):
    cache = MemoryRedis()
    with TestClient(create_app(engine=engine, cache_client=cache)) as client:
        device = add_device(client)
        response = client.get(f"/api/devices/{device['id']}")
        client.get("/api/locations")

    assert "x-cache" not in response.headers
    assert cache.data == {}


def test_api_works_when_redis_is_down(engine):
    with TestClient(create_app(engine=engine, cache_client=BrokenRedis())) as client:
        add_device(client)
        response = client.get("/api/devices")
        metrics = client.get("/metrics").text.splitlines()

    assert response.status_code == 200
    assert response.headers["x-cache"] == "BYPASS"
    assert response.json()[0]["name"] == "sensor-1"
    assert 'noise_cache_requests_total{result="error"} 3.0' in metrics


def test_metrics_count_cache_hits_and_misses(engine):
    with TestClient(create_app(engine=engine, cache_client=MemoryRedis())) as client:
        client.get("/api/devices")
        client.get("/api/devices")
        client.get("/api/devices")
        metrics = client.get("/metrics").text.splitlines()

    assert 'noise_cache_requests_total{result="hit"} 2.0' in metrics
    assert 'noise_cache_requests_total{result="miss"} 1.0' in metrics
    assert 'http_requests_total{method="GET",path="/api/devices",status="200"} 3.0' in metrics


def test_without_redis_url_there_is_no_cache(engine):
    with TestClient(create_app(engine=engine)) as client:
        response = client.get("/api/devices")

    assert "x-cache" not in response.headers
