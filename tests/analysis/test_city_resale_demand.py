from scripts.analysis.city_resale_demand import FIELDS, calls, confirm, monthly


def row(*values):
    return dict(zip(FIELDS, values, strict=True))


def test_half_steps_must_not_overlap_and_missing_is_not_zero():
    assert confirm(row(3, 3, 2, 1)) == {"B": 0, "L": 0, "F": 1, "C": 1}
    assert confirm(row(-4, -2, -3, 0)) == {"B": -1, "L": -1, "F": -1, "C": -1}
    assert confirm(row(None, 3, 4, 0)) == {"B": 0, "L": 1, "F": 0, "C": 0}
    assert confirm(row(3, 4, 5, None)) == {"B": 0, "L": 0, "F": 0, "C": 1}
    assert not any(confirm(None).values())


def test_no_same_day_or_stale_vote_and_no_backfill():
    w = {
        "origin": "2023-05-12",
        "issued_on": "2023-05-12",
        "reference_month": "2023-03",
    }
    path = {"alerts": {"B": 1, "C": 1}}
    latest = {
        **row(None, 3, 3, 0),
        "public_by_day": "2023-05-12",
        "observation_month": "2023-04",
        "input_available_at": "2026-12-13",
        "source_url": "test",
    }
    old = {
        **latest,
        **row(3, 3, 3, 0),
        "public_by_day": "2023-04-10",
        "observation_month": "2023-03",
    }
    assert monthly(w, path, [old, latest])["votes"]["B"] == 1
    assert (
        monthly(w, path, [old, {**latest, "public_by_day": "2023-05-11"}])["votes"]["B"]
        == 0
    )
    assert monthly(w, path, [{**old, "observation_month": "2023-02"}])["source"] is None


def test_veto_does_not_create_new_turns():
    info = {"votes": confirm(row(2, 2, 2, 0)), "turn": 1, "standing": 1}
    assert calls(-2, -1, -1, info) == {
        "N": -2,
        "B": 1,
        "D": 1,
        "L": 1,
        "F": 1,
        "C": 1,
        "V": -2,
        "A": 1,
    }
    assert set(calls(-2, 1, 1, info).values()) == {-2}
    assert set(calls(0, 0, 1, info).values()) == {0}
    p = calls(-2, -1, 1, {**info, "turn": 0})
    assert p.pop("A") == 1 and set(p.values()) == {-2}
