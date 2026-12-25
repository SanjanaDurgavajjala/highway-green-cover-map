"""FastAPI service that serves highway green cover segments from PostGIS."""

import os
from pathlib import Path
from typing import Iterator, Optional

import psycopg
from fastapi import Depends, FastAPI, HTTPException, Query
from fastapi.staticfiles import StaticFiles
from psycopg.rows import dict_row

DATABASE_URL = os.environ.get("DATABASE_URL", "postgresql://gcm:gcm@localhost:5432/gcm")
STATIC_DIR = Path(__file__).parent / "static"

# Class limits for the green cover index (0-100). The frontend uses the same ones.
POOR_BELOW = 30
GOOD_FROM = 60

# The year picks a column. Only these values are ever put into SQL text,
# so user input never reaches the query string.
YEAR_COLUMNS = {2020: "gci_2020", 2025: "gci_2025"}

app = FastAPI(
    title="Highway Green Cover Map API",
    description="Serves highway segments and their green cover index from PostGIS.",
    version="1.0.0",
)


def get_conn() -> Iterator[psycopg.Connection]:
    """One database connection per request."""
    try:
        conn = psycopg.connect(DATABASE_URL, row_factory=dict_row)
    except psycopg.OperationalError as error:
        raise HTTPException(status_code=503, detail="Database unavailable") from error
    try:
        yield conn
    finally:
        conn.close()


def gci_column(year: int) -> str:
    if year not in YEAR_COLUMNS:
        raise HTTPException(
            status_code=422, detail=f"year must be one of {sorted(YEAR_COLUMNS)}"
        )
    return YEAR_COLUMNS[year]


def parse_bbox(bbox: Optional[str]):
    """Turn 'min_lon,min_lat,max_lon,max_lat' into four floats."""
    if bbox is None:
        return None
    try:
        min_lon, min_lat, max_lon, max_lat = (float(v) for v in bbox.split(","))
    except ValueError:
        raise HTTPException(
            status_code=422, detail="bbox must be 'min_lon,min_lat,max_lon,max_lat'"
        )
    if not (-180 <= min_lon < max_lon <= 180 and -90 <= min_lat < max_lat <= 90):
        raise HTTPException(status_code=422, detail="bbox values are out of range")
    return min_lon, min_lat, max_lon, max_lat


@app.get("/api/health")
def health(conn: psycopg.Connection = Depends(get_conn)):
    """Check that the API can reach the database and that PostGIS is installed."""
    row = conn.execute("SELECT PostGIS_Version() AS postgis").fetchone()
    return {"status": "ok", "postgis": row["postgis"]}


@app.get("/api/highways")
def highways(conn: psycopg.Connection = Depends(get_conn)):
    """List the highways in the database."""
    rows = conn.execute(
        "SELECT DISTINCT highway FROM highway_segments ORDER BY highway"
    ).fetchall()
    return [row["highway"] for row in rows]


@app.get("/api/segments")
def segments(
    year: int = Query(2025, description="Which GCI snapshot to colour by"),
    highway: Optional[str] = Query(None, description="Exact highway label"),
    min_gci: float = Query(0, ge=0, le=100),
    max_gci: float = Query(100, ge=0, le=100),
    bbox: Optional[str] = Query(None, description="min_lon,min_lat,max_lon,max_lat"),
    limit: int = Query(2000, ge=1, le=10000),
    conn: psycopg.Connection = Depends(get_conn),
):
    """Return segments as a GeoJSON FeatureCollection."""
    if min_gci > max_gci:
        raise HTTPException(status_code=422, detail="min_gci must not exceed max_gci")
    column = gci_column(year)

    conditions = [f"{column} BETWEEN %s AND %s"]
    params: list = [min_gci, max_gci]
    if highway:
        conditions.append("highway = %s")
        params.append(highway)
    box = parse_bbox(bbox)
    if box:
        conditions.append("ST_Intersects(geom, ST_MakeEnvelope(%s, %s, %s, %s, 4326))")
        params.extend(box)

    query = f"""
        SELECT jsonb_build_object(
            'type', 'FeatureCollection',
            'features', COALESCE(jsonb_agg(feature), '[]'::jsonb)
        ) AS collection
        FROM (
            SELECT jsonb_build_object(
                'type', 'Feature',
                'geometry', ST_AsGeoJSON(geom)::jsonb,
                'properties', jsonb_build_object(
                    'segment_id', segment_id,
                    'highway', highway,
                    'chainage_km', chainage_km,
                    'gci', {column},
                    'gci_2020', gci_2020,
                    'gci_2025', gci_2025,
                    'change', round(gci_2025 - gci_2020, 1),
                    'category', CASE
                        WHEN {column} < %s THEN 'poor'
                        WHEN {column} < %s THEN 'moderate'
                        ELSE 'good'
                    END
                )
            ) AS feature
            FROM highway_segments
            WHERE {" AND ".join(conditions)}
            ORDER BY highway, chainage_km
            LIMIT %s
        ) t
    """
    # Placeholders appear in this order: CASE limits, WHERE conditions, LIMIT.
    values = [POOR_BELOW, GOOD_FROM, *params, limit]
    return conn.execute(query, values).fetchone()["collection"]


@app.get("/api/nearby")
def nearby(
    lat: float = Query(..., ge=-90, le=90),
    lon: float = Query(..., ge=-180, le=180),
    radius_km: float = Query(25, gt=0, le=500),
    year: int = Query(2025),
    limit: int = Query(20, ge=1, le=200),
    conn: psycopg.Connection = Depends(get_conn),
):
    """Segments within radius_km of a point, nearest first."""
    column = gci_column(year)
    query = f"""
        WITH pt AS (
            SELECT ST_SetSRID(ST_MakePoint(%s, %s), 4326)::geography AS g
        )
        SELECT segment_id, highway, chainage_km, {column} AS gci,
               round((ST_Distance(geom::geography, pt.g) / 1000)::numeric, 2) AS distance_km
        FROM highway_segments, pt
        WHERE ST_DWithin(geom::geography, pt.g, %s)
        ORDER BY ST_Distance(geom::geography, pt.g)
        LIMIT %s
    """
    rows = conn.execute(query, (lon, lat, radius_km * 1000, limit)).fetchall()
    return {"lat": lat, "lon": lon, "radius_km": radius_km, "results": rows}


@app.get("/api/summary")
def summary(
    year: int = Query(2025),
    conn: psycopg.Connection = Depends(get_conn),
):
    """Per-highway totals: length, average GCI and share of poor segments."""
    column = gci_column(year)
    query = f"""
        SELECT highway,
               count(*) AS segments,
               round((sum(ST_Length(geom::geography)) / 1000)::numeric, 1) AS length_km,
               round(avg({column}), 1) AS mean_gci,
               round(avg(gci_2025 - gci_2020), 1) AS mean_change_2020_2025,
               round(100.0 * count(*) FILTER (WHERE {column} < %s) / count(*), 1)
                   AS percent_poor
        FROM highway_segments
        GROUP BY highway
        ORDER BY highway
    """
    return {"year": year, "highways": conn.execute(query, (POOR_BELOW,)).fetchall()}


# Serve the Leaflet page last so it does not shadow /api routes.
app.mount("/", StaticFiles(directory=STATIC_DIR, html=True), name="static")
