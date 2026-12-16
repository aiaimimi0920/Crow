"""No network or real receipts: check slope, visibility and historical table contracts."""

from dataclasses import replace
from datetime import date, datetime
from math import expm1

import pytest

from scripts.analysis import city_legacy as legacy
from scripts.analysis import run_city_realization as cli
from scripts.analysis.city_adaptive import expand
from scripts.analysis.city_market import Release
from scripts.analysis.city_realization import calibrate, fit, summarize
from scripts.analysis.city_rolling import Bulletin, replay
from scripts.analysis.realization_phases import _summary, ensemble
from src.analysis.six_month.contracts import TRAIN_CITIES, add_months

FIRST = date(2023, 8, 1)


def sample(i, x, y):
    return {
        "origin": str(i),
        "cities": {
            "武汉": {
                "scenario_pct": {"guard": 100 * expm1(x)},
                "observed_pct": 100 * expm1(y),
            }
        },
    }


def test_fraction_shrinks_toward_half_and_clips_both_ends():
    positive = sample(1, 0.02, 0.02)
    negative = sample(2, -0.01, -0.01)
    fitted = fit([positive, negative], "武汉")
    assert fitted["n"] == 2
    assert fitted["penalty"] == pytest.approx(0.02**2 + 0.01**2)
    assert fitted["weight"] == pytest.approx(0.75)
    wrong = sample(3, 0.01, -0.03)
    assert fit([wrong, wrong], "武汉")["weight"] == 0
    assert fit([positive, sample(4, -0.02, -0.06)], "武汉")["weight"] == 1
    assert (
        fit([positive, sample(5, 0.0001, 0.05), sample(6, 0, -0.02)], "武汉")["weight"]
        == 0.5
    )
    # Σxy = 0.0001, λ = Σxx = 0.0005, so (Σxy + λ/2)/(Σxx + λ) = 0.35.
    assert fit([positive, wrong], "武汉")["weight"] == pytest.approx(0.35)
    assert fit([wrong], "武汉")["penalty"] is None


def records():
    rows = []
    for i in range(36):
        m = add_months(date(2023, 1, 1), i)
        pub = add_months(m, 1).replace(day=16)
        rows.append(
            Bulletin(Release(m, pub, dict.fromkeys(TRAIN_CITIES, 101), True), pub)
        )
    return rows


def run(rows, clock="retrieval", as_of=cli.AS_OF):
    b = replay(rows, FIRST, add_months(FIRST, 14), as_of, clock=clock, day=12)
    return calibrate(expand(rows, b))


def test_history_is_nonoverlapping_mature_and_inclusive_on_exact_day():
    rows = records()
    w = run(rows)
    assert w[-2]["cities"]["北京"]["status"] == "insufficient_history"
    final = w[-1]["cities"]["北京"]
    assert final["fit_origins"] == ["2024-02-12", "2023-08-12"]
    assert final["weight"] == pytest.approx(0.75)
    assert final["scenario_pct"]["realization"] == pytest.approx(100 * (1.01**4.5 - 1))
    s = summarize(w)["overall"]
    assert s["mode_counts"] == {"estimated": 4, "insufficient_history": 56}
    assert s["estimated_only"]["better"] == 4 and s["tied"] == 56
    # Delayed intermediate January value blocks the first target even
    # though its final February value has already been published.
    january = rows[12]
    rows[12] = replace(
        january, release=replace(january.release, available=date(2024, 10, 13))
    )
    assert run(rows)[-1]["cities"]["北京"]["status"] == "insufficient_history"
    assert run(rows, clock="publication_proxy")[-1]["cities"]["北京"] == final
    rows[12] = replace(
        january, release=replace(january.release, available=date(2024, 10, 12))
    )
    assert run(rows)[-1]["cities"]["北京"] == final


def test_future_truth_cannot_change_fit_and_cities_do_not_borrow():
    rows = records()
    original = run(rows)[-1]["cities"]
    for i in range(8, 14):
        old = rows[i].release
        rows[i] = replace(
            rows[i], release=replace(old, indices={**old.indices, "武汉": 96})
        )
    changed = run(rows)[-1]["cities"]
    assert changed["北京"] == original["北京"]
    assert changed["武汉"]["weight"] != original["武汉"]["weight"]
    for i in range(20, len(rows)):
        rows[i] = replace(
            rows[i],
            release=replace(rows[i].release, indices=dict.fromkeys(TRAIN_CITIES, 80)),
        )
    future = run(rows)[-1]["cities"]
    for city, c in future.items():
        assert c["scenario_pct"] == changed[city]["scenario_pct"]
        assert c["weight"] == changed[city]["weight"]
        assert c["observed_pct"] != changed[city]["observed_pct"]
    pending = run(rows, as_of=date(2024, 10, 12))[-1]["cities"]["北京"]
    assert pending["status"] == "estimated" and pending["errors_pp"] is None


def test_guarded_and_backfilled_never_count_as_learned():
    rows = records()
    for i in (18, 19):
        rows[i] = replace(
            rows[i],
            release=replace(rows[i].release, indices=dict.fromkeys(TRAIN_CITIES, 97)),
        )
    w = run(rows)
    assert w[-1]["cities"]["北京"]["sufficient"]
    assert w[-1]["cities"]["北京"]["status"] == "guarded_or_flat"
    assert w[-1]["cities"]["北京"]["scenario_pct"]["realization"] == 0
    assert summarize(w)["overall"]["estimated_only"]["n"] == 0
    backfilled = [
        replace(b, release=replace(b.release, available=cli.AS_OF)) for b in rows
    ]
    assert summarize(run(backfilled))["overall"]["mae_pp"]["realization"] is None
    panel = replay(
        rows, FIRST, add_months(FIRST, 1), cli.AS_OF, clock="retrieval", day=12
    )
    with pytest.raises(ValueError, match="ordered"):
        calibrate(expand(rows, panel)[::-1])


def fixture_page(number, year, month):
    name = "二手住宅价格指数" if year == 2017 else "二手住宅销售价格指数"

    def row(items):
        return "<tr>" + "".join(f"<td>{item}</td>" for item in items) + "</tr>"

    header = (
        row(["城市", name] * 2) + row(["环比", "同比", "定基"] * 2)
        if number == 4
        else row(["城市", "环比", "同比", "定基"] * 2)
    )
    header += row(["上月=100", "上年同月=100", "2015年=100"] * 2)
    body = row(["北京", 97, 108, 124, "武汉", 98, 110, 125]) + row(
        ["宜昌", 99, 107, 130, "温州", 100, 110, 150]
    )
    return (
        f"<p>成文日期2019年12月16日</p><p>{year}/{month + 1:02d}/16 09:30</p>"
        f"<p>表{number}：{year}年{month}月70个大中城市{name}</p><table>{header}{body}</table>"
    )


@pytest.mark.parametrize(
    "number,year,month", [(4, 2017, 8), (3, 2018, 2), (2, 2019, 11)]
)
def test_resale_heading_and_both_column_panels_required(number, year, month):
    page = fixture_page(number, year, month)
    key = f"{year}-{month:02d}"
    stamp = datetime(2026, 12, 12, tzinfo=legacy.BEIJING)
    snapshot = legacy.parse(key, page.encode(), stamp)
    assert snapshot["table_number"] == number
    assert legacy.bulletin(snapshot).release.indices == {
        "北京": 97,
        "武汉": 98,
        "温州": 100,
        "宜昌": 99,
    }
    if key == "2019-11":
        assert (
            snapshot["published_at"] is None
            and snapshot["public_by_day"] == "2019-12-16"
        )
    for old, new in (
        ("上月=100", "上年同月=100"),
        ("二手住宅", "新建住宅"),
        ("表" + str(number), "表1"),
    ):
        with pytest.raises(ValueError):
            legacy.parse(key, page.replace(old, new).encode(), stamp)
    with pytest.raises(ValueError, match="conflicting"):
        legacy.parse(key, (page + page.replace(">97<", ">95<")).encode(), stamp)
    with pytest.raises(ValueError):
        legacy.bulletin({**snapshot, "input_available_at": snapshot["published_at"]})
    for changed in (
        {"public_by_day": "2019-12-19"},
        {"table_number": 1},
        {"snapshot_sha256": "bad digest"},
    ):
        with pytest.raises(ValueError):
            legacy.bulletin({**snapshot, **changed})


def test_official_english_edition_requires_exact_month_resale_header_and_mm_order():
    def row(values):
        return "<tr>" + "".join(f"<td>{v}</td>" for v in values) + "</tr>"

    title = "Price Indices of Second-Hand Residential Buildings"
    text = (
        "Cities in October 2017 National Bureau of Statistics of China 2017-11-20 14:50"
        + "<table>"
        + row(["Sales " + title + " in 70 Large and Medium-Sized Cities"])
        + row(["Table IV"])
        + row(["Cities", title] * 2)
        + row(["M/M", "Y/Y", "Fixed Base"] * 2)
        + row([""] * 8)
        + row(["Beijing", 98, 120, 112, "Wuhan", 101, 102, 108])
        + row(["Yichang", 99, 107, 130, "Wenzhou", 100, 110, 150])
        + "</table>"
    )
    stamp = datetime(2026, 12, 12, tzinfo=legacy.BEIJING)
    sample = legacy.parse("2017-10", text.encode(), stamp)
    assert legacy.bulletin(sample).release.indices == {
        "北京": 98,
        "武汉": 101,
        "温州": 100,
        "宜昌": 99,
    }
    for token in ("M/M", "October", "Second-Hand", "Table IV", "Yichang"):
        with pytest.raises(ValueError):
            legacy.parse("2017-10", text.replace(token, "other").encode(), stamp)


def test_six_phases_keep_equal_votes_and_exclude_not_yet_mature_targets():
    original = run(records())
    windows = ensemble(original)
    last = windows[-1]
    fitted = last["cities"]["北京"]
    # One phase has two mature observations, five still use 0.5.
    assert fitted["eligible_phases"] == 1
    assert fitted["weight"] == pytest.approx((0.75 + 5 * 0.5) / 6)
    assert max(last["phase_origins"], key=len) == ["2023-08-12", "2024-02-12"]
    assert sum(map(len, last["phase_origins"])) == 7
    assert not windows[-2]["cities"]["北京"]["applied"]
    original[0]["mature_on"] = "2024-10-13"
    late = ensemble(original)[-1]["cities"]["北京"]
    assert not late["applied"] and late["weight"] == 0.5
    assert (
        late["phased_pct"]
        == original[-1]["cities"]["北京"]["scenario_pct"]["half_guard"]
    )


def test_phases_do_not_learn_from_current_target_or_use_proxy_when_strict():
    rows = records()
    full = ensemble(run(rows))[-1]["cities"]["温州"]
    pending = ensemble(run(rows, as_of=date(2024, 10, 12)))[-1]["cities"]["温州"]
    assert full["phased_pct"] == pending["phased_pct"]
    assert pending["errors_pp"] is None
    late = [replace(b, release=replace(b.release, available=cli.AS_OF)) for b in rows]
    missing = ensemble(run(late))
    assert all("cities" not in w for w in missing)
    assert _summary(missing, TRAIN_CITIES)["mae_pp"]["phased"] is None


def test_stability_only_counts_adjacent_months_where_both_methods_were_used():
    rows = records()
    panel = replay(
        rows, FIRST, add_months(FIRST, 16), cli.AS_OF, clock="retrieval", day=12
    )
    original = calibrate(expand(rows, panel))
    windows = ensemble(original)
    stats = _summary(windows, ("宜昌",))
    assert stats["both_applied"]["n"] == 3
    assert stats["consecutive_pairs"] == 2
    assert stats["median_abs_change"]["weight"] == pytest.approx(0.25 / 6)
    assert _summary(windows[:-2] + windows[-1:], ("宜昌",))["consecutive_pairs"] == 0
    with pytest.raises(ValueError, match="duplicate"):
        ensemble([original[0], original[0]])


def test_period_cutoffs_by_target_not_last_feature():
    assert (
        cli._period({"origin": "2019-05-12", "target_month": "2019-11"})
        == "earlier_only"
    )
    assert (
        cli._period({"origin": "2019-06-12", "target_month": "2019-12"}) == "boundary"
    )
    assert (
        cli._period({"origin": "2020-07-12", "target_month": "2021-01"}) == "reviewed"
    )
