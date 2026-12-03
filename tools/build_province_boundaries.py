"""
One-off dev tool: build pipeline/data/ca_provinces.geojson from Natural Earth.

Downloads the Natural Earth 10m admin-1 states/provinces layer (public domain), keeps
only Canadian provinces/territories, reduces properties to {"code": "ON"}, and rounds
coordinates to 4 decimals (~11 m). The output is committed; the pipeline never
downloads boundaries at runtime.

Usage:
    python tools/build_province_boundaries.py
"""

import json
from pathlib import Path

import httpx
from tenacity import retry, stop_after_attempt, wait_exponential

SOURCE_URL = (
    "https://raw.githubusercontent.com/nvkelso/natural-earth-vector/master/"
    "geojson/ne_10m_admin_1_states_provinces.geojson"
)
OUTPUT = Path(__file__).resolve().parent.parent / "pipeline" / "data" / "ca_provinces.geojson"
PRECISION = 4


@retry(stop=stop_after_attempt(4), wait=wait_exponential(multiplier=2, min=4, max=60))
def _download(url: str) -> dict:
    with httpx.Client(timeout=300.0, follow_redirects=True) as client:
        response = client.get(url)
        response.raise_for_status()
        return response.json()


def _round_ring(ring: list) -> list:
    out: list = []
    for lng, lat, *_ in ring:
        point = [round(lng, PRECISION), round(lat, PRECISION)]
        if not out or out[-1] != point:
            out.append(point)
    return out


def _polygons(geometry: dict) -> list:
    if geometry["type"] == "Polygon":
        polys = [geometry["coordinates"]]
    elif geometry["type"] == "MultiPolygon":
        polys = geometry["coordinates"]
    else:
        raise ValueError(f"unexpected geometry type {geometry['type']}")
    rounded = []
    for poly in polys:
        rings = [_round_ring(ring) for ring in poly]
        rings = [ring for ring in rings if len(ring) >= 4]
        if rings:
            rounded.append(rings)
    return rounded


def main() -> None:
    data = _download(SOURCE_URL)
    features = []
    for feature in data["features"]:
        props = feature["properties"]
        if props.get("iso_a2") != "CA":
            continue
        code = props.get("postal")
        if not code or len(code) != 2:
            raise ValueError(f"missing postal code for {props.get('name')}")
        features.append(
            {
                "type": "Feature",
                "properties": {"code": code},
                "geometry": {"type": "MultiPolygon", "coordinates": _polygons(feature["geometry"])},
            }
        )

    codes = sorted(f["properties"]["code"] for f in features)
    if len(codes) != 13:
        raise ValueError(f"expected 13 provinces/territories, got {codes}")

    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT.write_text(
        json.dumps({"type": "FeatureCollection", "features": features}, separators=(",", ":")),
        encoding="utf-8",
    )
    print(f"wrote {OUTPUT} ({OUTPUT.stat().st_size / 1_000_000:.2f} MB): {', '.join(codes)}")


if __name__ == "__main__":
    main()
