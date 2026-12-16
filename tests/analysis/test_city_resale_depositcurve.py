"""Term selection, publication cutoffs and compounding boundaries."""

import pytest
from bs4 import BeautifulSoup

from scripts.analysis.city_resale_deposit_source import TITLE, extract, index
from scripts.analysis.city_resale_depositcurve import flags, rates, recovering


def test_short_history_never_borrows_a_later_city():
    from scripts.analysis.city_resale_depositcurve import available

    cal = {1: ("a", {"x": 1}), 2: ("b", {"x": 2, "y": 2})}
    assert available(cal, [0, 1], "b", "xy") == set()
    assert available(cal, [1, 2], "b", "xy") == {"x"}
    with pytest.raises(ValueError, match="unreleased"):
        available(cal, [1, 2], "a", "xy")


def test_calendar_excludes_issue_day_and_bounds_either_leg():
    def row(day, bp):
        return {"public_by": day, "bp": bp}

    source = [
        row("2020-01-30", [300, 400, 450]),
        row("2020-01-31", [290, 400, 450]),
        row("2020-07-31", [280, 390, 425]),
        row("2020-08-01", [270, 380, 415]),
    ]
    assert rates(source, "2020-08-01") == {
        "from": "2020-01-31",
        "to": "2020-07-31",
        "changes": [-10, -10, -25],
    }
    assert flags([-10, -10, -25]) == "PBD"
    assert flags([-25, -25, -25]) == "BD"
    assert flags([10, 0, 0]) == "D"
    assert flags([0, -10, -10]) == "PBCD"


def test_monthly_print_precision_and_incomplete_history():
    assert recovering([998] * 3 + [1000] * 3)
    assert not recovering([999] * 3 + [1000] * 3)
    assert not recovering([1000] * 3 + [1002] * 3)
    with pytest.raises(ValueError, match="two quarters"):
        recovering([997] * 5)


def test_latest_of_link_listing_and_table_not_earliest():
    title = TITLE + "2014-11-22"
    html = f'<li><a href="./201411/t20141124_99.html" title="{title}">{title}</a><span>[ 2014-11-23 ]</span></li>'
    assert index(BeautifulSoup(html, "html.parser"))[0][-1] == "2014-11-24"


def test_mixed_terms_or_duplicate_tables_rejected():
    html = f'<title>{TITLE}</title><h2 class="title">{TITLE}</h2><table></table><table></table>'
    with pytest.raises(ValueError, match="wrong deposit"):
        extract(BeautifulSoup(html, "html.parser"), TITLE)
