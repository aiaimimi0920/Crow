from datetime import date

import pytest

from scripts.analysis.city_resale_creditwedge import confirm, stress
from scripts.analysis.city_resale_creditwedge_source import extract, rates
from scripts.analysis.city_resale_mortgagecost import snapshot


def test_pdf_split_needs_both_halves_and_no_conflicting_rate():
    pages = [""] * 11 + ["其中，一", "7般贷款加权平均利率为7.16%"]
    assert extract(pages, "2013Q3") == ("12-13", "7.16")
    with pytest.raises(ValueError, match="split"):
        extract([""] * 12 + pages[-1:], "2013Q3")
    with pytest.raises(ValueError):
        extract(pages + ["一般贷款加权平均利率7.12"], "2013Q3")


def test_pair_must_match_clock_digest_and_difference():
    row = {
        "quarter": "2020Q1",
        "strict": "2020-05-11",
        "pdf_sha256": "digest",
        "rate_pct": "4.32",
        "bp": 432,
    }
    src = b"quarter,page,strict,pdf_sha256,general_pct,housing_pct,spread_bp\n2020Q1,1,2020-05-11,digest,5.32,4.32,-100\n"
    assert rates({1: row}, src)["W"][1]["bp"] == -100
    for a, b in [(b"-100", b"100"), (b"05-11", b"05-10"), (b"digest", b"other")]:
        with pytest.raises(ValueError):
            rates({1: row}, src.replace(a, b))


def test_no_late_prior_or_current_quarter_and_no_stale_substitution():
    rows = {
        date(2020, 3, 1): {"strict": "2020-05-12", "quarter": "2020Q1", "bp": -90},
        date(2019, 12, 1): {"strict": "2020-05-13", "quarter": "2019Q4", "bp": -100},
    }
    assert snapshot(rows, "2020-05-12", "2020-05-12", "strict") is None
    assert snapshot(rows, "2020-05-12", "2020-05-13", "strict")["prior"] is None
    assert snapshot(rows, "2020-09-12", "2020-09-12", "strict") is None


def test_strict_two_tick_spread_and_local_confirmation():
    info = {"bp": -80, "prior": {"bp": -83}, "year": {"bp": -82}}
    group = dict.fromkeys("WGH", info)
    assert confirm(2, 999, group) == {
        "W": 2,
        "Q": -1,
        "H": -1,
        "G": -1,
        "U": -1,
        "D": 2,
    }
    assert set(confirm(2, 1000, group).values()) == {2}
    info["year"] = {"bp": -83}
    assert set(confirm(2, 999, group).values()) == {-1}
    assert set(confirm(-2, 1001, group).values()) == {-2, 1}
    assert set(confirm(0, 1001, group).values()) == {0}


def test_stress_removes_shared_comparator_even_if_different_issue():
    def window(month, now, prev, year):
        cell = {
            "forecast_pct": {"L": 1, "W": -0.5},
            "forecast_sign": {"L": 1, "W": -1},
            "observed_pct": -1,
            "observed_sign": -1,
        }
        return {
            "origin": month + "-12",
            "cities": {"武汉": cell},
            "vintage": {
                "W": {
                    "quarter": now,
                    "prior": {"quarter": prev},
                    "year": {"quarter": year},
                }
            },
        }

    result = stress(
        [
            window("2020-06", "2020Q1", "2019Q4", "2019Q1"),
            window("2020-07", "2020Q1", "2019Q4", "2019Q1"),
            window("2021-06", "2021Q1", "2020Q4", "2020Q1"),
        ]
    )
    assert result["once"]["net"] == result["spaced"]["net"] == 2
    assert result["without_report"] == 0
