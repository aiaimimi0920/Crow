"""Synthetic same-name/different-phase cells; never ordinary resale truth."""

from copy import deepcopy

from src.analysis.six_month.community_mapping import CURATED_VERSION, MAPPING_VERSION


def mapped_payload() -> dict:
    entries, rows = [], []
    for phase, address, price in (
        ("一期", "甲路1号", 10000),
        ("二期", "乙路99号", 20000),
    ):
        for kind in ("auction", "resale"):
            selector = {
                "source": f"synthetic-{kind}-snapshot",
                "city": "武汉",
                "district": "洪山区",
                "community": "合成花园" if kind == "auction" else "合成花园别名",
                "address": address,
                "phase": phase,
            }
            entries.append(
                {
                    "selector": selector,
                    "community_id": f"synthetic:community:{phase}",
                    "match_level": "community",
                    "review_status": "verified",
                    "evidence_ref": f"synthetic-fixture-only:{phase}:{kind}",
                    "evidence_available_at": "2022-01-01",
                    "resolution_note": "合成夹具：同一期两来源显式连接，不同地址分期分别建键。",
                }
            )
            months = (
                ("2022-02", "2022-06", "2023-02", "2023-06")
                if kind == "auction"
                else ("2023-01",)
            )
            for month in months:
                for day in range(2, 5):
                    stamp = f"{month}-{day:02d}"
                    rid = f"synthetic:{phase}:{kind}:{stamp}"
                    rows.append(
                        dict(
                            selector,
                            record_id=rid,
                            property_id=rid,
                            kind=kind,
                            traded_at=stamp,
                            available_at=stamp,
                            unit_price=price * (0.8 if kind == "auction" else 1),
                            area_sqm=None,
                            house_type=None,
                            sold=True,
                            synthetic=True,
                        )
                    )
    return {
        "schema_version": CURATED_VERSION,
        "community_mapping": {
            "version": MAPPING_VERSION,
            "frozen_at": "2023-07-01",
            "entries": entries,
        },
        "transactions": rows,
    }


def auction_payload(payload: dict) -> dict:
    result = deepcopy(payload)
    result["transactions"] = [
        row for row in result["transactions"] if row["kind"] == "auction"
    ]
    return result
