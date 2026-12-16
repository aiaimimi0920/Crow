# 住户长短贷款都少增时，主组少错十次，四城反而多错一次

2026-12-14 · [约定](CITY_RESALE_TERMSPLIT_PROTOCOL_20261214.md) · [取数](../../../scripts/analysis/run_city_resale_termsplit_source.py) · [实现](../../../scripts/analysis/city_resale_termsplit.py) · [入口](../../../scripts/analysis/run_city_resale_termsplit.py)

从已有央行官网 2012-01…2026-10 的 178 份原报补取全国人民币住户短期贷款净增 180 个值
（当月 98、年内累计 82），逐项核对中长期与住户总额。[2022-04](https://www.pbc.gov.cn/diaochatongjisi/116219/116225/356bd109230b48ae9013b790520a3425/index.html)
按用途而非期限，保留缺失。短期也含经营贷款，不是纯消费；中长期也不等于按揭。
156 个共同起点按公开日初判 / 更新有 125 / 124 个月能比较近三个月和去年同期。按实际取得日两者均为零。

只在更新 A 从跌改涨且长短都同比少增时撤回。主 52 城 194 次改涨，63 次跨口径、1 次缺资料。
可计算的 130 次中，长短都少增时 21/32 最终跌；中长期少增而短期多增时仅 1/12 跌，
另 16 城分别为 5/6、1/7。主组只看中长期净 +1，只看短期净 +15，后者在外十二净 −3。

|范围|相对 A 救 / 误|净增|近 70 月|去最好报告|去三年|MAE 变化（百分点）|
|---|---:|---:|---:|---:|---:|---:|
|主 52|21 / 11|+10|+7|+6|+2|−0.001152|
|四城|1 / 2|−1|−2|−2|−1|+0.004281|
|外十二|4 / 5|−1|0|−2|−2|−0.000618|
|简化同城|41 / 27|+14|+18|+5|+14|−0.001009|
|另 16|5 / 1|+4|+5|−1|+4|−0.000946|

四城更新从 575 降至 574 / 700，三次都在北京：2018-06 纠错，但 2022-02、07 错撤。
主组 12 / 24 月区块命中差区间下限均约 +0.012 个百分点，幅度差区间跨零；另 16 城全部纠错来自同一份月报。
覆盖不变，不替换修订 N。仅公开日回放，不代表前瞻，未动冻结留出或已发预测。

独立用 lxml 按原文核对 178 份、倒推累计差分系数、枚举舍入边界并核对五组两期两时钟各臂命中、覆盖、幅度与去最佳报告。
292 项输入、590 项代码一致。提取时间 2026-12-14 16:12:52 +08:00。

```powershell
venv/Scripts/python -B -X utf8 -m scripts.analysis.run_city_resale_termsplit_source --cache $pbc --output artifacts/analysis/city-resale-termsplit-source-repeat.json
venv/Scripts/python -B -X utf8 -m scripts.analysis.run_city_resale_termsplit --output artifacts/analysis/city-resale-termsplit-repeat.json
```

取数 city-resale-termsplit-source-20261214-v1.json SHA-256：`e4b4c8eafec930db3f06cd6975fbb9d213da6b5434e54a919ca4067cac1f666c`。
回执 city-resale-termsplit-20261214-v1.json SHA-256：`ff64e7076b6013f65fc590c7efa7a11d560061332ce1bf20ad198f702690af25`。
