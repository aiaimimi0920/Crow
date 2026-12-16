from datetime import date

from scripts.analysis.city_resale_bankstep import assess, votes


def test_resolution_and_inverted_deposit_bound():
    points = [(1005, 1000), (1000, 1000), (1000, 1000), (1000, 1000)]
    assert votes(points, 1) == [1, 1, 1, 0]
    assert votes(points, 10) == [0, 0, 0, 0]
    assert votes([(1000, x) for x, _ in points], 1) == [-1, -1, 0, 1]


def test_missing_strict_and_suspect_endpoints():
    at = date(2021, 6, 12)
    book = {
        date(y, m, 1): (date(y, m + 1, 1), 1000, 1000, "all")
        for y in (2020, 2021)
        for m in (4, 5)
    }

    def snap():
        return assess("武汉", book, "2021-05", at, 0, False)

    assert snap()["annual"]["suspect"]
    k = date(2020, 4, 1)
    book[k] = (at, 1000, 1000, "all")
    assert snap()["state"] == "missing"
    book[k] = (date(2020, 5, 1), 1000, 1000, "CNY")
    assert snap()["state"] == "currency"
    book[k] = (date(2020, 5, 1), None, None, "all")
    assert snap()["state"] == "invalid"


def test_cut_and_new_availability():
    at = date(2026, 4, 12)
    assert assess("北京", {}, "2026-03", at, 0, False)["state"] == "break"
    assert assess("厦门", {}, "2026-03", at, 0, False)["state"] == "missing"
    assert assess("武汉", {}, "2026-01", at, 0, False)["state"] == "stale"
