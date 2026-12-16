"""Read just the current collection table page; the legacy full export is independent."""
from sqlalchemy import select, union_all

from .models import CollectionSeedItem as Item
from .models import CollectionSeedOccurrence as Occurrence
from .models import CollectionSeedScanJob as Job

STAGE_STATUSES = {
    "links": ("pending_detail", "in_progress", "detail_failed", "detail_blocked"),
    "details": ("raw_detail_captured", "analysis_in_progress", "analysis_failed", "analysis_blocked"),
    "analysis": ("detail_completed",),
}
LOCATION_FIELDS = ("list_location_code", "city", "district", "location", "full_address")


def region_item_ids(code):
    return (
        select(Occurrence.item_id)
        .join(Job, Occurrence.job_key == Job.job_key)
        .where(Job.location_code == code, Job.status != "archived")
        .distinct()
    )


def _order(columns):
    return columns.last_seen_at.desc(), columns.first_seen_at.desc(), columns.item_id.asc()


def table_page_statement(stage, limit, offset, code):
    keys = select(Item.item_id, Item.last_seen_at, Item.first_seen_at)
    statuses = STAGE_STATUSES[stage]
    if code:
        page = keys.where(Item.status.in_(statuses), Item.item_id.in_(region_item_ids(code)))
    elif len(statuses) == 1:
        page = keys.where(Item.status == statuses[0])
    else:
        # A global top N must be in the top N of its own disjoint status bucket.
        # Stop each ordered index walk early; never sort or load all payloads.
        buckets = [
            select(keys.where(Item.status == status).order_by(*_order(Item)).limit(offset + limit + 1).subquery())
            for status in statuses
        ]
        merged = union_all(*buckets).subquery()
        page = select(merged).order_by(*_order(merged.c))
    if code or len(statuses) == 1:
        page = page.order_by(*_order(Item))
    page = page.offset(offset).limit(limit + 1).subquery()
    return (
        select(Item.item_id, Item.status, Item.source_url, Item.first_seen_job_key, Item.source_payload)
        .join(page, page.c.item_id == Item.item_id)
        .order_by(*_order(page.c))
    )


def table_page(session, stage, limit, offset, code, latest_occurrences):
    rows = session.execute(table_page_statement(stage, limit, offset, code)).all()
    result, missing = [], []
    for row in rows[:limit]:
        payload = row.source_payload or {}
        location = {key: payload[key] for key in LOCATION_FIELDS if payload.get(key)}
        if not any(key != "list_location_code" for key in location):
            missing.append(row.item_id)
        result.append(dict(item_id=row.item_id, status=row.status, source_url=row.source_url,
                           first_seen_job_key=row.first_seen_job_key, source_payload=location))
    occurrences = latest_occurrences(session, missing) if missing else {}
    for item in result:
        occurrence = occurrences.get(item["item_id"])
        if occurrence:
            item["latest_occurrence"] = {key: occurrence[key] for key in ("job_key", "location_code", "city", "district")}
    return {"stage": stage, "offset": offset, "limit": limit, "location_code": code or None,
            "has_more": len(rows) > limit, "items": result}
