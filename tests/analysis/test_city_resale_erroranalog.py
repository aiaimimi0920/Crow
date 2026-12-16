from scripts.analysis.city_resale_erroranalog import assess, membership


def test_never_learn_from_reserved_or_own_panel():
    pools = membership(
        {"x": "primary", "y": "external", "a": "fresh", "b": "wide"}, {"fresh", "wide"}
    )
    assert pools["primary"] == pools["external"] == {"a", "b"}
    assert pools["wide"] == {"a"} and pools["fresh"] == {"b"}


def sample(label=-1):
    return {
        "forecast_pct": {"B": 1.0},
        "forecast_sign": {"B": 1},
        "moving": True,
        "observed_sign": label,
        "observed_pct": float(label),
    }


def test_missing_reversal_support_is_not_adverse_evidence():
    dates = [f"{y}-04-12" for y in range(2015, 2019)]
    dist = {t: (i, i, i) for i, t in enumerate(dates)}
    previous = {t: {k: sample() for k in "abcd"} for t in dates}
    for k in "ab":
        previous[dates[0]][k]["moving"] = False
    v = assess(dist, previous, set("abcd"), 1, dates[:3])
    assert v["support"] == "insufficient"
    assert v["selected"]["B"] == dates[1:] and "B" in v["approved"]
    assert v["selected"]["P"] == dates[:3]
    previous[dates[1]] = {k: sample(1) for k in "abcd"}
    v = assess(dist, previous, set("abcd"), 1, dates[1:])
    assert v["support"] == "not_unanimous"
    assert not v["approved"] and v["selected"]["B"] == dates[1:]


def test_better_hits_cannot_cover_a_worse_error():
    dates = [f"{y}-04-12" for y in range(2015, 2018)]
    dist = {t: (0, 0, 0) for t in dates}
    cs = {"a": sample(), "b": sample(), "c": sample(1)}
    cs["c"]["forecast_pct"]["B"] = 4.0
    cs["c"]["observed_pct"] = 4.0
    v = assess(dist, {t: cs for t in dates}, set(cs), 1, dates)
    assert v["approved"] == ["A"] and v["support"] == "supported"
