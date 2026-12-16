"""Descriptive movement of repeat locality keys; never infer a market price."""

from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import date
from math import expm1, isfinite, log
from statistics import median

from src.analysis.six_month.contracts import TRAIN_CITIES, add_months

from .auction_signal_coverage import Group, _histories

MIN_KEYS = 5
MIN_DISTRICTS = 2
URBAN = {
    "北京": frozenset(
        [
            "东城区",
            "西城区",
            "朝阳区",
            "丰台区",
            "石景山区",
            "海淀区",
            "门头沟区",
            "房山区",
            "通州区",
            "顺义区",
            "昌平区",
            "大兴区",
            "怀柔区",
            "平谷区",
            "密云区",
            "延庆区",
        ]
    ),
    "武汉": frozenset(
        [
            "江岸区",
            "江汉区",
            "硚口区",
            "汉阳区",
            "武昌区",
            "青山区",
            "洪山区",
            "东西湖区",
            "汉南区",
            "蔡甸区",
            "江夏区",
            "黄陂区",
            "新洲区",
        ]
    ),
    "温州": frozenset(["鹿城区", "龙湾区", "瓯海区", "洞头区"]),
    "宜昌": frozenset(["西陵区", "伍家岗区", "点军区", "猇亭区", "夷陵区"]),
}


@dataclass(frozen=True)
class Cell:
    log_price: float
    items: int


@dataclass(frozen=True)
class Pair:
    district: str
    change: float
    previous_items: int
    recent_items: int
    reference: float | None


Panel = dict[Group, dict[date, Cell]]


def read_prices(payload: dict) -> Panel:
    """Apply the existing count-reader contract before accessing training prices."""
    counts, _ = _histories(payload)
    panel: Panel = defaultdict(dict)
    for cell in payload["community_months"]:
        if cell["city"] not in TRAIN_CITIES:
            continue
        key = cell["city"], cell["district"], cell["community"]
        if key not in counts:
            continue
        month = date.fromisoformat(cell["month"] + "-01")
        price = cell.get("auction_median_yuan_sqm")
        if type(price) not in (int, float) or not isfinite(price) or price <= 0:
            raise ValueError("invalid training locality monthly median")
        panel[key][month] = Cell(log(price), counts[key][month])
    return panel


def paired_changes(
    panel: Panel,
    city: str,
    end: date,
    *,
    urban: bool,
    levels: dict[date, float] | None = None,
) -> list[Pair]:
    """Two complete three-calendar-month windows, one vote per observed month."""
    if city not in TRAIN_CITIES or end.day != 1:
        raise ValueError("expected training city and calendar month start")
    if levels is not None and not urban:
        raise ValueError("official city reference requires urban scope")
    months = [add_months(end, i) for i in range(-5, 1)]
    if levels is not None and not all(m in levels for m in months):
        raise ValueError("missing reference month")
    pairs = []
    for key in sorted(panel):
        if key[0] != city or (urban and key[1] not in URBAN[city]):
            continue
        history = panel[key]
        old = [m for m in months[:3] if m in history]
        new = [m for m in months[3:] if m in history]
        if not old or not new:
            continue
        move = median(history[m].log_price for m in new) - median(
            history[m].log_price for m in old
        )
        reference = None
        if levels is not None:
            reference = median(levels[m] for m in new) - median(levels[m] for m in old)
        pairs.append(
            Pair(
                key[1],
                move,
                sum(history[m].items for m in old),
                sum(history[m].items for m in new),
                reference,
            )
        )
    return pairs


def _pct(delta: float) -> float:
    return expm1(delta) * 100


def _sensitivity(center: float, omitted: list[float]) -> dict:
    return {
        "min_pct": _pct(min(omitted)),
        "max_pct": _pct(max(omitted)),
        "max_shift_pp": max(abs(_pct(v) - _pct(center)) for v in omitted),
        "direction_changed": any(
            (v > 0) - (v < 0) != (center > 0) - (center < 0) for v in omitted
        ),
    }


def summarize_pairs(pairs: list[Pair]) -> dict:
    districts = Counter(p.district for p in pairs)
    repeated = [p for p in pairs if min(p.previous_items, p.recent_items) >= 2]
    result = {
        "paired_keys": len(pairs),
        "districts": len(districts),
        "largest_district_keys": max(districts.values(), default=0),
        "previous_items": sum(p.previous_items for p in pairs),
        "recent_items": sum(p.recent_items for p in pairs),
        "one_item_either_window": len(pairs) - len(repeated),
        "supported_without_singletons": len(repeated) >= MIN_KEYS
        and len({p.district for p in repeated}) >= MIN_DISTRICTS,
        "auction_change_pct": None,
        "matched_calendar_reference_pct": None,
        "without_one_key": None,
        "without_one_district": None,
    }
    if len(pairs) < MIN_KEYS or len(districts) < MIN_DISTRICTS:
        return {**result, "status": "insufficient_paired_keys_or_districts"}
    values = [p.change for p in pairs]
    center = median(values)
    references = [p.reference for p in pairs if p.reference is not None]
    if references and len(references) != len(pairs):
        raise ValueError("partial calendar matching")
    # These are perturbations of the full statistic, not separately reportable
    # windows. They may leave fewer than the required keys or districts.
    by_key = [median(values[:i] + values[i + 1 :]) for i in range(len(values))]
    by_district = [
        median(p.change for p in pairs if p.district != d) for d in districts
    ]
    return {
        **result,
        "status": "descriptive_only",
        "auction_change_pct": _pct(center),
        "matched_calendar_reference_pct": _pct(median(references))
        if references
        else None,
        "without_one_key": _sensitivity(center, by_key),
        "without_one_district": _sensitivity(center, by_district),
    }
