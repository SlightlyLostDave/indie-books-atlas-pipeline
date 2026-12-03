from pipeline.jobs import dedupe_seed


class _Db:
    """In-memory stand-in for the stores / store_sources / change_log modules."""

    def __init__(self, stores, links):
        self.stores = {s["id"]: dict(s) for s in stores}
        self.links = [dict(link) for link in links]
        self.log = []
        self.external_ids_set = []

    def patch(self, monkeypatch):
        m = dedupe_seed
        monkeypatch.setattr(m.store_sources, "get_sources_by_source", self.get_sources_by_source)
        monkeypatch.setattr(m.store_sources, "get_sources_for_store", self.get_sources_for_store)
        monkeypatch.setattr(m.store_sources, "set_external_id", self.set_external_id)
        monkeypatch.setattr(m.store_sources, "reassign_source", self.reassign_source)
        monkeypatch.setattr(m.store_sources, "delete_source", self.delete_source)
        monkeypatch.setattr(m.stores, "get_stores_by_ids", self.get_stores_by_ids)
        monkeypatch.setattr(m.stores, "soft_delete_store", self.soft_delete_store)
        monkeypatch.setattr(m.stores, "update_store", self.update_store)
        monkeypatch.setattr(m.change_log, "write_update", self.write_update)

    def get_sources_by_source(self, source):
        return [dict(link) for link in self.links if link["source"] == source]

    def get_sources_for_store(self, store_id):
        return [dict(link) for link in self.links if link["store_id"] == store_id]

    def set_external_id(self, link_id, external_id):
        self.external_ids_set.append((link_id, external_id))

    def reassign_source(self, link_id, store_id):
        next(link for link in self.links if link["id"] == link_id)["store_id"] = store_id

    def delete_source(self, link_id):
        self.links = [link for link in self.links if link["id"] != link_id]

    def get_stores_by_ids(self, ids):
        return [dict(self.stores[i]) for i in ids if i in self.stores]

    def soft_delete_store(self, store_id, deleted_at):
        self.stores[store_id].update(is_deleted=True, deleted_at=deleted_at, osm_id=None)

    def update_store(self, store_id, fields):
        self.stores[store_id].update(fields)

    def write_update(self, store_id, diff, source):
        self.log.append((store_id, diff, source))


def _fixture():
    stores = [
        {
            "id": "old",
            "name": "Magpie Books",
            "slug": "magpie",
            "source": "ciba",
            "created_at": "2026-08-06",
            "osm_id": None,
            "lat": None,
        },
        {
            "id": "new",
            "name": "Magpie Books",
            "slug": "magpie-2",
            "source": "ciba",
            "created_at": "2026-10-20",
            "osm_id": 5831585294,
            "lat": 53.5,
        },
    ]
    links = [
        {"id": "l1", "store_id": "old", "source": "ciba", "external_id": "7", "raw_data": {}},
        {"id": "l2", "store_id": "new", "source": "ciba", "external_id": "7", "raw_data": {}},
        {
            "id": "l3",
            "store_id": "new",
            "source": "osm",
            "external_id": "5831585294",
            "raw_data": {},
        },
    ]
    return stores, links


def test_dry_run_changes_nothing(monkeypatch):
    db = _Db(*_fixture())
    db.patch(monkeypatch)

    dedupe_seed.run_dedupe_seed(dry_run=True)

    assert db.stores["new"]["osm_id"] == 5831585294
    assert db.stores["old"]["osm_id"] is None
    assert db.log == []


def test_apply_soft_deletes_newer_row_and_moves_osm_id(monkeypatch):
    db = _Db(*_fixture())
    db.patch(monkeypatch)

    dedupe_seed.run_dedupe_seed(dry_run=False)

    assert db.stores["new"]["is_deleted"] is True
    assert db.stores["new"]["osm_id"] is None
    assert db.stores["old"]["osm_id"] == 5831585294
    assert db.stores["old"]["lat"] == 53.5
    # duplicate ciba link removed, osm link moved to the kept row
    assert {(link["store_id"], link["source"]) for link in db.links} == {
        ("old", "ciba"),
        ("old", "osm"),
    }
    logged = {store_id: diff for store_id, diff, _ in db.log}
    assert logged["new"]["merged_into"]["to"] == "old"
    assert logged["old"]["osm_id"] == {"from": None, "to": 5831585294}


def test_wikidata_external_ids_backfilled_from_raw_data(monkeypatch):
    raw = {"item": {"value": "http://www.wikidata.org/entity/Q9"}}
    stores = [
        {"id": "a", "name": "Wiki Books", "slug": "wb", "source": "wikidata", "created_at": "1"},
        {"id": "b", "name": "Wiki Books", "slug": "wb-2", "source": "wikidata", "created_at": "2"},
    ]
    links = [
        {"id": "w1", "store_id": "a", "source": "wikidata", "external_id": "", "raw_data": raw},
        {"id": "w2", "store_id": "b", "source": "wikidata", "external_id": "", "raw_data": raw},
    ]
    db = _Db(stores, links)
    db.patch(monkeypatch)

    dedupe_seed.run_dedupe_seed(dry_run=False)

    assert db.external_ids_set == [("w1", "Q9"), ("w2", "Q9")]
    assert db.stores["b"]["is_deleted"] is True
    assert not db.stores["a"].get("is_deleted")
