from scripts.analysis.city_resale_weekclock import arms, calendar, fits, interval, lead


def test_printed_precision():
    assert fits(150, 100, 50)
    assert fits(150, 100, 51)
    assert not fits(150, 100, 53)
    assert fits(0, 100, -100) is None
    assert lead(interval(101, 100), [(1, 1)] * 2, -1) == (False, False)


def test_same_vendor_strictly_earlier():
    def report(key, end, ready, vendor):
        return {"code": key, "end": end, "ready": ready, "vendor": vendor, "cities": {}}

    b = report("b", "2024-03-08", "2024-03-11", "v")
    a = report("a", "2023-03-10", "2023-03-12", "v")
    assert calendar([a, b], {}, {})["b"]["year"] == "a"
    assert "year" not in calendar([dict(a, ready=b["ready"]), b], {}, {})["b"]
    assert "year" not in calendar([dict(a, vendor="other"), b], {}, {})["b"]


def test_same_pool_two_weeks_and_minimum_other_votes():
    pool = {
        k: [interval(x, 100)] * 4 for k, x in zip("abc", (140, 120, 110), strict=True)
    }
    assert arms(pool, "a", -1) == "PBCD"
    assert arms(pool, "b", -1) == "C"
    assert not arms(pool, "a", 1)
    pool["a"][0] = interval(100, 100)
    assert arms(pool, "a", -1) == "BD"
