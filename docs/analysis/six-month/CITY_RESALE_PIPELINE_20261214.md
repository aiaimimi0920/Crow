# 新开工、施工和竣工：销售跑赢供应，不等于价格要上涨

2026-12-14 · [回放约定](CITY_RESALE_PIPELINE_PROTOCOL_20261214.md) · [计算](../../../scripts/analysis/city_resale_pipeline.py) · [入口](../../../scripts/analysis/run_city_resale_pipeline.py)

**不采用。** 从[已有 152 份月报](CITY_RESALE_VALUE_20261214.md)补取三种住宅面积和累计同比，共 912 个数。独立 lxml 对表格 138 份、政府转载正文 14 份，456 组数值全部一致。原表已锁定，实际提取在 2026-12-14。施工面积包括跨期项目，不能用三项相加减销售计算库存。

**主要问题不是几个异常城市，而是信号不对称。** 156 个月中销售面积同比同时跑赢三项超过 0.1 个百分点，初判 45 期、更新 48 期；同时跑输三项都只有 1 期。只要销售降得更慢，就可能被误当成需求反弹。

- [2025 年 3 月表](https://www.stats.gov.cn/sj/zxfb/202504/t20250416_1959323.html)住宅销售面积同比 −2.0%，新开工 −23.9%、施工 −9.9%、竣工 −14.7%。初判 2025-05 即使要求本城和过半外组城市的二手环比较三个月前改善，仍把 20 个正确的报跌改错。更新 2025-04 使用[2 月表](https://www.stats.gov.cn/sj/zxfb/202503/t20250317_1959016.html)及相同 3 月价格，仍是这 20 城。
- [2015 年 6 月表](https://www.stats.gov.cn/english/PressRelease/201507/t20150715_1215560.html)销售 +4.5% 确实增长，供应三项 −17.3%、+1.7%、−16.5%。同一张价格表的 7 个改判仍净 −5。加“销售正增长”不是充分条件。
- 唯一三项全输的[2019 年 12 月表](https://www.stats.gov.cn/sj/zxfb/202302/t20230203_1900597.html)对应 2020-02，初判改跌 17 次，救 5 误 12，更新无改判。两日程各 33 次改涨仅救 1 次，城市与价格观察月完全重合。

|相对换月 D|初判净命中|更新净命中|近 70 月 初 / 更|MAE 变化（百分点） 初 / 更|
|---|---:|---:|---:|---:|
|四城|−2|−1|−1 / −1|+0.00123 / +0.00107|
|外十二|−10|−8|−5 / −5|+0.00728 / +0.00270|
|52 城|−38|−31|−21 / −21|+0.00650 / +0.00339|
|简化 52 城|−25|−20|−20 / −20|+0.00571 / +0.00267|
|另 16 城|−6|−6|0 / 0|+0.00136 / +0.00128|

方向覆盖不变。四城损失均为温州。52 城同城隔半年净 −36 / −29，12 月区块命中差区间 [−0.999,−0.086] / [−0.925,−0.025] 个百分点。只看供应票更差（−681 / −692）。独立重算两日程所有臂、选版、半年间隔、相位、去两年及对 N 的区块。204 项输入和 424 项代码摘要核对。

[取数入口](../../../scripts/analysis/run_city_resale_pipeline_source.py)：`python -m scripts.analysis.run_city_resale_pipeline_source --cache <月报目录> --output artifacts/analysis/city-resale-pipeline-source-repeat.json`。重复提取时间不同，正式取数回执 city-resale-pipeline-source-20261214-v1.json SHA-256 `fe15b2b06c6f937db896609351a1da081d19b718c71996c7776a314515e63e49`。

仅按历史公开日模拟，非前瞻核验。冻结留出及已发预测不动，实际取得时钟的前瞻准确率为 null。
复算需保留父回执、原始输入与代码版本，指定未占用的新路径。

```powershell
venv/Scripts/python -B -X utf8 -m scripts.analysis.run_city_resale_pipeline --output artifacts/analysis/city-resale-pipeline-20261214-repeat.json
```

回执 city-resale-pipeline-20261214-v1.json SHA-256：`78390d51c698fd64e277534f5ce76525b24c8a50a3175950501fda6124536d1c`。
