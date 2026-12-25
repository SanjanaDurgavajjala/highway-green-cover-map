"""Generate SYNTHETIC highway segment data for the demo.

The segments follow rough corridors between real cities, split into ~5 km pieces.
The geometry is a straight-line approximation, not surveyed road alignment, and the
green cover index (GCI) values are random but reproducible. They are NOT real
measurements. Replace data/sample_segments.geojson with your own data to use the app
for real work.

Usage:
    python scripts/generate_sample_data.py
"""

import json
import math
import random
from pathlib import Path

SEED = 42
SEGMENT_KM = 5.0
OUTPUT = Path(__file__).resolve().parent.parent / "data" / "sample_segments.geojson"

# (highway label, [(lon, lat), ...] waypoints between real cities)
CORRIDORS = [
    (
        "NH44 (Hyderabad - Bengaluru)",
        [
            (78.4867, 17.3850),  # Hyderabad
            (78.1400, 16.7700),  # Jadcherla
            (78.0373, 15.8281),  # Kurnool
            (77.6000, 14.6800),  # Anantapur
            (77.5946, 12.9716),  # Bengaluru
        ],
    ),
    (
        "NH65 (Hyderabad - Vijayawada)",
        [
            (78.4867, 17.3850),  # Hyderabad
            (79.6200, 17.1400),  # Suryapet
            (80.6480, 16.5062),  # Vijayawada
        ],
    ),
    (
        "NH48 (Bengaluru - Chennai)",
        [
            (77.5946, 12.9716),  # Bengaluru
            (78.2138, 12.5266),  # Krishnagiri
            (79.1325, 12.9165),  # Vellore
            (80.2707, 13.0827),  # Chennai
        ],
    ),
]


def haversine_km(a, b):
    """Great-circle distance in km between two (lon, lat) points."""
    lon1, lat1, lon2, lat2 = map(math.radians, (a[0], a[1], b[0], b[1]))
    h = (
        math.sin((lat2 - lat1) / 2) ** 2
        + math.cos(lat1) * math.cos(lat2) * math.sin((lon2 - lon1) / 2) ** 2
    )
    return 2 * 6371.0088 * math.asin(math.sqrt(h))


def resample(waypoints, step_km):
    """Return points along the polyline every step_km, with cumulative km for each."""
    points = [waypoints[0]]
    cumulative = [0.0]
    carried = 0.0  # distance already travelled since the last emitted point
    total = 0.0
    for start, end in zip(waypoints, waypoints[1:]):
        leg = haversine_km(start, end)
        position = step_km - carried
        while position <= leg:
            t = position / leg
            points.append(
                (start[0] + (end[0] - start[0]) * t, start[1] + (end[1] - start[1]) * t)
            )
            cumulative.append(total + position)
            position += step_km
        carried = leg - (position - step_km)
        total += leg
    if points[-1] != waypoints[-1]:
        points.append(waypoints[-1])
        cumulative.append(total)
    return points, cumulative


def clamp(value, low=0.0, high=100.0):
    return max(low, min(high, value))


def main():
    rng = random.Random(SEED)
    features = []
    for corridor_index, (highway, waypoints) in enumerate(CORRIDORS):
        points, cumulative = resample(waypoints, SEGMENT_KM)
        phase = rng.uniform(0, math.tau)
        base = rng.uniform(40, 60)
        for i in range(len(points) - 1):
            # Slowly varying signal plus noise, so neighbouring segments look similar.
            signal = 18 * math.sin(i / 7 + phase) + 8 * math.sin(i / 2.3)
            gci_2020 = clamp(base + signal + rng.gauss(0, 5))
            # Most segments change a little; a few lose or gain a lot.
            shift = rng.gauss(1.5, 4)
            if rng.random() < 0.08:
                shift -= rng.uniform(10, 20)
            gci_2025 = clamp(gci_2020 + shift)
            segment_id = f"C{corridor_index + 1}-{i + 1:03d}"
            features.append(
                {
                    "type": "Feature",
                    "geometry": {
                        "type": "LineString",
                        "coordinates": [
                            [round(points[i][0], 5), round(points[i][1], 5)],
                            [round(points[i + 1][0], 5), round(points[i + 1][1], 5)],
                        ],
                    },
                    "properties": {
                        "segment_id": segment_id,
                        "highway": highway,
                        "chainage_km": round(cumulative[i], 1),
                        "gci_2020": round(gci_2020, 1),
                        "gci_2025": round(gci_2025, 1),
                    },
                }
            )

    collection = {
        "type": "FeatureCollection",
        "name": "sample_segments",
        "description": "SYNTHETIC demo data. Not real measurements.",
        "features": features,
    }
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT.write_text(json.dumps(collection, indent=1) + "\n", encoding="utf-8")
    print(f"Wrote {len(features)} segments to {OUTPUT}")


if __name__ == "__main__":
    main()
