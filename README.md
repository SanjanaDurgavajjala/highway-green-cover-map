# Highway Green Cover Map

A small web app that shows green cover along national highway corridors on a map. Highway segments are stored in **PostGIS**, served as GeoJSON by a **FastAPI** service, and drawn on a **Leaflet** map, coloured by a green cover index (GCI).

> **The data is synthetic.** The segments follow rough straight-line corridors between real cities, and the index values are random (but reproducible). They are not real measurements, and nothing here comes from NRSC, ISRO, NHAI or any other agency. The project exists to show the stack working end to end; replace the sample file with real data to use it for real work.

## What it does

- Draws highway segments on a map, coloured **poor** (index below 30), **moderate** (30 to 59) or **good** (60 and above).
- Filters by highway, by minimum index, and by year (2020 or 2025 snapshot).
- Click any segment to see its index for both years and the change.
- Click anywhere on the map to list the segments within 25 km, nearest first.
- Shows a per-highway summary: length in km, mean index, and the share of poor segments.

## Stack

| Layer | Tool | Used for |
| --- | --- | --- |
| Database | PostgreSQL + PostGIS | Storing line geometries, spatial indexes, distance and bounding-box queries |
| API | Python, FastAPI, psycopg 3 | REST endpoints that return GeoJSON and summaries |
| Frontend | Leaflet (plain JavaScript) | The map, filters and tables |
| Packaging | Docker Compose | One command to run the database and the API |
| Tests and CI | pytest, GitHub Actions | API tests against a real PostGIS service |

## Quick start with Docker

You need Docker and Docker Compose.

```bash
git clone https://github.com/<your-username>/highway-green-cover-map.git
cd highway-green-cover-map
docker compose up --build
```

Then open <http://localhost:8000>. The first start creates the schema, loads the sample data, and starts the API. Interactive API docs are at <http://localhost:8000/docs>.

To stop it, press `Ctrl+C`, then run `docker compose down` (add `-v` to also delete the database volume).

## Run without Docker

You need Python 3.10 or newer and a PostgreSQL server with PostGIS installed.

```bash
# 1. Create the database and user
createdb gcm            # or: psql -c "CREATE DATABASE gcm"
psql -c "CREATE ROLE gcm LOGIN PASSWORD 'gcm' SUPERUSER"   # SUPERUSER is needed to create the PostGIS extension; use a narrower role in production

# 2. Install dependencies
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements-dev.txt

# 3. Create the schema and load the sample data
export DATABASE_URL=postgresql://gcm:gcm@localhost:5432/gcm
python scripts/load_data.py

# 4. Start the API and the map
uvicorn app.main:app --reload
```

Open <http://localhost:8000>.

## API

All endpoints are `GET` and return JSON.

| Endpoint | What it returns | Parameters |
| --- | --- | --- |
| `/api/health` | `{"status": "ok", "postgis": "<version>"}` | none |
| `/api/highways` | List of highway labels | none |
| `/api/segments` | GeoJSON `FeatureCollection` of segments | `year` (2020 or 2025, default 2025), `highway`, `min_gci`, `max_gci` (0 to 100), `bbox` (`min_lon,min_lat,max_lon,max_lat`), `limit` |
| `/api/nearby` | Segments within a radius of a point, nearest first | `lat`, `lon` (required), `radius_km` (default 25), `year`, `limit` |
| `/api/summary` | Per-highway length, mean index, mean change 2020 to 2025, and percent poor | `year` |

Examples:

```bash
# Segments in good condition on one highway
curl "http://localhost:8000/api/segments?highway=NH65%20(Hyderabad%20-%20Vijayawada)&min_gci=60"

# Segments within 10 km of central Hyderabad
curl "http://localhost:8000/api/nearby?lat=17.385&lon=78.4867&radius_km=10"

# Segments inside a bounding box
curl "http://localhost:8000/api/segments?bbox=78.2,17.0,78.7,17.6"
```

Invalid input (an unknown year, a malformed `bbox`, an out-of-range latitude) returns HTTP 422 with an explanation.

## Project structure

```
app/
  main.py              FastAPI app and all endpoints
  static/index.html    Leaflet map, filters and tables
db/init.sql            Table definition and spatial indexes
data/
  sample_segments.geojson   217 synthetic segments on 3 corridors
scripts/
  generate_sample_data.py   Rebuilds the sample file (seeded, reproducible)
  load_data.py              Loads a GeoJSON file into PostGIS (safe to re-run)
tests/
  test_api.py          API tests against a real database
  test_data.py         Checks on the sample file (no database needed)
.github/workflows/ci.yml   Runs the tests on every push
Dockerfile, docker-compose.yml
```

## How it works

- **Schema.** One table, `highway_segments`, with a `geometry(LineString, 4326)` column and the index for 2020 and 2025. A GiST index on the geometry speeds up bounding-box queries. A second GiST index on `geom::geography` speeds up the "within N km" queries, which use `ST_DWithin` on the `geography` type so distances are in metres.
- **GeoJSON in SQL.** `/api/segments` builds the GeoJSON inside PostgreSQL with `jsonb_build_object` and `ST_AsGeoJSON`, so the API passes the result straight through instead of building features in Python.
- **Safe queries.** Every user value is passed as a bound parameter. The only text placed into SQL is a column name chosen from a fixed dictionary (`YEAR_COLUMNS`), so the `year` parameter cannot inject SQL. A test covers an injection attempt.
- **Frontend.** Plain JavaScript with no build step. Popups and tables are built with DOM calls (`textContent`), not `innerHTML`, so data values are never interpreted as HTML.

## Using your own data

1. Prepare a GeoJSON file of `LineString` features in WGS 84 (EPSG:4326). Each feature needs these properties: `segment_id` (unique text), `highway` (text), `chainage_km` (number), `gci_2020` and `gci_2025` (numbers from 0 to 100).
2. Save it as `data/sample_segments.geojson`, or edit `DATA_FILE` in `scripts/load_data.py`.
3. Run `python scripts/load_data.py` (or restart Docker Compose). Existing segment IDs are updated and new ones are added.

If your index is on a different scale or you have other years, change the columns in `db/init.sql`, `YEAR_COLUMNS` and the class limits (`POOR_BELOW`, `GOOD_FROM`) in `app/main.py`, and the matching legend in `app/static/index.html`.

## Tests

```bash
export DATABASE_URL=postgresql://gcm:gcm@localhost:5432/gcm
python scripts/load_data.py
pytest -v
```

The API tests need a running database with the data loaded and are skipped if none is reachable. The data tests always run. GitHub Actions runs everything against a PostGIS service container on every push.

## Limitations

- The data is synthetic, and the geometry is a straight-line approximation of each corridor, not the surveyed road alignment.
- Only two year snapshots are supported, and the year is limited to 2020 and 2025.
- A new database connection is opened for each request. That is fine for a demo; use a connection pool for heavier traffic.
- No authentication, and the default database password is for local use only.
- The map loads Leaflet from a CDN and tiles from OpenStreetMap, so it needs an internet connection.

## Ideas for next steps

- Load real segment data and compare the index across more years.
- Add a time slider and a chart of the index along a highway by chainage.
- Serve vector tiles or WMS layers from GeoServer for large datasets.
- Port the frontend to React and add a mobile layout.
- Add a connection pool and caching for the summary endpoint.

## Licence

MIT. See [LICENSE](LICENSE).

Map tiles &copy; OpenStreetMap contributors.
