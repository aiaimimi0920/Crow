# 存贷款增速差过滤了大量利率误报，也漏掉了全部市场反转

2026-12-14 · [回放约定](CITY_RESALE_CREDITSPREAD_PROTOCOL_20261214.md) · [取数](../../../scripts/analysis/run_city_resale_creditspread_source.py) · [实现](../../../scripts/analysis/city_resale_creditspread.py) · [入口](../../../scripts/analysis/run_city_resale_creditspread.py)

逐份复核 178 份央行报告（2012-01…2026-10），提取 356 个人民币余额和 356 个所附同比增速。
[2022-10](https://www.pbc.gov.cn/diaochatongjisi/116219/116225/e15a1be918ed495488bf16af0fb7214f/index.html)标题重复同比；
自 [2025-09](https://www.pbc.gov.cn/diaochatongjisi/116219/116225/dded7449c74144a19171f582bec9ed36/index.html)起存款排在贷款之前，
另有社融口径。例如 [2026-10](https://www.pbc.gov.cn/diaochatongjisi/116219/116225/2026111317040354319/index.html)
对实体经济发放的人民币贷款为 279.31 万亿元、同比 4.6%，本研究取本外币余额下的人民币项 283.33 万亿元、4.7%。
此例仅说明口径，晚于评分期。12 个贷款同比、11 个存款同比按整数披露，按半个百分点计舍入不确定性。

分别比较前后三个月同比均值。贷款增速上行且贷款减存款的增速差扩大，再有拆借、回购利率同比双降才看涨；
看跌相反。不同于[上轮](CITY_RESALE_DOWNSPLIT_20261214.md)，不再看市场房价加速度。本城二手环比仍须已反向。
两版 156 月中贷款与差值同向 43 / 42 次，方向不同 40 / 37 次，至少一项不确定 63 / 67 次，
跨 2015 或 2023 口径断点均 10 次。

**主组相对 A 的市场预警各 4 次，全错，全部是改跌。** 仅按利率会净少对 233 / 222 个城月。
信贷条件去掉了全部 218 / 227 次改涨（原净 −168 / −167），另去掉 137 / 152 次改跌（原净 −53 / −42），
剩下的改判仍不及 A。即便在 2019-11 选对部分城市（净 +5 / +3），当时市场多数依然上涨。

|相对 A|初判救 / 误|更新救 / 误|MAE 变化，百分点（初 / 更）|同城价格月首发 次 / 净|同城报告首发 次 / 净|
|---|---:|---:|---:|---:|---:|
|主 52|11 / 23|11 / 24|+0.000704 / +0.000905|56 / −12|45 / −11|
|四城|1 / 1|0 / 1|+0.001279 / +0.001599|3 / −1|2 / 0|
|外十二|3 / 9|1 / 7|+0.000119 / +0.000723|16 / −8|12 / −6|
|简化同城|20 / 19|3 / 10|−0.000703 / −0.000036|43 / +1|40 / +2|
|另 16|1 / 5|1 / 8|−0.000139 / +0.000192|10 / −8|9 / −7|

四城初判 565 → 565、更新 575 → 574 / 700，方向覆盖不变。最近 70 个月主组双重条件只出现 4 / 5 次，
全与 A 一致看跌，没有提供新方向。2021-05、06 更新时贷款同比增速变慢，贷款减存款的增速差却扩大，
即存款增速放慢更多。由此不能把增速差变大一律当作贷款走强。

独立从原报复核 712 个数值、利率及舍入、双日程五组两期得分、市场和同月指标、155 共同价格月两种首发去重；
302 项输入和 607 项代码一致。真实取得日下历史可用次数为零。未动冻结留出、已发预测或修订 N。

复算需保留锁定的源回执；重新提取的时刻不同，不能代替原回执。

```powershell
venv/Scripts/python -B -X utf8 -m scripts.analysis.run_city_resale_creditspread_source --cache <央行原报目录> --output artifacts/analysis/city-resale-creditspread-source-repeat.json
venv/Scripts/python -B -X utf8 -m scripts.analysis.run_city_resale_creditspread --output artifacts/analysis/city-resale-creditspread-repeat.json
```

- city-resale-creditspread-source-20261214-v1.json：`935ef3ef9ac817ce913b120392ac46272ff1ea9ca9e9163d6bb0994ea0940bc4`
- city-resale-creditspread-20261214-v1.json：`06ff7b82adf7457967a5d51f1c8bab99efe8b29a315774abe9bcea0a6d9eaaed`。
