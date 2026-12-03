from pipeline.jobs import seed


def _osm_element(
    osm_id=1, name="Audreys Books", city="Edmonton", province="AB", lat=53.5, lng=-113.5
):
    return {
        "osm_id": osm_id,
        "lat": lat,
        "lng": lng,
        "tags": {
            "name": name,
            "addr:city": city,
            "addr:province": province,
        },
    }


class _StoresStub:
    def __init__(self, existing_by_osm_id=None, existing_by_external_id=None):
        self.existing_by_osm_id = existing_by_osm_id or {}
        # {(source, external_id): store_row}
        self.existing_by_external_id = existing_by_external_id or {}
        self.inserted = []
        self.updated = []
        self.sources_upserted = []

    def get_all_slugs(self):
        return set()

    def get_store_by_osm_id(self, osm_id):
        return self.existing_by_osm_id.get(osm_id)

    def get_store_by_external_id(self, source, external_id):
        return self.existing_by_external_id.get((source, external_id))

    def upsert_source(self, store_id, source, external_id, raw_data):
        self.sources_upserted.append((store_id, source, external_id))

    def insert_store(self, record):
        row = {**record, "id": f"id-{len(self.inserted)}"}
        self.inserted.append(row)
        return row

    def update_store(self, store_id, fields):
        self.updated.append((store_id, fields))
        return {"id": store_id, **fields}


def _wikidata_binding(
    name="Wikidata Books",
    lat=53.5,
    lng=-113.5,
    website=None,
    province=None,
    closed=None,
    qid="Q1",
):
    binding = {
        "external_id": qid,
        "itemLabel": {"value": name},
        "lat": {"value": str(lat)},
        "lng": {"value": str(lng)},
    }
    if website:
        binding["website"] = {"value": website}
    if province:
        binding["provinceLabel"] = {"value": province}
    if closed:
        binding["closed"] = {"value": closed}
    return binding


def _patch_common(
    monkeypatch, stores_stub, osm_elements=None, ciba_entries=None, wikidata_bindings=None
):
    monkeypatch.setattr(seed, "get_settings", lambda: type("S", (), {"overpass_api_url": ""})())
    monkeypatch.setattr(seed.osm, "fetch_canadian_bookstores", lambda url: osm_elements or [])
    monkeypatch.setattr(
        seed.osm,
        "parse_element",
        lambda e: {"osm_id": e["osm_id"], "lat": e["lat"], "lng": e["lng"], "tags": e["tags"]},
    )
    monkeypatch.setattr(seed.ciba, "fetch_member_list", lambda: ciba_entries or [])
    monkeypatch.setattr(seed.wikidata, "fetch_canadian_bookstores", lambda: wikidata_bindings or [])
    monkeypatch.setattr(seed.stores, "get_all_slugs", stores_stub.get_all_slugs)
    monkeypatch.setattr(seed.stores, "get_store_by_osm_id", stores_stub.get_store_by_osm_id)
    monkeypatch.setattr(seed.stores, "insert_store", stores_stub.insert_store)
    monkeypatch.setattr(seed.stores, "update_store", stores_stub.update_store)
    monkeypatch.setattr(seed.change_log, "write_insert", lambda *a, **k: None)
    monkeypatch.setattr(seed.change_log, "write_update", lambda *a, **k: None)
    monkeypatch.setattr(seed.change_log, "write_flag_review", lambda *a, **k: None)
    monkeypatch.setattr(seed.store_sources, "upsert_source", stores_stub.upsert_source)
    monkeypatch.setattr(
        seed.store_sources, "get_store_by_external_id", stores_stub.get_store_by_external_id
    )


class TestCibaWithoutCoordinates:
    def test_ciba_only_entry_is_inserted_despite_missing_coordinates(self, monkeypatch):
        stores_stub = _StoresStub()
        ciba_entries = [
            {
                "name": "A Different Booklist",
                "city": "Toronto",
                "province": "ON",
                "external_id": "1",
            }
        ]
        _patch_common(monkeypatch, stores_stub, osm_elements=[], ciba_entries=ciba_entries)

        seed.run_seed()

        assert len(stores_stub.inserted) == 1
        assert stores_stub.inserted[0]["name"] == "A Different Booklist"

    def test_inserted_ciba_record_needs_review(self, monkeypatch):
        stores_stub = _StoresStub()
        ciba_entries = [
            {
                "name": "A Different Booklist",
                "city": "Toronto",
                "province": "ON",
                "external_id": "1",
            }
        ]
        _patch_common(monkeypatch, stores_stub, osm_elements=[], ciba_entries=ciba_entries)

        seed.run_seed()

        assert stores_stub.inserted[0]["needs_review"] is True


class TestOsmStillRequiresCoordinates:
    def test_osm_entry_missing_coordinates_is_skipped(self, monkeypatch):
        stores_stub = _StoresStub()
        osm_elements = [_osm_element(lat=None, lng=None)]
        _patch_common(monkeypatch, stores_stub, osm_elements=osm_elements, ciba_entries=[])

        seed.run_seed()

        assert stores_stub.inserted == []


class TestFuzzyMerge:
    def test_ciba_entry_merges_into_fuzzy_matched_osm_record(self, monkeypatch):
        stores_stub = _StoresStub()
        osm_elements = [
            _osm_element(osm_id=42, name="Audreys Books", city="Edmonton", province="AB")
        ]
        ciba_entries = [
            {
                "name": "AUDREYS BOOKS LTD.",
                "city": "EDMONTON",
                "province": "AB",
                "external_id": "99",
                "phone": "780-555-1234",
            }
        ]
        _patch_common(
            monkeypatch, stores_stub, osm_elements=osm_elements, ciba_entries=ciba_entries
        )

        seed.run_seed()

        assert len(stores_stub.inserted) == 1
        assert stores_stub.inserted[0]["phone"] == "+17805551234"
        assert stores_stub.inserted[0]["lat"] == 53.5


class TestWikidata:
    def test_wikidata_only_entry_is_inserted(self, monkeypatch):
        stores_stub = _StoresStub()
        bindings = [_wikidata_binding(name="Wikidata Books", website="https://example.com")]
        _patch_common(monkeypatch, stores_stub, wikidata_bindings=bindings)

        seed.run_seed()

        assert len(stores_stub.inserted) == 1
        assert stores_stub.inserted[0]["name"] == "Wikidata Books"
        assert stores_stub.inserted[0]["source"] == "wikidata"
        assert stores_stub.inserted[0]["website"] == "https://example.com"
        assert stores_stub.inserted[0]["needs_review"] is False

    def test_wikidata_entry_with_dissolution_date_needs_review(self, monkeypatch):
        stores_stub = _StoresStub()
        bindings = [
            _wikidata_binding(name="World's Biggest Bookstore", closed="2014-01-01T00:00:00Z")
        ]
        _patch_common(monkeypatch, stores_stub, wikidata_bindings=bindings)
        flagged = []
        monkeypatch.setattr(
            seed.change_log, "write_flag_review", lambda *a, **k: flagged.append((a, k))
        )

        seed.run_seed()

        assert len(stores_stub.inserted) == 1
        assert stores_stub.inserted[0]["needs_review"] is True
        assert "is_permanently_closed" not in stores_stub.inserted[0]
        assert len(flagged) == 1

    def test_wikidata_entry_matching_existing_osm_record_is_dropped(self, monkeypatch):
        stores_stub = _StoresStub()
        osm_elements = [
            _osm_element(osm_id=42, name="Audreys Books", city="Edmonton", province="AB")
        ]
        bindings = [_wikidata_binding(name="Audreys Books")]
        _patch_common(
            monkeypatch, stores_stub, osm_elements=osm_elements, wikidata_bindings=bindings
        )

        seed.run_seed()

        assert len(stores_stub.inserted) == 1
        assert stores_stub.inserted[0]["source"] == "osm"

    def test_wikidata_entry_in_different_province_from_same_named_osm_is_not_merged(
        self, monkeypatch
    ):
        stores_stub = _StoresStub()
        osm_elements = [
            _osm_element(osm_id=42, name="Second Story Books", city="Edmonton", province="AB")
        ]
        bindings = [_wikidata_binding(name="Second Story Books", province="Ontario")]
        _patch_common(
            monkeypatch, stores_stub, osm_elements=osm_elements, wikidata_bindings=bindings
        )

        seed.run_seed()

        assert len(stores_stub.inserted) == 2
        sources = {row["source"] for row in stores_stub.inserted}
        assert sources == {"osm", "wikidata"}

    def test_wikidata_province_derived_from_coordinates(self, monkeypatch):
        stores_stub = _StoresStub()
        bindings = [_wikidata_binding(name="Wikidata Books", lat=49.2827, lng=-123.1207)]
        _patch_common(monkeypatch, stores_stub, wikidata_bindings=bindings)

        seed.run_seed()

        assert stores_stub.inserted[0]["province"] == "BC"

    def test_wikidata_province_label_beats_coordinates(self, monkeypatch):
        stores_stub = _StoresStub()
        bindings = [_wikidata_binding(lat=49.2827, lng=-123.1207, province="Ontario")]
        _patch_common(monkeypatch, stores_stub, wikidata_bindings=bindings)

        seed.run_seed()

        assert stores_stub.inserted[0]["province"] == "ON"

    def test_chain_name_from_wikidata_is_excluded(self, monkeypatch):
        stores_stub = _StoresStub()
        bindings = [_wikidata_binding(name="Indigo Books & Music")]
        _patch_common(monkeypatch, stores_stub, wikidata_bindings=bindings)

        seed.run_seed()

        assert stores_stub.inserted == []


class TestCibaChainExclusion:
    def test_chain_name_from_ciba_is_excluded(self, monkeypatch):
        stores_stub = _StoresStub()
        ciba_entries = [
            {"name": "Chapters Indigo", "city": "Toronto", "province": "ON", "external_id": "1"}
        ]
        _patch_common(monkeypatch, stores_stub, ciba_entries=ciba_entries)

        seed.run_seed()

        assert stores_stub.inserted == []


class TestRerunDoesNotDuplicate:
    """Re-running seed must update the rows it wrote before, not insert them again."""

    def test_ciba_only_store_already_seeded_is_not_reinserted(self, monkeypatch):
        existing = {
            "id": "store-1",
            "name": "A Different Booklist",
            "city": "Toronto",
            "province": "ON",
            "slug": "a-different-booklist-toronto-on",
            "source": "ciba",
        }
        stores_stub = _StoresStub(existing_by_external_id={("ciba", "7"): existing})
        ciba_entries = [
            {
                "name": "A Different Booklist",
                "city": "Toronto",
                "province": "ON",
                "external_id": "7",
            }
        ]
        _patch_common(monkeypatch, stores_stub, ciba_entries=ciba_entries)

        seed.run_seed()

        assert stores_stub.inserted == []

    def test_ciba_store_that_gained_osm_match_updates_original_row(self, monkeypatch):
        existing = {
            "id": "store-1",
            "name": "Audreys Books",
            "city": "Edmonton",
            "province": "AB",
            "slug": "audreys-books-edmonton-ab",
            "source": "ciba",
            "osm_id": None,
            "lat": None,
            "lng": None,
        }
        stores_stub = _StoresStub(existing_by_external_id={("ciba", "99"): existing})
        osm_elements = [_osm_element(osm_id=42, name="Audreys Books")]
        ciba_entries = [
            {"name": "Audreys Books", "city": "Edmonton", "province": "AB", "external_id": "99"}
        ]
        _patch_common(
            monkeypatch, stores_stub, osm_elements=osm_elements, ciba_entries=ciba_entries
        )

        seed.run_seed()

        assert stores_stub.inserted == []
        assert len(stores_stub.updated) == 1
        store_id, fields = stores_stub.updated[0]
        assert store_id == "store-1"
        assert fields["osm_id"] == 42
        assert fields["lat"] == 53.5
        assert "slug" not in fields
        assert ("store-1", "ciba", "99") in stores_stub.sources_upserted

    def test_wikidata_store_already_seeded_is_not_reinserted(self, monkeypatch):
        existing = {"id": "store-9", "name": "Wikidata Books", "source": "wikidata"}
        stores_stub = _StoresStub(existing_by_external_id={("wikidata", "Q5"): existing})
        bindings = [_wikidata_binding(name="Wikidata Books", qid="Q5")]
        _patch_common(monkeypatch, stores_stub, wikidata_bindings=bindings)

        seed.run_seed()

        assert stores_stub.inserted == []

    def test_manual_source_row_is_not_overwritten(self, monkeypatch):
        existing = {"id": "store-1", "name": "Old Name", "source": "manual"}
        stores_stub = _StoresStub(existing_by_external_id={("ciba", "7"): existing})
        ciba_entries = [
            {"name": "New Name", "city": "Toronto", "province": "ON", "external_id": "7"}
        ]
        _patch_common(monkeypatch, stores_stub, ciba_entries=ciba_entries)

        seed.run_seed()

        assert stores_stub.inserted == []
        assert stores_stub.updated == []

    def test_update_does_not_reserve_a_slug(self, monkeypatch):
        existing = {"id": "store-1", "name": "Book Nook", "source": "ciba"}
        stores_stub = _StoresStub(existing_by_external_id={("ciba", "1"): existing})
        ciba_entries = [
            {"name": "Book Nook", "city": "Guelph", "province": "ON", "external_id": "1"}
        ]
        _patch_common(monkeypatch, stores_stub, ciba_entries=ciba_entries)
        slug_calls = []
        monkeypatch.setattr(
            seed.slug, "make_unique_slug", lambda base, existing: slug_calls.append(base) or base
        )

        seed.run_seed()

        assert slug_calls == []
        assert stores_stub.updated[0][0] == "store-1"


class TestOsmAddressLines:
    def test_build_osm_record_includes_address_lines(self):
        parsed = {
            "osm_id": 1,
            "lat": 43.5,
            "lng": -80.2,
            "tags": {
                "name": "The Bookshelf",
                "addr:housenumber": "41",
                "addr:street": "Quebec Street",
                "addr:unit": "B",
            },
        }
        record = seed._build_osm_record(parsed)
        assert record["address_line1"] == "41 Quebec Street"
        assert record["address_line2"] == "Unit B"

    def test_build_osm_record_without_address_tags(self):
        record = seed._build_osm_record(_osm_element())
        assert record["address_line1"] is None
        assert record["address_line2"] is None
