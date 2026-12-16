from scripts.analysis.city_resale_orderbend import gate
from scripts.analysis.city_resale_whmix import month

T = "2026-01-12"


def book():
    return {
        month(T, -i - j): (
            "2026-01-05" if i + j == 1 else "2025-12-01",
            {
                "sales": [9, 8] if j == 0 and i < 4 else [7, 7] if j == 0 else [10, 10],
                "discrepancy": None,
            },
        )
        for i in range(1, 7)
        for j in (0, 12, 24)
    }


def test_separate_level_and_acceleration_and_check_strict_clocks():
    b = {"a": book(), "b": book()}
    assert gate(b, T, T)["actions"] == "PD"
    assert gate(b, T, "2026-01-13")["actions"] == "PCD"
    assert not gate(b, T, "2026-01-05")["ready"]
    b["a"]["2025-12"][1]["discrepancy"] = [1, 0]
    assert not gate(b, T, T)["clean"]
    b["b"].pop("2023-12")
    assert gate(b, T, T)["actions"] == "P"
    b["b"].pop("2025-10")
    assert not gate(b, T, T)["ready"]


def test_one_flat_column_or_dissenting_firm_breaks_consensus():
    books = {k: book() for k in "abc"}
    books["c"]["2025-12"][1]["sales"][1] = 5
    assert gate(books, T, T)["actions"] == ""
    books["c"].pop("2024-12")
    assert gate(books, T, T)["actions"] == "PD"
