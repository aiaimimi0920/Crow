import pytest

from scripts.analysis.city_resale_fundtext import decision, paragraphs


def test_footer_damage_is_not_a_charset_signal():
    head = b'<meta charset="UTF-8"><div class="left_zw"><p>'
    tail = b"</p></div>"
    bad = bytes([255])
    assert paragraphs(head + "北京 放款".encode() + tail + b"<!--" + bad + b"-->") == [
        "北京放款"
    ]
    with pytest.raises(ValueError, match="corrupt"):
        paragraphs(head + bad + tail)
    with pytest.raises(ValueError, match="UTF-8"):
        paragraphs(head.replace(b"UTF-8", b"GBK") + tail)
    with pytest.raises(ValueError, match="ambiguous"):
        paragraphs((head + tail) * 2)


def test_separate_price_and_spread():
    r = {"spread": 3, "housing": 0}
    assert decision(1, -1, -1, r) == "PBC"
    assert decision(1, -1, 0, r) == "B"
    assert decision(1, 0, -1, r) == ""
    assert decision(0, 0, 0, r) == ""
    assert decision(-1, 1, 1, {"housing": -2, "spread": None}) == "PBD"
