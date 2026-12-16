"""Prior confirmations cannot be undone by the next adverse print."""

from scripts.analysis.city_resale_alarmexit import exit_flags, first_print


def test_first_look_through_current_month():
    assert exit_flags([995, 1005], -1) == "B"
    assert exit_flags([1005, 995], -1) == ""
    assert exit_flags([1000, 995], 1) == "PB"
    assert exit_flags([1000], -1) == "PBD"
    assert exit_flags([1005], -1) == "PBCD"
    assert exit_flags([1005], 1) == "D"


def test_first_action_for_same_publication_is_the_earlier_revision():
    def stage(issued, net):
        r = {
            "issued": issued,
            "city": "北京",
            "actions": "P",
            "path": [1000],
            "start": "2023-08",
            "end": "2023-08",
            "delta": 0,
            "net": net,
        }
        return {"signal": {"primary": {}}, "audit": {"primary": {"ledger": [r]}}}

    z = first_print(
        {"initial": stage("2023-10-12", -1), "revision": stage("2023-09-15", 1)}
    )["primary"]
    assert (
        z["first"]["net"] == 1
        and z["first"]["drop_start"] == 0
        and z["repeat"]["net"] == -1
    )
