from scripts.analysis.run_city_funds_momentum import (
    FIELDS,
    changes,
    decide,
    effects,
    trend,
)


def test_strict_changes_require_both_full_steps():
    assert trend([0, 2, 4]) == 1 and trend([8, 2, -1]) == -1
    for series in ([0, 1, 3], [2, 4, 0], [1, None, 5], [2, 0, -1]):
        assert trend(series) == 0


def test_no_crossing_gap_or_revision():
    def rows(y):
        return [
            {
                **dict.fromkeys(FIELDS, 2 * m),
                "observation_month": f"{y}-0{m}",
                "public_by_day": f"{y}-0{m + 1}-15",
            }
            for m in (2, 3, 4)
        ]

    full = rows(2024)
    assert changes(full, "2024-06-12", "2024-06-12") == dict.fromkeys(FIELDS, 1)
    assert not changes(full, "2024-05-12", "2024-05-15")
    assert not changes(full[1:], "2024-06-12", "2024-06-12")
    assert not changes(rows(2023), "2023-06-12", "2023-06-12")
    full[-1][FIELDS[2]] = None
    assert changes(full, "2024-06-12", "2024-06-12")[FIELDS[2]] == 0


def test_symmetric_nonconflicting_vote_and_ablation():
    for s in (-1, 1):
        f = dict.fromkeys("UQTDZB", s * 2)
        r = dict.fromkeys(FIELDS, -s)
        assert decide(f, s * 2, 100, r)["forecast_pct"]["B"] == -s
        p = decide(f, s * 2, 100 + s, r)["forecast_pct"]
        assert p["B"] == p["N"] == s * 2 and p["M"] == -s
        c = decide(f, s * 2, 100, {**r, FIELDS[0]: 0})
        assert c["forecast_pct"]["B"] == 2 * s
        g = effects(
            [{"cities": {"city": {**c, "observed_sign": -s, "observed_pct": -s}}}]
        )
        assert g["extra"][FIELDS[0]] == {"n": 1, "gained": 1, "lost": 0}
        assert decide({**f, "Q": -s}, s * 2, 100, r)["forecast_pct"]["B"] == 2 * s
    assert decide(f, -1, 100, r)["forecast_pct"]["B"] == -1
