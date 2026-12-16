import pytest

from scripts.analysis.city_shenzhen_cashflow import amounts

TEXT = "上半年人民币存款增加456.00亿元。其中，住户存款减少10.02亿元，上半年人民币贷款增加43.57亿元。分部门看，住户部门贷款增加2.00亿元，其中，短期贷款减少3.01亿元，中长期贷款增加5.00亿元"


def test_signed_and_rounded() -> None:
    assert amounts(TEXT, "2025-06") == {
        "state": "usable",
        "saving": -1002,
        "total": 200,
        "short": -301,
        "loan": 500,
    }
    assert amounts(TEXT.replace("3.01", "3.02"), "2025-06")["state"] == "unreconciled"


def test_monthly_is_not_ytd() -> None:
    monthly = (
        TEXT.replace("上半年", "当月")
        .replace("人民币存款", "人民币存款比上月")
        .replace("人民币贷款", "人民币贷款比上月")
    )
    assert amounts(monthly, "2023-05")["state"] == "monthly"
    with pytest.raises(ValueError, match="period"):
        amounts(monthly, "2025-06")


def test_duplicate_household_rejected() -> None:
    with pytest.raises(ValueError, match="ambiguous"):
        amounts(TEXT + "其中，住户存款减少1.00亿元", "2025-06")
