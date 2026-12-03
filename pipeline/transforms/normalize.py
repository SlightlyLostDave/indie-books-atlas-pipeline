import re
import struct

import phonenumbers

_POSTAL_RE = re.compile(r"^([A-Za-z]\d[A-Za-z])\s*(\d[A-Za-z]\d)$")
_INSTAGRAM_URL_RE = re.compile(
    r"(?:https?://)?(?:www\.)?instagram\.com/([A-Za-z0-9_.]+)/?", re.IGNORECASE
)


def normalize_phone(raw: str | None, default_region: str = "CA") -> str | None:
    """Return E.164 phone string or None if unparseable. Never raises."""
    if not raw:
        return None
    try:
        number = phonenumbers.parse(raw, default_region)
        if phonenumbers.is_valid_number(number):
            return phonenumbers.format_number(number, phonenumbers.PhoneNumberFormat.E164)
        return None
    except phonenumbers.NumberParseException:
        return None


def normalize_postal_code(raw: str | None) -> str | None:
    """Return 'A1A 1A1' formatted Canadian postal code or None if invalid."""
    if not raw:
        return None
    match = _POSTAL_RE.match(raw.strip())
    if not match:
        return None
    return f"{match.group(1).upper()} {match.group(2).upper()}"


def normalize_website(raw: str | None) -> str | None:
    """Ensure URL has https scheme. Return None if empty."""
    if not raw:
        return None
    url = raw.strip().rstrip("/")
    if not url:
        return None
    if not url.startswith(("http://", "https://")):
        url = f"https://{url}"
    return url


def _clean(value: object) -> str | None:
    if not isinstance(value, str):
        return None
    cleaned = " ".join(value.split())
    return cleaned or None


def build_address_lines(tags: dict | None) -> tuple[str | None, str | None]:
    """
    Build (address_line1, address_line2) from OSM addr:* tags. Never raises.

    line1: "{addr:housenumber} {addr:street}", or the street alone, else addr:full.
           A housenumber without a street is not a usable address → None.
    line2: addr:unit, prefixed with "Unit " unless it already starts with a
           designator word (e.g. "Suite 200", "Bureau 3"). "2", "B", "#4" → "Unit …".
    """
    if not tags:
        return None, None

    housenumber = _clean(tags.get("addr:housenumber"))
    street = _clean(tags.get("addr:street"))

    if street:
        line1 = f"{housenumber} {street}" if housenumber else street
    else:
        line1 = _clean(tags.get("addr:full"))

    unit = _clean(tags.get("addr:unit"))
    if unit:
        first_word = unit.split(" ", 1)[0]
        if not (first_word.isalpha() and len(first_word) > 1):
            unit = f"Unit {unit}"

    return line1, unit


def normalize_instagram(raw: str | None) -> str | None:
    """Return bare Instagram handle without @ or URL prefix. None if empty."""
    if not raw:
        return None
    url_match = _INSTAGRAM_URL_RE.search(raw)
    if url_match:
        return url_match.group(1)
    handle = raw.strip().lstrip("@")
    return handle if handle else None


_EWKB_SRID_FLAG = 0x20000000


def ewkb_point_to_lnglat(value: object) -> tuple[float, float] | None:
    """Decode a PostGIS (E)WKB hex point, as Supabase returns geography columns. Never raises."""
    if not isinstance(value, str):
        return None
    try:
        raw = bytes.fromhex(value)
        order = "<" if raw[0] == 1 else ">"
        (geom_type,) = struct.unpack(f"{order}I", raw[1:5])
        offset = 9 if geom_type & _EWKB_SRID_FLAG else 5
        if geom_type & 0xFF != 1:  # not a Point
            return None
        lng, lat = struct.unpack(f"{order}dd", raw[offset : offset + 16])
        return lng, lat
    except (ValueError, IndexError, struct.error):
        return None


def location_unchanged(stored: object, new: object, tolerance: float = 1e-7) -> bool:
    """
    True when a stored location (EWKB hex or "POINT(lng lat)") is the same point as the
    new "POINT(lng lat)" string. Used to avoid spurious location diffs every sync.
    """
    if stored == new:
        return True
    old_pt = ewkb_point_to_lnglat(stored) or _parse_wkt_point(stored)
    new_pt = _parse_wkt_point(new)
    if not old_pt or not new_pt:
        return False
    return all(abs(a - b) <= tolerance for a, b in zip(old_pt, new_pt, strict=True))


_WKT_POINT_RE = re.compile(r"^\s*POINT\s*\(\s*(\S+)\s+(\S+)\s*\)\s*$", re.IGNORECASE)


def _parse_wkt_point(value: object) -> tuple[float, float] | None:
    if not isinstance(value, str):
        return None
    match = _WKT_POINT_RE.match(value)
    if not match:
        return None
    try:
        return float(match.group(1)), float(match.group(2))
    except ValueError:
        return None
