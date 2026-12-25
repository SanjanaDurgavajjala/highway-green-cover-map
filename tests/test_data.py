"""Checks on the sample data file. These need no database."""

import json
from pathlib import Path

DATA_FILE = Path(__file__).resolve().parent.parent / "data" / "sample_segments.geojson"


def load():
    return json.loads(DATA_FILE.read_text(encoding="utf-8"))["features"]


def test_file_has_segments():
    assert len(load()) > 100


def test_segment_ids_are_unique():
    ids = [f["properties"]["segment_id"] for f in load()]
    assert len(ids) == len(set(ids))


def test_geometry_is_a_line_inside_india():
    for feature in load():
        geometry = feature["geometry"]
        assert geometry["type"] == "LineString"
        for lon, lat in geometry["coordinates"]:
            assert 68 <= lon <= 98
            assert 6 <= lat <= 36


def test_index_values_are_between_0_and_100():
    for feature in load():
        props = feature["properties"]
        assert 0 <= props["gci_2020"] <= 100
        assert 0 <= props["gci_2025"] <= 100
