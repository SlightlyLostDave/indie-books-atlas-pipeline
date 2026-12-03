from difflib import SequenceMatcher

from pipeline.transforms import quality_score

_SIMILARITY_THRESHOLD = 0.8


def name_similarity(a: str, b: str) -> float:
    return SequenceMatcher(None, a.lower().strip(), b.lower().strip()).ratio()


def find_fuzzy_match(name: str, province: str | None, candidates: list[dict]) -> dict | None:
    """
    Find the best-matching candidate by name, restricted to the same province
    when both sides have one (avoids cross-country false positives).
    candidates: [{"key": ..., "name": ..., "province": ...}, ...]
    Returns the single best match at/above the similarity threshold, or None.
    """
    best_match = None
    best_score = _SIMILARITY_THRESHOLD
    for candidate in candidates:
        candidate_province = candidate.get("province")
        if province and candidate_province and province != candidate_province:
            continue
        score = name_similarity(name, candidate["name"])
        if score >= best_score:
            best_score = score
            best_match = candidate
    return best_match


# Fields a kept row inherits from a duplicate when the kept row has no value.
_MERGEABLE_FIELDS = (
    "osm_id",
    "lat",
    "lng",
    "location",
    "address_line1",
    "address_line2",
    "postal_code",
    "city",
    "province",
    "phone",
    "email",
    "website",
    "hours_raw",
    "hours_parsed",
    "hours_note",
    "google_place_id",
    "wikidata_id",
    "ciba_member_id",
    "instagram",
    "facebook",
    "twitter",
    "bluesky",
    "tiktok",
    "short_description",
)


def _is_empty(value) -> bool:
    return value is None or value == "" or value == [] or value == {}


def plan_duplicate_merges(links: list[dict], stores: list[dict], source: str) -> dict:
    """
    Plan how to collapse stores that share one source id (e.g. one CIBA member id).

    links:  store_sources rows for `source`: [{"store_id", "external_id"}, ...]
    stores: the store rows those links point to.
    Returns {"merges": [...], "manual_review": [...]}.

    A group is merged only when every active store in it has `source == source` and a
    name matching the oldest row's; the oldest row is kept (its slug is the live URL)
    and inherits fields it lacks from the newer rows. Anything else goes to manual_review.
    """
    by_id = {row["id"]: row for row in stores}
    groups: dict[str, list[dict]] = {}
    for link in links:
        external_id = link.get("external_id")
        row = by_id.get(link["store_id"])
        if not external_id or row is None or row.get("is_deleted"):
            continue
        group = groups.setdefault(external_id, [])
        if all(existing["id"] != row["id"] for existing in group):
            group.append(row)

    merges: list[dict] = []
    manual_review: list[dict] = []
    for external_id, rows in sorted(groups.items()):
        if len(rows) < 2:
            continue
        rows = sorted(rows, key=lambda r: (r.get("created_at") or "", r["id"]))
        keep, drops = rows[0], rows[1:]

        reason = None
        if any(r.get("source") != source for r in rows):
            reason = "linked stores have different sources"
        elif any(name_similarity(keep["name"], r["name"]) < _SIMILARITY_THRESHOLD for r in drops):
            reason = "linked stores have different names"
        if reason:
            manual_review.append(
                {"external_id": external_id, "reason": reason, "store_ids": [r["id"] for r in rows]}
            )
            continue

        merge_fields: dict = {}
        for drop in drops:
            for field in _MERGEABLE_FIELDS:
                if field in merge_fields or not _is_empty(keep.get(field)):
                    continue
                if not _is_empty(drop.get(field)):
                    merge_fields[field] = drop[field]
        if merge_fields:
            score = quality_score.compute_quality_score({**keep, **merge_fields})
            if score != keep.get("data_quality_score"):
                merge_fields["data_quality_score"] = score

        merges.append(
            {"external_id": external_id, "keep": keep, "drop": drops, "merge_fields": merge_fields}
        )

    return {"merges": merges, "manual_review": manual_review}
