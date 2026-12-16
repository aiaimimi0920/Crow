from scripts.analysis.city_resale_arrival import choose, decisions, votes


def issue(day, ready, code, vendor="wind"):
    return {
        "source": "BOC",
        "vendor": vendor,
        "period": "2022-01-" + day,
        "ready": "2022-01-" + ready,
        "code": code,
        "votes": {"x": [-1, -1]},
    }


def test_no_same_day_or_older_week_as_fresh_and_latest_known_only():
    rows = [
        issue("02", "03", "a"),
        issue("03", "12", "b"),
        issue("12", "13", "c"),
        issue("13", "14", "d"),
        issue("13", "15", "e"),
        issue("13", "16", "f"),
    ]
    r = choose(rows, "2022-01-12", "2022-01-16")
    assert [v["code"] for v in r["old"]] == ["a"]
    assert [v["code"] for v in r["fresh"]] == ["e"]
    assert choose(rows + [issue("14", "15", "g", "ifind")], "2022-01-12", "2022-01-16")[
        "mixed"
    ]


def test_local_median_and_inconclusive_majority():
    v = {k: [1, d] for k, d in zip("abcde", (-1, -3, -5, -5, -7), strict=True)}
    assert votes(v, set(v))["a"] == [-1, 0]
    assert votes(v, set(v))["e"] == [-1, -1]
    assert not votes(v, set("abcd"))
    a, b = issue("13", "14", "x"), issue("14", "15", "y")
    a["votes"]["x"] = [-1, 0]
    batch = choose([a, b], "2022-01-12", "2022-01-16")
    assert decisions(batch, {"x": 1}, {"x": 1})["x"]["actions"] == "BC"
    assert not decisions(batch, {"x": -1}, {"x": 1})["x"]["actions"]
