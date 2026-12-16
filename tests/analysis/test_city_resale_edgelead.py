import pytest

from scripts.analysis.city_resale_edgelead import audit, decide, flow, replay


@pytest.mark.parametrize("s", [-1, 1])
def test_strict_crossing_excludes_exact_zero_and_disagreement(s):
    f = {"N": s, "J": s / 2}
    exact = {"N": 2 * s, "J": s}
    assert decide(f, exact, -s, -s, 0)[0]["B"] == f["J"]
    old = {"N": 3 * s, "J": s}
    calls, ok = decide(f, old, -s, -s, 0)
    assert ok and calls["B"] == calls["C"] == calls["F"] == -s / 4
    assert calls["M"] == calls["L"] == s / 2
    assert not decide(f, {**old, "J": -s}, 0, -s, 0)[1]
    assert decide(f, old, -2 * s, 0, -s)[0]["L"] == -s / 4


def test_newer_report_cannot_be_substituted_or_used_on_publication_day():
    def report(month, day, v):
        return {
            "observation_month": month,
            "public_by_day": day,
            "residential_yoy_tenths": v,
            "deposit_yoy_tenths": v,
            "mortgage_yoy_tenths": v,
            "residential_supply": {"starts": [0, 0]},
        }

    rs = [
        report("2021-02", "2021-03-16", 0),
        report("2021-03", "2021-04-16", 2),
        report("2021-04", "2021-05-17", 4),
    ]
    w = {
        "origin": "2021-05-12",
        "issued_on": "2021-05-12",
        "reference_month": "2021-03",
    }
    assert flow(rs, w) == 1
    assert flow(rs, {**w, "issued_on": "2021-05-18"}) == 0
    assert flow(rs, {**w, "reference_month": "2021-04", "issued_on": "2021-05-17"}) == 0


def test_future_call_is_only_in_settlement_and_last_alert_retained():
    def row(m, n):
        return {
            "origin": f"2020-0{m}-12",
            "issued_on": f"2020-0{m}-12",
            "reference_month": f"2020-0{m - 2}",
            "cities": {
                k: {"forecast_pct": {"N": n, "J": n, "U": n}, "observed_sign": 1}
                for k in "ab"
            },
        }

    def run(rows):
        return replay(rows, {"a": "x", "b": "y"}, {"x", "y"}, [])

    rows = [row(4, 3), row(5, 1)]
    early = run(rows)
    later = run(rows + [row(6, -1)])
    assert early == later[:-1]
    assert audit(early)["steps"]["C_missing"]["net"] == -2
    assert audit(later)["steps"]["C_turn"]["net"] == -2
    with pytest.raises(ValueError, match="nonconsecutive"):
        run([row(4, 3), row(6, 1)])
