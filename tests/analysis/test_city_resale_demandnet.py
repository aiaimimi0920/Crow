from scripts.analysis.city_resale_demandnet import concordance, features, select


def row(k, est, reported, prior):
    return {
        "origin": "t",
        "city": k,
        "est": est,
        "reported": reported,
        "prior": prior,
        "cap": -1,
        "actions": "PBCD",
    }


def test_shared_denominator_cancels():
    a = row("a", 110, 140, 100)
    b = row("b", 109, 90, 100)
    orig = features(a)
    active = select([b, a])
    assert a["actions"] == "PBD" and b["actions"] == "C"
    a["reported"] = 80
    assert features(a)["P"] == orig["B"] * orig["C"]
    assert select([b, a]) == active
    assert a["actions"] == "PCD" and b["actions"] == "B"


def test_missing_prior_or_singleton_never_triggers():
    rows = [row("a", 120, 100, 100), row("b", 120, 100, None)]
    assert not select(rows)
    assert all(not r["actions"] for r in rows)


def test_ties_same_sign_and_exact_equal_targets():
    a, b, c = [row(k, 120, 100, 105) for k in "abc"]
    active = select([b, c, a])
    assert a["actions"] == "PBCD" and not b["actions"] and not c["actions"]
    a.update(y=1, net=1)
    b.update(y=-1, net=-1)
    c.update(y=-1, net=-1)
    assert concordance(active)["t"]["P"] == [2, 4, 2, 4]
    c.update(y=-2)
    assert concordance(active)["t"]["P"] == [3, 6, 2, 4]
