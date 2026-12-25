"""API tests. They run against a real PostGIS database.

Start the database and load the data first (see the README), then:
    DATABASE_URL=postgresql://gcm:gcm@localhost:5432/gcm pytest
If no database is reachable, these tests are skipped.
"""

import os

import psycopg
import pytest
from fastapi.testclient import TestClient

from app.main import DATABASE_URL, app

os.environ.setdefault("DATABASE_URL", DATABASE_URL)


def database_ready() -> bool:
    try:
        with psycopg.connect(DATABASE_URL, connect_timeout=2) as conn:
            return conn.execute("SELECT count(*) FROM highway_segments").fetchone()[0] > 0
    except psycopg.Error:
        return False


pytestmark = pytest.mark.skipif(not database_ready(), reason="PostGIS database not ready")
client = TestClient(app)


def test_health_reports_postgis():
    body = client.get("/api/health").json()
    assert body["status"] == "ok"
    assert body["postgis"]


def test_highways_lists_three_corridors():
    assert len(client.get("/api/highways").json()) == 3


def test_segments_returns_geojson():
    body = client.get("/api/segments").json()
    assert body["type"] == "FeatureCollection"
    assert len(body["features"]) > 100
    feature = body["features"][0]
    assert feature["geometry"]["type"] == "LineString"
    assert feature["properties"]["category"] in {"poor", "moderate", "good"}


def test_segments_filter_by_index_and_highway():
    body = client.get(
        "/api/segments", params={"min_gci": 60, "highway": "NH65 (Hyderabad - Vijayawada)"}
    ).json()
    for feature in body["features"]:
        assert feature["properties"]["gci"] >= 60
        assert feature["properties"]["highway"] == "NH65 (Hyderabad - Vijayawada)"
        assert feature["properties"]["category"] == "good"


def test_segments_filter_by_bounding_box():
    # A box around Hyderabad only.
    body = client.get("/api/segments", params={"bbox": "78.2,17.0,78.7,17.6"}).json()
    assert 0 < len(body["features"]) < 20


def test_year_changes_the_index_used():
    new = client.get("/api/segments", params={"year": 2025, "limit": 1}).json()
    old = client.get("/api/segments", params={"year": 2020, "limit": 1}).json()
    assert new["features"][0]["properties"]["gci"] == new["features"][0]["properties"]["gci_2025"]
    assert old["features"][0]["properties"]["gci"] == old["features"][0]["properties"]["gci_2020"]


def test_nearby_orders_by_distance():
    body = client.get("/api/nearby", params={"lat": 17.385, "lon": 78.4867, "radius_km": 30}).json()
    distances = [r["distance_km"] for r in body["results"]]
    assert distances and distances == sorted(distances)
    assert distances[0] < 1  # Hyderabad is the start of two corridors


def test_summary_has_one_row_per_highway():
    body = client.get("/api/summary").json()
    assert len(body["highways"]) == 3
    assert all(0 <= row["percent_poor"] <= 100 for row in body["highways"])


@pytest.mark.parametrize(
    "path, params",
    [
        ("/api/segments", {"year": 1999}),
        ("/api/segments", {"min_gci": 80, "max_gci": 20}),
        ("/api/segments", {"bbox": "not,a,box"}),
        ("/api/segments", {"bbox": "80,10,70,20"}),
        ("/api/nearby", {"lat": 200, "lon": 78}),
        ("/api/nearby", {"lon": 78}),
    ],
)
def test_bad_input_is_rejected(path, params):
    assert client.get(path, params=params).status_code == 422


def test_sql_injection_attempt_is_harmless():
    body = client.get("/api/segments", params={"highway": "x'; DROP TABLE highway_segments; --"})
    assert body.status_code == 200
    assert body.json()["features"] == []
    assert client.get("/api/highways").status_code == 200
