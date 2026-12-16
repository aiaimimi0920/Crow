from scripts.analysis.city_resale_zonepace import Pool, choose, pace, releases, train


def test_double_difference_uses_raw_tenths_and_strict_bounds():
    old = {g: [10, 0, 10, 0] for g in "AECW"}
    now = {**old, "A": [10, 1, 10, -1], "E": [10, -1, 10, 2]}
    assert pace(now, old, "E")[:6] == [0, 0, -2 / 22, 3 / 23, 0, 3 / 23]


def test_no_stale_cross_year_or_cross_definition_pair():
    def item(m, day, n=3):
        return {
            "observation_month": m,
            "public_by_day": day,
            "sales": dict.fromkeys("AECWN"[: n + 1], True),
        }

    base = item("2020-03", "2020-04-15")
    prior = item("2020-02", "2020-03-16")

    def select(p):
        return releases([p, base], "2020-04-16", "2020-04-12")

    assert select(prior)[0] == "2020-03"
    assert select(item("2020-02", "2020-03-16", 4)) is None
    assert select(item("2020-02", "2020-04-16")) is None
    assert select(item("2019-12", "2020-01-16")) is None
    assert releases([prior, base], "2020-04-15", "2020-04-12") is None


def test_pool_and_decisions_exclude_evaluation_labels():
    models = {g: Pool() for g in ("fresh", "primary")}
    v = [1] + [0] * 19
    row = {
        "cities": {
            "a": {"forecast_pct": {"X": 1}, "vector": v, "observed_pct": -1},
            "b": {"vector": v},
        }
    }
    for _ in range(35):
        train(row, {"a": "fresh", "b": "primary"}, {"fresh"}, models)
    assert models["primary"].predict(v) is None
    train(row, {"a": "fresh", "b": "primary"}, {"fresh"}, models)
    assert models["fresh"].n == 0
    scores = models["primary"].predict(v)
    assert set(choose(1, True, scores).values()) == {-0.5}
    assert choose(1, False, scores)["T"] == 1
    assert choose(1, True, {"S": [0.4, 0]})["S"] == 1
    assert choose(1, True, {"S": [0.5, 1]})["H"] == 1
