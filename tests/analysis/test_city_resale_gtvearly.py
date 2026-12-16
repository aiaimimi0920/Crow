from datetime import date

from scripts.analysis.city_resale_gtvearly import change, evidence, update


def test_repeated_reports_or_withdrawal():
    table = {}
    update(table, date(2025, 2, 1), [[100, 102], None])
    update(table, date(2025, 3, 1), [[200, 200], [99, 101]])
    assert table[date(2025, 1, 1)] == [99, 102]
    update(table, date(2025, 4, 1), [[220, 221], None])
    assert date(2025, 2, 1) not in table
    assert change([400, 410], [390, 400]) == 0


def test_low_base_not_acceleration():
    rows = {
        date(year, m, 1): [n, n]
        for year, n in [(2023, 300), (2024, 100), (2025, 200)]
        for m in range(1, 4)
    }
    q = date(2025, 3, 1)
    item = evidence(rows, q)
    assert (item["one"], item["two"], item["both"]) == (1, -1, 0)
    del rows[date(2023, 2, 1)]
    assert evidence(rows, q)["two"] is None
    del rows[date(2024, 2, 1)]
    assert evidence(rows, q) is None
