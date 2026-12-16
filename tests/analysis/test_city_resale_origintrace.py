import pytest

from scripts.analysis.city_resale_origintrace import clean, stages, trace


def test_bridge_veto_does_not_change_sign():
    assert stages(1, 1, "veto", False, None, False)["X"] == 1
    assert stages(1, 1, "wave", False, None, False)["X"] == -1
    with pytest.raises(ValueError):
        stages(1, 1, "unseen", False, None, False)


def test_return_to_agreement_then_split_is_not_the_first_split():
    new = dict.fromkeys("NUXZBLJA", 1)
    old = dict(new, U=-1, Z=-1, B=-1, L=-1, J=-1, A=-1)
    z = trace(old, new)
    assert (z["first"], z["last"], z["actions"]) == ("U", "Z", "PBC")
    assert trace(dict(old, N=-1), new) is None
    assert trace(dict(old, A=1), new) is None
    assert trace(dict(old, A=1), dict(new, A=-1))["actions"] == "BC"


def test_whole_discovery_year_includes_target_spill():
    assert clean("2017-07-12") and clean("2019-06-12")
    assert not clean("2017-08-12") and not clean("2019-05-12")
