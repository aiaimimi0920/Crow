"""Publication gates, table formats and within-month comparisons."""

import pytest

from scripts.analysis.city_resale_demand35 import contrast, load, match, signal
from scripts.analysis.run_city_resale_demand35 import CATALOG, ROOT, SOURCE


def inputs():
    return (ROOT / SOURCE).read_bytes(), CATALOG.read_bytes()


def test_header_switch_and_earlier_version():
    book = load(*inputs())
    assert book["2025-11"]["extra"]["北京"] == 13476
    assert book["2026-01"]["reported"]["北京"] == 16517
    assert book["2026-02"]["est"]["北京"] == 7627
    assert not signal(book, "2025-10-01", "2025-10-21", "public")
    assert not signal(book, "2026-03-01", "2026-03-19", "retrieved")
    info, obs = signal(book, "2026-02-01", "2026-02-12", "public")
    assert info["prior"] == "2025-11" and obs["北京"]["prior"] == 13476
    del book["2026-01"]
    info, obs = signal(book, "2026-03-01", "2026-03-12", "public")
    assert info["prior"] is None and all("B" not in v["actions"] for v in obs.values())


def test_no_backfill_or_future_dependency():
    book = load(*inputs())
    t = "2025-11-01"
    snapshot = signal(book, t, "2025-11-12", "public")
    assert snapshot[0]["prior"] == "2025-09"
    book["2025-11"]["reported"].clear()
    assert signal(book, t, "2025-11-12", "public") == snapshot
    book["2025-09"]["public"] = book["2025-10"]["public"]
    assert signal(book, t, "2025-11-12", "public")[0]["prior"] == "2025-08"


def test_partial_duplicate_and_foreign_rows():
    raw, meta = inputs()
    for bad in (
        raw.splitlines(keepends=True)[0] + raw.split(b"\n", 2)[2],
        raw + b"\n" + raw.splitlines()[1],
        raw.replace("北京".encode(), b"bad", 1),
        raw.replace(b"14493", b"0", 1),
    ):
        with pytest.raises(ValueError):
            load(bad, meta)


def test_relative_not_absolute_and_ties():
    def signals(factor):
        book = {
            "2025-08": {"public": "2025-09-01", "est": dict.fromkeys("abc", 100)},
            "2025-09": {
                "public": "2025-10-01",
                "est": {"a": 7 * factor, "b": 4 * factor, "c": 5 * factor},
                "reported": {"a": 120, "b": 100, "c": 100},
            },
        }
        return signal(book, "2025-10-01", "2025-10-12", "public")[1]

    for factor in (1, 100):
        obs = signals(factor)
        assert [x["actions"] for x in obs.values()] == ["PBC", "", ""]


def test_matched_budget_pairs_and_empty_months():
    rows = [
        {
            "city": k,
            "origin": t,
            "cap": f,
            "actions": a,
            "net": n,
            "est": 30,
            "reported": 10,
            "prior": p,
        }
        for k, t, f, a, n, p in [
            ("a", "1", -2, "PBC", 1, 9),
            ("b", "1", -1, "", -1, 11),
            ("b", "2", -2, "", -1, None),
        ]
    ]
    match(rows[:2])
    assert [r["actions"] for r in rows] == ["PBC", "D", ""]
    q = contrast(rows, "2")
    assert q["expected"] == 0 and q["before_six"] == 1
    assert q["ranks"] == {"E": [1, 2], "S": [2, 2], "cap": [0, 2], "cap_with_S": [0, 2]}
    assert contrast([], "2")["months"] == {}
