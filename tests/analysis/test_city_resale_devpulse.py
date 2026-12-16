from scripts.analysis.city_resale_devpulse import signal, timing


def test_keep_same_companies_and_count_zeros():
    old = {k: [int(k < 3)] * 3 for k in range(7)}
    now = {k: [int(k < 4)] * 3 for k in range(6)}
    assert signal(old, now, None)["actions"] == "PBCD"
    assert not signal(old, now, 0)["actions"]
    assert signal(old, now, 5)["actions"] == "B"
    assert not signal({}, now, None)["actions"]


def test_lagged_is_independent_and_spaced_across_cities():
    records = []
    vals = {}
    for i, k in ((1, "a"), (2, "b"), (7, "b")):
        t = f"2020-{i:02d}-12"
        records.append(
            {
                "origin": t,
                "city": k,
                "keys": ["a", "b"],
                "pulse": True,
                "same": True,
                "lagged": i == 2,
            }
        )
        vals[t, "a"] = (1,)
        vals[t, "b"] = (-1,)
    v = timing(records, vals)
    assert v["pulse"]["spaced"] == [2, 2, 0, 0, 2]
    assert v["lagged"]["on"] == [1, 1, 0, -1, 1]
