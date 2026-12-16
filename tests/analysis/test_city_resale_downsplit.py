from itertools import product

from scripts.analysis.city_resale_downsplit import audit, separate, split


def test_disjoint_downside_paths_never_interpret_missing_as_opposition():
    for a, b, u, n, q, r in product((-1, 0, 1), repeat=6):
        ev = {
            "annual": (a, b),
            "edge": (u, n),
            "momentum": (q or None, r),
            "votes": {"B": 1},
        }
        v = split(ev)
        assert v["C"] == 1
        assert v["Y"] == -int((a, b, u, n, q, r) == (-1, -1, -1, 1, 1, 1))
        assert v["P"] == -int(
            (u, n, q, r) == (-1,) * 4 and (a, b) in [(1, 1), (-1, 1), (1, -1)]
        )
        assert v["B"] == v["P"] + v["Y"] <= 0
        assert v["B"] >= v["H"]


def test_disjoint_targets_exclude_five_months_either_side_not_six():
    assert separate("2019-03-12") and not separate("2019-04-12")
    assert separate("2020-04-12") and not separate("2020-03-12")
    assert separate("2020-11-12") and not separate("2020-12-12")
    assert separate("2021-12-12") and not separate("2021-11-12")


def test_path_attribution_keeps_the_same_month_pool_and_excludes_seed_years(
    monkeypatch,
):
    monkeypatch.setattr(
        "scripts.analysis.city_resale_downsplit.market.audit", lambda rows: {}
    )

    def row(t, arm):
        def cell(y, changed):
            f = {"A": 1, "B": 1, "Y": 1, "P": 1}
            if changed:
                f["B"] = f[arm] = -1
            return {
                "credit_turn": {"month": t[:7], "votes": {"Y": -int(arm == "Y")}},
                "year_end": t[:7],
                "issued": t,
                "forecast_sign": f,
                "observed_sign": y,
            }

        return {"origin": t, "cities": {"a": cell(-1, True), "b": cell(1, False)}}

    d = audit([row("2021-05-12", "Y"), row("2020-01-12", "P")])["split"]
    assert d["paths"]["Y"]["2021"]["matched"] == 0
    assert d["paths"]["P"]["2020"]["gained"] == 1
    assert d["omit_seeds"] == 1 and d["disjoint"] == 0
