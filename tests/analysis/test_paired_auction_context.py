"""Synthetic training cities only: peer isolation and matched regression cohorts."""

from dataclasses import replace
from datetime import date
from math import exp

import pytest

from scripts.analysis.paired_auction_context import district_context
from src.analysis.six_month import evaluation
from src.analysis.six_month.contracts import Transaction
from src.analysis.six_month.dataset import build_examples

ORIGIN = date(2025, 12, 31)
PREVIOUS = date(2025, 9, 30)
RECENT = date(2025, 10, 1)


def sale(key, day, price, suffix="", kind="auction"):
    uid = f"synthetic-{kind}-{key}-{day}-{suffix}"
    return Transaction(
        uid, uid, kind, "北京", "合成区", key, "", day, day, price, "fixture", True
    )


def pair(key, ratio):
    return [sale(key, PREVIOUS, 10_000), sale(key, RECENT, 10_000 * ratio)]


def test_leave_self_out_for_all_ranks_and_missing_focal_auction():
    rows = [r for i in range(1, 6) for r in pair(str(i), i)]
    keys = [r.group for r in rows[::2]] + [("北京", "合成区", "新")]
    stats = district_context(rows, keys, ORIGIN)
    for group, product in zip(keys, [12, 12, 8, 6, 6, 9], strict=True):
        assert exp(stats[group].median_log_change) == pytest.approx(product**0.5)
        assert stats[group].paired_communities == (5 if group == keys[-1] else 4)
    changed = [replace(r, unit_price=1e8) if r.group == keys[0] else r for r in rows]
    assert district_context(changed, keys, ORIGIN)[keys[0]] == stats[keys[0]]


def test_period_pairing_availability_and_equal_weight_not_lot_weight():
    rows = pair("甲", 0.8) + pair("乙", 1.1) + pair("丙", 1.5)
    focal = ("北京", "合成区", "目标")
    late = date(2026, 1, 1)
    extra = [sale("甲", RECENT, 8_000, suffix=str(i)) for i in range(50)] + [
        sale("缺前期", RECENT, 99_999),
        sale("缺前期", date(2025, 6, 30), 1),
        sale("缺后期", PREVIOUS, 1),
        sale("缺后期", late, 1),
        replace(sale("乙", RECENT, 9e8), available_at=late),
        *[replace(r, district="异区") for r in pair("丁", 7)],
        *[replace(r, city="武汉") for r in pair("戊", 8)],
    ]
    result = district_context(list(reversed(rows + extra)), [focal], ORIGIN)[focal]
    assert result.paired_communities == 3
    assert exp(result.median_log_change) == pytest.approx(1.1)
    own = rows[0].group
    missing = district_context(rows, [own], ORIGIN)[own]
    assert missing.paired_communities == 2 and missing.median_log_change is None


def test_same_asset_does_not_create_two_periods_or_cross_community_support():
    a, b = pair("甲", 1)
    b = replace(b, property_id=a.property_id)
    focal = ("北京", "合成区", "目标")
    assert district_context([a, b], [focal], ORIGIN)[focal].paired_communities == 0
    with pytest.raises(ValueError, match="conflicting community"):
        district_context([a, replace(b, community="乙")], [focal], ORIGIN)
    with pytest.raises(ValueError, match="auctions only"):
        district_context([replace(a, kind="resale")], [focal], ORIGIN)
    with pytest.raises(ValueError, match="holdout"):
        district_context([], [("上海", "合成区", "合成")], ORIGIN)


def _synthetic_panel():
    rows = []
    for year in (2024, 2025):
        for key, discount in (("甲", 0.6), ("乙", 0.9), ("无拍", 1.0)):
            for i in range(3):
                for day in (PREVIOUS.replace(year=year), RECENT.replace(year=year)):
                    rows.append(sale(key, day, 10000, i, "resale"))
                    if key != "无拍":
                        rows.append(sale(key, day, 10000 * discount, i))
                if key != "无拍" or year == 2024:
                    rows.append(
                        sale(key, date(year + 1, 6, 9), 12000 * discount, i, "resale")
                    )
    return rows


def test_auction_removal_preserves_market_fit_prediction_and_score_population(
    monkeypatch,
):
    rows = _synthetic_panel()
    fits = []
    original = evaluation.fit

    def observe(train, cutoff, *, auction, backend):
        fits.append(
            (
                cutoff,
                backend,
                [(r.group, r.origin, r.baseline, r.target) for r in train],
            )
        )
        return original(train, cutoff, auction=auction, backend=backend)

    monkeypatch.setattr(evaluation, "fit", observe)

    def run(data):
        examples = build_examples(
            data, [ORIGIN.replace(year=2024), ORIGIN], input_mode="market_augmented"
        )
        return evaluation.backtest(
            examples, [ORIGIN], evaluation_asof=date(2026, 7, 1)
        )["folds"][0]

    full = run(rows)
    removed = run([r for r in rows if r.kind != "auction"])
    assert len(fits) == 4 and fits.count(fits[0]) == 4
    assert len(fits[0][2]) == 3
    assert all(m["n"] == 2 for m in full["scores"].values())
    assert len(full["predictions"]) == 3
    keys = ("group", "target_month", "baseline", "actual", "without_auction")
    for a, b in zip(full["predictions"], removed["predictions"], strict=True):
        assert [a[k] for k in keys] == [b[k] for k in keys]
        assert b["with_auction"] == pytest.approx(b["without_auction"])
    assert any(r["without_auction"] != r["with_auction"] for r in full["predictions"])
