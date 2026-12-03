from pipeline.db.client import get_client


def upsert_source(store_id: str, source: str, external_id: str, raw_data: dict) -> None:
    """Upsert into store_sources on (store_id, source)."""
    get_client().table("store_sources").upsert(
        {
            "store_id": store_id,
            "source": source,
            "external_id": external_id,
            "raw_data": raw_data,
        },
        on_conflict="store_id,source",
    ).execute()


def get_source(store_id: str, source: str) -> dict | None:
    response = (
        get_client()
        .table("store_sources")
        .select("*")
        .eq("store_id", store_id)
        .eq("source", source)
        .limit(1)
        .execute()
    )
    return response.data[0] if response.data else None


def get_store_by_external_id(source: str, external_id: str | None) -> dict | None:
    """
    Return the oldest active store linked to (source, external_id), or None.
    Empty external ids never match — older rows were written with "" placeholders.
    """
    if not external_id:
        return None
    links = (
        get_client()
        .table("store_sources")
        .select("store_id")
        .eq("source", source)
        .eq("external_id", external_id)
        .execute()
    )
    store_ids = [link["store_id"] for link in links.data]
    if not store_ids:
        return None
    response = (
        get_client()
        .table("stores")
        .select("*")
        .in_("id", store_ids)
        .eq("is_deleted", False)
        .order("created_at")
        .limit(1)
        .execute()
    )
    return response.data[0] if response.data else None


def get_sources_by_source(source: str) -> list[dict]:
    """Every store_sources row for a source (without raw_data unless needed)."""
    response = (
        get_client()
        .table("store_sources")
        .select("id,store_id,source,external_id,raw_data")
        .eq("source", source)
        .execute()
    )
    return response.data


def get_sources_for_store(store_id: str) -> list[dict]:
    response = (
        get_client()
        .table("store_sources")
        .select("id,store_id,source,external_id")
        .eq("store_id", store_id)
        .execute()
    )
    return response.data


def set_external_id(source_row_id: str, external_id: str) -> None:
    get_client().table("store_sources").update({"external_id": external_id}).eq(
        "id", source_row_id
    ).execute()


def reassign_source(source_row_id: str, store_id: str) -> None:
    get_client().table("store_sources").update({"store_id": store_id}).eq(
        "id", source_row_id
    ).execute()


def delete_source(source_row_id: str) -> None:
    get_client().table("store_sources").delete().eq("id", source_row_id).execute()
