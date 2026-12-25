-- Schema for the highway green cover map.
-- Runs automatically on first start of the PostGIS container
-- (mounted into /docker-entrypoint-initdb.d), and is safe to re-run.

CREATE EXTENSION IF NOT EXISTS postgis;

CREATE TABLE IF NOT EXISTS highway_segments (
    segment_id  text PRIMARY KEY,
    highway     text NOT NULL,
    chainage_km numeric(7, 1) NOT NULL,
    gci_2020    numeric(5, 1) NOT NULL CHECK (gci_2020 BETWEEN 0 AND 100),
    gci_2025    numeric(5, 1) NOT NULL CHECK (gci_2025 BETWEEN 0 AND 100),
    geom        geometry(LineString, 4326) NOT NULL
);

-- Bounding-box and intersection queries use this index.
CREATE INDEX IF NOT EXISTS highway_segments_geom_gix
    ON highway_segments USING GIST (geom);

-- "Segments within N km" queries cast to geography (distances in metres),
-- so they need their own index on the cast expression.
CREATE INDEX IF NOT EXISTS highway_segments_geog_gix
    ON highway_segments USING GIST ((geom::geography));

CREATE INDEX IF NOT EXISTS highway_segments_highway_idx
    ON highway_segments (highway);
