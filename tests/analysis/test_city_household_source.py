import pytest

from scripts.analysis.city_household_source import extract


def report(year: int, block: str) -> str:
    return (
        f"{year}年第一季度城镇储户问卷调查报告 收入信心指数为５０％，就业预期指数为46.8%。"
        f"未来三个月准备增加支出的项目时，居民选择{block}。未来3个月内准备出手购买住房的居民占比为25%。"
    )


def test_only_spending_question_and_exact_survey_period_count():
    text = report(2017, "比例由高到低排序为：旅游(28%)、购房（22.9%）")
    assert extract(text, "2017Q1") == {"purchase": 229, "income": 500, "jobs": 468}
    with pytest.raises(ValueError, match="period"):
        extract(text, "2017Q2")
    with pytest.raises(ValueError, match="ambiguous"):
        extract(text.replace("购房", "购房(23%)、购房"), "2017Q1")


def test_shortened_list_is_missing_not_zero():
    text = report(
        2025,
        "的前五位依次为：教育(30%)、医疗(28%)、旅游(25%)、娱乐(24%)、大额商品(21.5%)",
    )
    assert extract(text, "2025Q1")["purchase"] is None
    with pytest.raises(ValueError, match="top-five"):
        extract(text.replace("旅游", "购房"), "2025Q1")
    with pytest.raises(ValueError, match="ambiguous"):
        extract(text.replace("46.8%", "101%"), "2025Q1")
