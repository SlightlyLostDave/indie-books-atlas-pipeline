from pipeline.sources import wikidata


class TestQidFromBinding:
    def test_extracts_qid_from_entity_uri(self):
        binding = {"item": {"type": "uri", "value": "http://www.wikidata.org/entity/Q3237901"}}
        assert wikidata.qid_from_binding(binding) == "Q3237901"

    def test_missing_item_returns_none(self):
        assert wikidata.qid_from_binding({}) is None
        assert wikidata.qid_from_binding({"item": {"value": ""}}) is None


class TestFetch:
    def test_bindings_carry_external_id(self, httpx_mock):
        httpx_mock.add_response(
            json={
                "results": {
                    "bindings": [
                        {
                            "item": {"value": "http://www.wikidata.org/entity/Q42"},
                            "itemLabel": {"value": "Some Books"},
                        }
                    ]
                }
            }
        )

        bindings = wikidata.fetch_canadian_bookstores("https://query.example/sparql")

        assert bindings[0]["external_id"] == "Q42"
        assert bindings[0]["itemLabel"]["value"] == "Some Books"
