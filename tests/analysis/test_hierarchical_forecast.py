"""Only synthetic transactions; never open a real holdout or mutate a collector."""

import json
from dataclasses import asdict, replace
from datetime import date
from hashlib import sha256
from math import exp
from statistics import mean

import numpy as np
import pytest
from community_mapping_fixtures import mapped_payload

from scripts.analysis import run_hierarchical_forecast as cli
from scripts.analysis.forecast_comparison import MODELS, compare
from scripts.analysis.hierarchical_forecast import (
    _standardize,
    build_panel,
    label_snapshot,
    predict_fold,
)
from scripts.analysis.paired_auction_context import auction_contexts
from src.analysis.six_month import __main__ as base_cli
from src.analysis.six_month.contracts import Transaction
from src.analysis.six_month.models import fit

START = date(2023, 12, 31)
END = date(2024, 12, 31)
AS_OF = date(2025, 7, 1)


def sale(key, day, value, i, kind="resale", district="甲"):
    uid = f"synthetic-{kind}-{district}-{key}-{day}-{i}"
    return Transaction(
        uid, uid, kind, "北京", district, key, "", day, day, value, "fixture", True
    )


def transactions():
    rows = []
    for year in (2023, 2024):
        for k in range(4):
            for i in range(3):
                for month in (8, 11):
                    day = date(year, month, 5 + i)
                    price = 10000 + k * month * 100
                    rows.append(sale(str(k), day, price, i))
                    if k < 2 or (k == 2 and month == 11):
                        rows.append(
                            sale(str(k), day, price * (0.65 + k * 0.1), i, "auction")
                        )
                if k != 3 or year == 2023:
                    rows.append(
                        sale(str(k), date(year + 1, 6, 9), 12000 + k * 50 + i, i)
                    )
    return rows


def test_city_is_median_of_other_qualified_districts_not_pooled_lots():
    def block(district, n, ratio):
        return [
            sale(
                str(k),
                date(2024, m, 3),
                10000 * (ratio if m == 11 else 1),
                0,
                "auction",
                district,
            )
            for k in range(n)
            for m in (8, 11)
        ]

    rows = (
        block("甲", 7, 9)
        + block("乙", 3, 0.8)
        + block("丙", 20, 1.25)
        + block("丁", 2, 4)
    )
    rows += [replace(r, city="武汉") for r in block("其他", 3, 7)]
    focal = ("北京", "甲", "0")
    _, contexts = auction_contexts(rows, [focal], END)
    ctx = contexts[focal]
    assert ctx.other_districts == 2
    assert exp(ctx.city_log_change) == pytest.approx(1.0)
    assert exp(ctx.district.median_log_change) == pytest.approx(9.0)
    delayed = [
        replace(r, available_at=AS_OF)
        if r.district == "乙" and r.community == "0"
        else r
        for r in rows
    ]
    _, revised = auction_contexts(delayed, [focal], END)
    assert revised[focal].other_districts == 1
    assert revised[focal].city_log_change is None


def test_missing_trend_is_not_observed_flat_and_one_asset_cannot_support_both_windows():
    rows = transactions()
    panel, _ = build_panel(rows, [END])
    assert len(panel) == 4 and all(r.target is None for r in panel)
    flat, partial, missing = [panel[i].features for i in (0, 2, 3)]
    assert flat["auction_trend"] == 0 and flat["auction_trend_missing"] == 0
    assert partial["auction_missing"] == 0 and partial["auction_trend_missing"] == 1
    assert missing["auction_missing"] == missing["auction_trend_missing"] == 1
    repeated = [
        replace(r, property_id=f"same-asset-{r.traded_at.day}")
        if r.kind == "auction" and r.community == "0"
        else r
        for r in rows
    ]
    changed, _ = build_panel(repeated, [END])
    assert changed[0].features["auction_trend_missing"] == 1
    assert changed[0].features["auction_count"] == pytest.approx(np.log(4))


def test_training_snapshot_resists_late_additions_scoring_waits_for_full_release():
    rows = transactions()
    late = replace(sale("0", date(2024, 6, 15), 99999, 9), available_at=AS_OF)
    panel, labels = build_panel(rows + [late], [START])
    first = panel[0]
    assert label_snapshot(first, labels, date(2024, 6, 30)).target is None
    assert label_snapshot(first, labels, END).target == 12001
    assert label_snapshot(first, labels, END, scoring=True).target is None
    assert label_snapshot(first, labels, AS_OF, scoring=True).target == 12001.5
    before = compare(rows, [START, END], [END], AS_OF)
    after = compare(rows + [late], [START, END], [END], AS_OF)
    assert before["folds"] == after["folds"]
    assert before["overall"]["scored"] == 3
    assert before["overall"]["predicted"] == 4
    unseen = compare(rows, [START, END], [END], END)
    assert unseen["overall"]["predicted"] == 4 and unseen["overall"]["scored"] == 0
    assert unseen["equal_city"]["mae_delta_yuan_sqm"] is None
    assert all(v == {"n": 0} for v in unseen["overall"]["scores"].values())


def test_additive_blocks_preserve_market_predictions_and_all_fold_members():
    rows = transactions()
    market = [r for r in rows if r.kind == "resale"]
    full = compare(rows, [START, END], [END], AS_OF)
    reduced = compare(market, [START, END], [END], AS_OF)
    assert full["folds"][0]["manifest"] == reduced["folds"][0]["manifest"]
    for name in MODELS[:2]:
        assert full["overall"]["scores"][name] == reduced["overall"]["scores"][name]
    assert all(v["n"] == 3 for v in full["overall"]["scores"].values())
    scores = reduced["overall"]["scores"]
    assert all(scores[k] == scores["B_market"] for k in MODELS[2:])
    panel, labels = build_panel(rows, [START, END])
    train = [label_snapshot(r, labels, END) for r in panel if r.origin == START]
    test = [r for r in panel if r.origin == END]
    predicted = predict_fold(train, test, END)
    assert predicted["B_market"] == pytest.approx(
        fit(train, END, auction=False).predict(test)
    )
    assert predicted["C_local"] != pytest.approx(predicted["B_market"])
    with pytest.raises(ValueError, match="blind"):
        predict_fold(train, [label_snapshot(test[0], labels, AS_OF)], END)
    with pytest.raises(ValueError, match="mature"):
        predict_fold([replace(train[0], label_available_at=AS_OF)], test, END)


def test_missing_values_centered_only_on_observed_training_trends():
    panel, _ = build_panel(transactions(), [START])
    columns = ("district_change", "district_missing")

    def sample(value, missing=0):
        return replace(
            panel[0], features=dict(zip(columns, [value, missing], strict=True))
        )

    train = [sample(1), sample(3), sample(777, 1)]
    fitted, future = _standardize(train, [sample(9999), sample(0, 1)], columns)
    assert fitted[2, 1] == future[1, 1] == 0
    assert fitted[0, 1] == pytest.approx(-fitted[1, 1])
    assert future[0, 1] > 1000
    assert _standardize([sample(0, 1)], [sample(5)], columns)[1].tolist() == [[1.0]]


def test_demo_all_support_patterns_and_equal_weights():
    rows, origins, cutoffs, as_of = cli.synthetic_panel()
    report = compare(rows, origins, cutoffs, as_of)
    assert report["evidence"] == "synthetic_pipeline_test_only"
    assert len(report["by_trend_support"]) == 8
    assert report["equal_month"]["scored_groups"] == 6
    assert report["equal_city"]["scored_groups"] == 4
    assert report["overall"]["predicted"] > report["overall"]["scored"] > 0
    for grouping, groups in (
        ("equal_month", report["folds"]),
        ("equal_city", list(report["by_city"].values())),
    ):
        for key, delta in report[grouping]["mae_delta_yuan_sqm"].items():
            assert delta == pytest.approx(
                mean(g["mae_delta_yuan_sqm"][key] for g in groups)
            )
    scores = report["overall"]["scores"]
    assert scores["D_district"] != scores["C_local"]
    assert scores["E_city"] != scores["D_district"]


def test_cli_synthetic_and_real_input_guards(tmp_path, monkeypatch):
    monkeypatch.setattr(cli, "OUTPUT_ROOT", tmp_path)
    monkeypatch.setattr(base_cli, "OUTPUT_ROOT", tmp_path)
    source, output = tmp_path / "panel.json", tmp_path / "report.json"
    payload = [dict(asdict(r), sold=True) for r in transactions()]
    args = [
        "compare",
        "--input",
        str(source),
        "--output",
        str(output),
        "--origins",
        f"{START},{END}",
        "--cutoffs",
        str(END),
        "--as-of",
        str(AS_OF),
    ]
    monkeypatch.setattr("sys.argv", args)
    for extra, error in (
        ({"city": "上海"}, "training cities"),
        ({"synthetic": False}, "mapping"),
    ):
        source.write_text(
            json.dumps([{**payload[0], **extra}], default=str), encoding="utf-8"
        )
        with pytest.raises(ValueError, match=error):
            cli.main()
        assert not output.exists()
    source.write_text(json.dumps(payload, default=str), encoding="utf-8")
    cli.main()
    result = json.loads(output.read_text(encoding="utf-8"))
    assert result["input_sha256"] == sha256(source.read_bytes()).hexdigest()
    assert result["overall"]["scored"] == 3
    assert not list(tmp_path.glob("*holdout*"))
    with pytest.raises(ValueError, match="overwrite"):
        cli.main()


def test_no_market_history_no_fit_and_no_undocumented_cutoffs():
    rows = [r for r in transactions() if r.kind == "auction"]
    report = compare(rows, [START, END], [END], AS_OF)
    assert report["constructed_all_origins"] == report["overall"]["predicted"] == 0
    assert report["folds"][0]["status"] == "insufficient_training_or_test_data"
    with pytest.raises(ValueError, match="origin"):
        compare(rows, [START], [END], AS_OF)
    with pytest.raises(ValueError, match="precedes"):
        compare(rows, [END], [END], START)
    with pytest.raises(ValueError, match="one cutoff"):
        compare(rows, [END, END.replace(day=2)], [END, END.replace(day=2)], AS_OF)


def test_mapping_availability_gates_peer_and_market_history_together(tmp_path):
    payload = mapped_payload()
    # Give both phases enough ordinary history to form a market anchor.
    for row in list(payload["transactions"]):
        if row["kind"] == "auction":
            payload["transactions"].append(
                dict(
                    row,
                    kind="resale",
                    source="synthetic-resale-snapshot",
                    community="合成花园别名",
                )
            )
    for entry in payload["community_mapping"]["entries"]:
        selector = entry["selector"]
        if (
            selector["phase"] == "一期"
            or selector["source"] == "synthetic-auction-snapshot"
        ):
            entry["evidence_available_at"] = "2023-07-01"
    source = tmp_path / "curated.json"
    source.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    rows, _ = cli.load_transactions(source)
    panel, _ = build_panel(rows, [date(2022, 7, 31)])
    assert len(panel) == 1 and panel[0].group[2] == "synthetic:community:二期"
    assert panel[0].features["auction_missing"] == 1
    assert panel[0].features["district_count"] == 0
