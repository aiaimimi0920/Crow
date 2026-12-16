import pytest

from scripts.analysis import city_resale_fundguard as model

F = {"A": -1, "U": 1, "C": 0.3, "Y": -1, "B": -0.5}


def test_missing_vote_is_not_a_veto_but_conflict_and_local_dissent_are():
    c, tag = model.combine(F, 0, 1)
    assert tag == "C" and c["B"] == c["P"] == 0.3 and c["H"] == -0.5
    y, tag = model.combine(dict(F, C=-1, Y=0.3), 1, None)
    assert tag == "Y" and y["B"] == 0.3
    for p in (model.combine(F, -1, 1)[0], model.combine(dict(F, U=-2), 1, 1)[0]):
        assert p["R"] == 0.3 and p["B"] == -0.5 and p["P"] == -1


def test_repeated_confirmation_counts_once_and_fails_closed_on_disagreement():
    p, tag = model.combine(dict(F, Y=0.3), 1, 1)
    assert p["B"] == 0.3 and tag == "CY"
    with pytest.raises(ValueError, match="inconsistent"):
        model.combine(dict(F, Y=0.4), 1, 1)


def test_offset_cannot_force_reversal_or_erase_flat():
    for value in (0, 0.2):
        p, tag = model.combine(dict(F, C=-1, B=value), 1, None)
        assert not tag and p["B"] == p["H"] == -1
    assert model.combine(dict.fromkeys(F, 0), 0, None)[0]["B"] == 0


def test_mirror_excludes_adjustments_that_would_force_a_sign_change(monkeypatch):
    monkeypatch.setattr(model.prior, "audit", lambda rows: {})

    def city(b):
        return model.project(
            {"forecast_pct": {"U": 1}, "observed_pct": 1.5, "observed_sign": 1},
            {"A": 1, "P": 1, "B": b},
        )

    z = model.audit([{"cities": {"a": city(1.5), "b": city(2), "c": city(3)}}])[
        "attribution"
    ]
    assert z["matched"]["n"] == 1 and z["excluded"]["n"] == 2
    assert z["matched"]["mae_delta_pp"] == -1
