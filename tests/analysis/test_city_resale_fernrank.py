import pytest

from scripts.analysis.city_resale_fernrank import analyze, choose, diagnostic


def events(t, strengths, nets, alert=True):
    return [
        {
            "origin": t,
            "stage": "initial",
            "h": -1,
            "bits": [True] * 9,
            "p": [[0.8 if alert else 0.3]],
            "actions": "P" if alert else "",
            "x": x,
            "net": v,
            "delta": -v,
        }
        for x, v in zip(strengths, nets, strict=True)
    ]


def test_tied_endpoint_rejects_both_and_keeps_diagnostic():
    rows = events("2021-07-12", [7, 7, 1], [1, -1, -1])
    choose(rows)
    assert not any(r["actions"] for r in rows)
    v = analyze(rows)
    assert v["alerts"]["auc"] == 0.75
    assert v["alerts"]["pairs"] == 0
    assert v["alerts_outside"]["auc"] is None


def test_no_collisions_across_versions_or_directions_or_warmup():
    rows = events("2021-06-12", [1, 2, 3, 4, 5], [-1, -1, 1, 1, 1])
    rows[1]["h"] = 1
    rows[2]["stage"] = "revision"
    rows[3]["bits"][0] = False
    rows[4].update(p=None, actions="")
    choose(rows)
    assert not any(r["end"] for r in rows)
    assert diagnostic(rows)["classes"] == 0


def test_equal_months_spaced_and_uniform_without_trading_quiet_rows():
    rows = events("2020-01-12", [5, 2, 3], [1, -1, 0])
    rows += events("2020-02-12", [1, 2], [1, -1], False)
    rows += events("2020-07-12", [2, 1], [1, -1])
    choose(rows)
    assert [r["actions"] for r in rows] == ["PC", "BD", "", "", "", "PC", "BD"]
    v = analyze(rows)
    assert v["all"]["auc"] == pytest.approx(2 / 3)
    assert v["all"]["spaced_auc"] == 1
    assert v["alerts"]["comparison"] == {
        "high": [2, -2],
        "low": [-2, 2],
        "uniform": [0, 0],
    }
    assert v["all"]["ceiling"] == 3
    rows[1]["p"] = [[0.1]]
    with pytest.raises(ValueError, match="inconsistent risk"):
        choose(rows)
