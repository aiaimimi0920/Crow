"""Apply reviewed, frozen community links before building model observations.

Evidence references are operator attestations, not independently authenticated
facts. Never infer identity from a bare name, nearby address, or model outcome.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import date

from .contracts import HOLDOUT_CITIES, TRAIN_CITIES, Transaction, city_name

CURATED_VERSION = "crow-six-month-curated-v1"
MAPPING_VERSION = "crow-community-map-v1"
SELECTOR_FIELDS = (
    "source",
    "city",
    "district",
    "community",
    "address",
    "phase",
    "source_community_id",
)


@dataclass(frozen=True)
class CommunityLink:
    community_id: str
    available_at: date


def _text(value: object, field: str, *, optional: bool = False) -> str:
    if optional and value in (None, ""):
        return ""
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"community mapping requires non-empty text: {field}")
    return value.strip()


def _selector(row: dict) -> tuple[str, ...]:
    values = tuple(
        _text(row.get(key), key, optional=key in SELECTOR_FIELDS[4:])
        for key in SELECTOR_FIELDS
    )
    source, city, district, community, address, phase, source_id = values
    city = city_name(city)
    if city not in TRAIN_CITIES + HOLDOUT_CITIES:
        raise ValueError("community mapping city outside frozen experiment")
    if not address and not source_id:
        raise ValueError(
            "community identity requires address or source_community_id, not bare names"
        )
    return source, city, district, community, address, phase, source_id


def _iso_date(value: object, field: str) -> date:
    text = _text(value, field)
    parsed = date.fromisoformat(text)
    if parsed.isoformat() != text:
        raise ValueError(f"{field} must be an ISO calendar date")
    return parsed


def _links(mapping: object) -> dict[tuple[str, ...], CommunityLink]:
    if not isinstance(mapping, dict) or set(mapping) != {
        "version",
        "frozen_at",
        "entries",
    }:
        raise ValueError("invalid frozen community mapping schema")
    if mapping["version"] != MAPPING_VERSION:
        raise ValueError("unsupported community mapping version")
    frozen_at = _iso_date(mapping["frozen_at"], "frozen_at")
    entries = mapping["entries"]
    if not isinstance(entries, list) or not entries:
        raise ValueError("community mapping requires reviewed entries")
    result: dict[tuple[str, ...], CommunityLink] = {}
    locations: dict[str, tuple[str, ...]] = {}
    for entry in entries:
        if not isinstance(entry, dict) or set(entry) != {
            "selector",
            "community_id",
            "match_level",
            "review_status",
            "evidence_ref",
            "evidence_available_at",
            "resolution_note",
        }:
            raise ValueError("invalid community mapping entry schema")
        if entry["review_status"] != "verified" or entry["match_level"] != "community":
            raise ValueError(
                "community mapping requires verified community-level links"
            )
        selector = entry["selector"]
        if not isinstance(selector, dict) or set(selector) - set(SELECTOR_FIELDS):
            raise ValueError("invalid community mapping selector fields")
        key = _selector(selector)
        if key in result:
            raise ValueError("duplicate or conflicting community mapping selector")
        community_id = _text(entry["community_id"], "community_id")
        _text(entry["evidence_ref"], "evidence_ref")
        _text(entry["resolution_note"], "resolution_note")
        available = _iso_date(entry["evidence_available_at"], "evidence_available_at")
        if available > frozen_at:
            raise ValueError("community evidence was not available at mapping freeze")
        location = key[1:3]
        if community_id in locations and locations[community_id] != location:
            raise ValueError("canonical community_id has conflicting city/district")
        locations[community_id] = location
        result[key] = CommunityLink(community_id, available)
    return result


def curated_transactions(payload: object) -> list[Transaction]:
    """Keep legacy synthetic arrays; real inputs require an evidence-bound envelope."""
    if isinstance(payload, list):
        if any(not isinstance(row, dict) for row in payload):
            raise TypeError("curated transactions must be JSON objects")
        if any(row.get("synthetic") is not True for row in payload):
            raise ValueError(
                "real transactions require a frozen community mapping envelope; "
                "legacy arrays are synthetic only"
            )
        return [Transaction.from_dict(row) for row in payload]
    if not isinstance(payload, dict) or set(payload) != {
        "schema_version",
        "community_mapping",
        "transactions",
    }:
        raise TypeError("curated input must be a versioned envelope or synthetic array")
    if payload["schema_version"] != CURATED_VERSION:
        raise ValueError("unsupported curated input schema version")
    links = _links(payload["community_mapping"])
    rows = payload["transactions"]
    if not isinstance(rows, list) or any(not isinstance(row, dict) for row in rows):
        raise TypeError("curated transactions must be a JSON array of objects")
    result = []
    for row in rows:
        original = Transaction.from_dict(row)
        key = _selector(row)
        link = links.get(key)
        if link is None:
            raise ValueError("transaction has no exact reviewed community mapping")
        # A later identity source cannot be backdated into historical features or
        # labels. Review/freeze time itself is not a fabricated publication date.
        available = max(original.available_at, link.available_at)
        result.append(
            replace(
                original,
                city=key[1],
                district=key[2],
                community=link.community_id,
                available_at=available,
            )
        )
    return result
