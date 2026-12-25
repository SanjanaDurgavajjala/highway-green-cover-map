"""Load data/sample_segments.geojson into PostGIS.

Safe to run repeatedly: existing segments are updated, new ones are inserted.

Usage:
    DATABASE_URL=postgresql://gcm:gcm@localhost:5432/gcm python scripts/load_data.py
"""

import json
import os
import sys
import time
from pathlib import Path

import psycopg

DATABASE_URL = os.environ.get("DATABASE_URL", "postgresql://gcm:gcm@localhost:5432/gcm")
DATA_FILE = Path(__file__).resolve().parent.parent / "data" / "sample_segments.geojson"
SCHEMA_FILE = Path(__file__).resolve().parent.parent / "db" / "init.sql"

UPSERT = """
INSERT INTO highway_segments (segment_id, highway, chainage_km, gci_2020, gci_2025, geom)
VALUES (%s, %s, %s, %s, %s, ST_SetSRID(ST_GeomFromGeoJSON(%s), 4326))
ON CONFLICT (segment_id) DO UPDATE SET
    highway = EXCLUDED.highway,
    chainage_km = EXCLUDED.chainage_km,
    gci_2020 = EXCLUDED.gci_2020,
    gci_2025 = EXCLUDED.gci_2025,
    geom = EXCLUDED.geom
"""


def connect(retries=30, delay=2.0):
    """Connect to the database, waiting for it to come up if needed."""
    last_error = None
    for _ in range(retries):
        try:
            return psycopg.connect(DATABASE_URL)
        except psycopg.OperationalError as error:
            last_error = error
            time.sleep(delay)
    sys.exit(f"Could not connect to the database: {last_error}")


def main():
    collection = json.loads(DATA_FILE.read_text(encoding="utf-8"))
    rows = []
    for feature in collection["features"]:
        props = feature["properties"]
        rows.append(
            (
                props["segment_id"],
                props["highway"],
                props["chainage_km"],
                props["gci_2020"],
                props["gci_2025"],
                json.dumps(feature["geometry"]),
            )
        )

    with connect() as conn:
        # Make sure the schema exists even if the container did not run init.sql.
        conn.execute(SCHEMA_FILE.read_text(encoding="utf-8"))
        with conn.cursor() as cur:
            cur.executemany(UPSERT, rows)
        conn.commit()
    print(f"Loaded {len(rows)} segments.")


if __name__ == "__main__":
    main()
