import math

import pytest

from pipeline.utils.provinces import NAME_TO_CODE, province_from_coordinates

CAPITALS_AND_CITIES = [
    ("Toronto", 43.6532, -79.3832, "ON"),
    ("Montréal", 45.5017, -73.5673, "QC"),
    ("Vancouver", 49.2827, -123.1207, "BC"),
    ("Calgary", 51.0447, -114.0719, "AB"),
    ("Regina", 50.4452, -104.6189, "SK"),
    ("Winnipeg", 49.8951, -97.1384, "MB"),
    ("Fredericton", 45.9636, -66.6431, "NB"),
    ("Halifax", 44.6488, -63.5752, "NS"),
    ("Charlottetown", 46.2382, -63.1311, "PE"),
    ("St. John's", 47.5615, -52.7126, "NL"),
    ("Whitehorse", 60.7212, -135.0568, "YT"),
    ("Yellowknife", 62.4540, -114.3718, "NT"),
    ("Iqaluit", 63.7467, -68.5170, "NU"),
]


class TestProvinceFromCoordinates:
    @pytest.mark.parametrize(("city", "lat", "lng", "expected"), CAPITALS_AND_CITIES)
    def test_known_cities(self, city, lat, lng, expected):
        assert province_from_coordinates(lat, lng) == expected

    def test_every_province_covered(self):
        assert {c[3] for c in CAPITALS_AND_CITIES} == set(NAME_TO_CODE.values())

    def test_ottawa_gatineau_border(self):
        assert province_from_coordinates(45.40, -75.69) == "ON"
        assert province_from_coordinates(45.48, -75.70) == "QC"

    def test_lloydminster_border(self):
        assert province_from_coordinates(53.278, -110.005) == "AB"
        assert province_from_coordinates(53.278, -109.980) == "SK"

    def test_waterfront_just_offshore_uses_coastal_tolerance(self):
        assert province_from_coordinates(44.645, -63.565) == "NS"  # Halifax harbour
        assert province_from_coordinates(48.4225, -123.37) == "BC"  # Victoria inner harbour

    def test_integer_coordinates(self):
        assert province_from_coordinates(50, -100) == "MB"

    @pytest.mark.parametrize(
        ("lat", "lng"),
        [
            (47.6062, -122.3321),  # Seattle — inside the Canada bbox, far from the border
            (45.0, -40.0),  # mid-Atlantic, outside the bbox
            (-33.87, 151.21),  # Sydney
        ],
    )
    def test_outside_canada(self, lat, lng):
        assert province_from_coordinates(lat, lng) is None

    @pytest.mark.parametrize(
        ("lat", "lng"),
        [
            (None, None),
            (None, -79.38),
            ("43.65", "-79.38"),
            (True, False),
            (math.nan, -79.38),
            ([], {}),
        ],
    )
    def test_bad_input_returns_none(self, lat, lng):
        assert province_from_coordinates(lat, lng) is None
