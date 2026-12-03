from pipeline.transforms import dedup


class TestNameSimilarity:
    def test_identical_names(self):
        assert dedup.name_similarity("Audreys Books", "Audreys Books") == 1.0

    def test_case_and_whitespace_insensitive(self):
        score = dedup.name_similarity("AUDREYS BOOKS LTD.", "  audreys books ltd.  ")
        assert score == 1.0

    def test_dissimilar_names(self):
        score = dedup.name_similarity("Audreys Books", "A Different Booklist")
        assert score < 0.7


class TestFindFuzzyMatch:
    def test_exact_name_same_province_matches(self):
        candidates = [{"key": "a", "name": "Audreys Books", "province": "AB"}]

        match = dedup.find_fuzzy_match("Audreys Books", "AB", candidates)

        assert match == candidates[0]

    def test_case_and_suffix_different_name_same_province_matches(self):
        candidates = [{"key": "a", "name": "Audreys Books", "province": "AB"}]

        match = dedup.find_fuzzy_match("AUDREYS BOOKS LTD.", "AB", candidates)

        assert match == candidates[0]

    def test_similar_name_different_province_does_not_match(self):
        candidates = [{"key": "a", "name": "Audreys Books", "province": "ON"}]

        match = dedup.find_fuzzy_match("Audreys Books", "AB", candidates)

        assert match is None

    def test_dissimilar_names_do_not_match(self):
        candidates = [{"key": "a", "name": "A Different Booklist", "province": "ON"}]

        match = dedup.find_fuzzy_match("Aslan's Den", "ON", candidates)

        assert match is None

    def test_empty_candidate_list_returns_none(self):
        assert dedup.find_fuzzy_match("Audreys Books", "AB", []) is None

    def test_missing_province_on_one_side_still_matches(self):
        candidates = [{"key": "a", "name": "Audreys Books", "province": None}]

        match = dedup.find_fuzzy_match("Audreys Books", "AB", candidates)

        assert match == candidates[0]

    def test_best_of_multiple_candidates_is_returned(self):
        candidates = [
            {"key": "a", "name": "Audrey Books", "province": "AB"},
            {"key": "b", "name": "Audreys Books", "province": "AB"},
        ]

        match = dedup.find_fuzzy_match("Audreys Books", "AB", candidates)

        assert match["key"] == "b"


def _store(id, name="Book Nook", created_at="2026-08-06T00:00:00", source="ciba", **fields):
    return {"id": id, "name": name, "created_at": created_at, "source": source, **fields}


def _link(store_id, external_id="7"):
    return {"store_id": store_id, "external_id": external_id}


class TestPlanDuplicateMerges:
    def test_keeps_oldest_row_and_drops_newer(self):
        stores = [
            _store("new", created_at="2026-10-20T00:00:00", slug="book-nook-2"),
            _store("old", created_at="2026-08-06T00:00:00", slug="book-nook"),
        ]
        plan = dedup.plan_duplicate_merges([_link("new"), _link("old")], stores, "ciba")

        assert len(plan["merges"]) == 1
        merge = plan["merges"][0]
        assert merge["keep"]["id"] == "old"
        assert [d["id"] for d in merge["drop"]] == ["new"]
        assert merge["merge_fields"] == {}
        assert plan["manual_review"] == []

    def test_kept_row_inherits_missing_fields_from_newer_row(self):
        stores = [
            _store("old", osm_id=None, lat=None, phone="+15195551234"),
            _store("new", created_at="2026-10-20", osm_id=42, lat=43.5, phone="+10000000000"),
        ]
        plan = dedup.plan_duplicate_merges([_link("old"), _link("new")], stores, "ciba")

        fields = plan["merges"][0]["merge_fields"]
        assert fields["osm_id"] == 42
        assert fields["lat"] == 43.5
        assert "phone" not in fields  # kept row's own value wins

    def test_quality_score_recomputed_when_fields_merged(self):
        stores = [
            _store("old", data_quality_score=0),
            _store("new", created_at="2026-10-20", website="https://example.com"),
        ]
        plan = dedup.plan_duplicate_merges([_link("old"), _link("new")], stores, "ciba")

        assert plan["merges"][0]["merge_fields"]["data_quality_score"] == 20

    def test_single_store_per_id_is_not_a_duplicate(self):
        stores = [_store("a"), _store("b")]
        plan = dedup.plan_duplicate_merges([_link("a", "1"), _link("b", "2")], stores, "ciba")

        assert plan == {"merges": [], "manual_review": []}

    def test_mixed_sources_go_to_manual_review(self):
        stores = [
            _store("bazaar", name="Book Bazaar", source="osm"),
            _store("bar", name="Book Bar", created_at="2026-10-20"),
        ]
        plan = dedup.plan_duplicate_merges([_link("bazaar"), _link("bar")], stores, "ciba")

        assert plan["merges"] == []
        assert plan["manual_review"][0]["reason"] == "linked stores have different sources"
        assert plan["manual_review"][0]["store_ids"] == ["bazaar", "bar"]

    def test_different_names_go_to_manual_review(self):
        stores = [
            _store("a", name="Book Nook"),
            _store("b", name="Completely Different Shop", created_at="2026-10-20"),
        ]
        plan = dedup.plan_duplicate_merges([_link("a"), _link("b")], stores, "ciba")

        assert plan["merges"] == []
        assert plan["manual_review"][0]["reason"] == "linked stores have different names"

    def test_deleted_rows_and_empty_ids_are_ignored(self):
        stores = [
            _store("old"),
            _store("gone", created_at="2026-10-20", is_deleted=True),
            _store("blank", created_at="2026-10-21"),
        ]
        links = [_link("old"), _link("gone"), _link("blank", ""), _link("missing")]
        plan = dedup.plan_duplicate_merges(links, stores, "ciba")

        assert plan == {"merges": [], "manual_review": []}

    def test_same_store_linked_twice_counts_once(self):
        plan = dedup.plan_duplicate_merges([_link("a"), _link("a")], [_store("a")], "ciba")

        assert plan["merges"] == []
