import json
import math
from functools import cache
from pathlib import Path

NAME_TO_CODE: dict[str, str] = {
    "Alberta": "AB",
    "British Columbia": "BC",
    "Manitoba": "MB",
    "New Brunswick": "NB",
    "Newfoundland and Labrador": "NL",
    "Northwest Territories": "NT",
    "Nova Scotia": "NS",
    "Nunavut": "NU",
    "Ontario": "ON",
    "Prince Edward Island": "PE",
    "Quebec": "QC",
    "Saskatchewan": "SK",
    "Yukon": "YT",
}

CODE_TO_NAME: dict[str, str] = {v: k for k, v in NAME_TO_CODE.items()}

_ALL_CODES = set(NAME_TO_CODE.values())


def normalize_province(raw: str | None) -> str | None:
    """Return two-letter province code from either a full name or existing code."""
    if not raw:
        return None
    stripped = raw.strip()
    upper = stripped.upper()
    if upper in _ALL_CODES:
        return upper
    return NAME_TO_CODE.get(stripped) or NAME_TO_CODE.get(_ALIASES.get(stripped.lower(), ""))


_ALIASES: dict[str, str] = {
    "québec": "Quebec",
    "quebec": "Quebec",
    "ontario": "Ontario",
    "british columbia": "British Columbia",
    "colombie-britannique": "British Columbia",
    "alberta": "Alberta",
    "manitoba": "Manitoba",
    "saskatchewan": "Saskatchewan",
    "nova scotia": "Nova Scotia",
    "nouvelle-écosse": "Nova Scotia",
    "new brunswick": "New Brunswick",
    "nouveau-brunswick": "New Brunswick",
    "prince edward island": "Prince Edward Island",
    "île-du-prince-édouard": "Prince Edward Island",
    "newfoundland and labrador": "Newfoundland and Labrador",
    "terre-neuve-et-labrador": "Newfoundland and Labrador",
    "yukon": "Yukon",
    "northwest territories": "Northwest Territories",
    "territoires du nord-ouest": "Northwest Territories",
    "nunavut": "Nunavut",
}

# First letter of a Canadian postal code (FSA) → province.
_POSTAL_PREFIX: dict[str, str] = {
    "A": "NL",
    "B": "NS",
    "C": "PE",
    "E": "NB",
    "G": "QC",
    "H": "QC",
    "J": "QC",
    "K": "ON",
    "L": "ON",
    "M": "ON",
    "N": "ON",
    "P": "ON",
    "R": "MB",
    "S": "SK",
    "T": "AB",
    "V": "BC",
    "Y": "YT",
}
_NUNAVUT_FSAS = {"X0A", "X0B", "X0C"}


def province_from_postal_code(postal_code: str | None) -> str | None:
    """Derive province code from a Canadian postal code's first letter(s). Never raises."""
    if not postal_code or not isinstance(postal_code, str):
        return None
    code = postal_code.strip().upper()
    if not code:
        return None
    if code[0] == "X":
        return "NU" if code[:3] in _NUNAVUT_FSAS else "NT"
    return _POSTAL_PREFIX.get(code[0])


# --- Coordinates → province (offline point-in-polygon) ---
# Boundaries: Natural Earth 10m admin-1, see pipeline/data/README.md.

_BOUNDARIES_PATH = Path(__file__).resolve().parent.parent / "data" / "ca_provinces.geojson"
_CANADA_BBOX = (41.6, 83.2, -141.1, -52.5)  # min_lat, max_lat, min_lng, max_lng
# Coarse coastlines can put waterfront stores just offshore; accept the nearest
# province boundary within this distance when no polygon contains the point.
_COASTAL_TOLERANCE_KM = 10.0
_KM_PER_DEGREE = 111.32


@cache
def _load_polygons() -> list[tuple[str, tuple[float, float, float, float], list[list]]]:
    """Return [(code, (min_lng, min_lat, max_lng, max_lat), rings)] for every polygon."""
    data = json.loads(_BOUNDARIES_PATH.read_text(encoding="utf-8"))
    polygons = []
    for feature in data["features"]:
        code = feature["properties"]["code"]
        for rings in feature["geometry"]["coordinates"]:
            outer = rings[0]
            lngs = [p[0] for p in outer]
            lats = [p[1] for p in outer]
            polygons.append((code, (min(lngs), min(lats), max(lngs), max(lats)), rings))
    return polygons


def _in_rings(lng: float, lat: float, rings: list[list]) -> bool:
    """Even-odd ray casting across all rings (outer + holes)."""
    inside = False
    for ring in rings:
        j = len(ring) - 1
        for i in range(len(ring)):
            xi, yi = ring[i]
            xj, yj = ring[j]
            if (yi > lat) != (yj > lat) and lng < (xj - xi) * (lat - yi) / (yj - yi) + xi:
                inside = not inside
            j = i
    return inside


def _segment_distance_sq(px: float, py: float, ax: float, ay: float, bx: float, by: float) -> float:
    dx, dy = bx - ax, by - ay
    length_sq = dx * dx + dy * dy
    t = 0.0 if length_sq == 0 else max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / length_sq))
    cx, cy = ax + t * dx - px, ay + t * dy - py
    return cx * cx + cy * cy


def _nearest_within_tolerance(lng: float, lat: float) -> str | None:
    """Province whose boundary is nearest the point, if within _COASTAL_TOLERANCE_KM."""
    scale = math.cos(math.radians(lat))  # shrink longitude degrees to match latitude degrees
    tol_deg = _COASTAL_TOLERANCE_KM / _KM_PER_DEGREE
    px, py = lng * scale, lat
    best_code, best_sq = None, tol_deg * tol_deg
    for code, (min_lng, min_lat, max_lng, max_lat), rings in _load_polygons():
        if (
            lat < min_lat - tol_deg
            or lat > max_lat + tol_deg
            or (lng - max_lng) * scale > tol_deg
            or (min_lng - lng) * scale > tol_deg
        ):
            continue
        for ring in rings:
            for i in range(1, len(ring)):
                d_sq = _segment_distance_sq(
                    px,
                    py,
                    ring[i - 1][0] * scale,
                    ring[i - 1][1],
                    ring[i][0] * scale,
                    ring[i][1],
                )
                if d_sq < best_sq:
                    best_code, best_sq = code, d_sq
    return best_code


def province_from_coordinates(lat: object, lng: object) -> str | None:
    """Derive province code from WGS84 coordinates. Never raises; None outside Canada."""
    if not all(isinstance(v, int | float) and not isinstance(v, bool) for v in (lat, lng)):
        return None
    lat_f, lng_f = float(lat), float(lng)  # type: ignore[arg-type]
    if math.isnan(lat_f) or math.isnan(lng_f):
        return None
    min_lat, max_lat, min_lng, max_lng = _CANADA_BBOX
    if not (min_lat <= lat_f <= max_lat and min_lng <= lng_f <= max_lng):
        return None
    try:
        for code, (b_min_lng, b_min_lat, b_max_lng, b_max_lat), rings in _load_polygons():
            if b_min_lng <= lng_f <= b_max_lng and b_min_lat <= lat_f <= b_max_lat:
                if _in_rings(lng_f, lat_f, rings):
                    return code
        return _nearest_within_tolerance(lng_f, lat_f)
    except (OSError, ValueError, KeyError, IndexError, TypeError):
        return None
