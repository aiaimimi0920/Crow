from scripts.analysis.city_resale_volnull import audit, reassign, recast, weeks


def test_six_month_block_may_start_in_a_gap():
    rows = []
    for m, n in [(2, 1), (3, -1)]:
        t = f"2020-{m:02d}-12"
        rows.append(
            {
                "origin": t,
                "issued": t,
                "actions": "PB",
                "parent": False,
                "votes": {"x": True},
                "city": "a",
                "net": n,
                "h": -1,
                "adverse": n,
                "delta": 0,
            }
        )
    assert audit(rows, "2021-01-12")["drop_six"] == -1


def test_reassign_never_replaces_with_missing_evidence():
    rows = [
        {"origin": "a", "city": "x", "net": n, "actions": a, "votes": v}
        for n, a, v in [(1, "PB", {"a": True}), (-1, "BC", {"b": False}), (-1, "D", {})]
    ]
    r = reassign(rows, "origin")
    assert r["expected"] == 0 and r["count"] == 2 and r["at_least"] == 1
    assert reassign(rows, "sources")["count"] == 1
    assert reassign([], "origin")["distribution"] == [[0, 1]]


def test_no_backfill_or_same_day_and_new_intersection():
    t = "2020-12-12"
    votes = {str(i): [1, 0] for i in range(5)}
    row = {
        "period": "2020-12-01",
        "ready": "2020-12-02",
        "source": "BOC",
        "code": "a",
        "votes": votes,
    }
    recent = {
        **row,
        "source": "GJ",
        "period": "2020-12-06",
        "ready": "2020-12-07",
        "code": "b",
    }
    items = [row, recent, {**row, "code": "c", "period": t, "ready": t}]
    chosen = weeks(items, {"b": {"0": "P"}}, [t], 0)
    assert chosen[t] == {"code": "b", "source": "GJ", "votes": {}}
    assert weeks(items, {}, [t], 7)[t]["code"] == "a"
    assert (
        recast(
            {"origin": t, "city": "0", "actions": "D", "votes": {"x": True}},
            chosen,
            True,
        )
        is None
    )
