# 其他城市出现分化，不足以把本城减速判成下跌

2026-12-15 · [约定](CITY_RESALE_SPLITWAVE_PROTOCOL_20261215.md) · [规则](../../../scripts/analysis/city_resale_splitwave.py) · [入口](../../../scripts/analysis/run_city_resale_splitwave.py)

从最近三期出现过[完整分化](CITY_RESALE_SPLITCYCLE_20261215.md)的城市中排除本城。
至少两城且超过此前 12 个窗口最高数时，把 L 看涨、二手同比正且季度与同比减速者改跌。
同版同起点，初判 / 更新，仍为公开日回放。

|相对 L|救回|误改|本城也分化的净增|仅他城分化的净增|MAE 增量，百分点|
|---|---:|---:|---:|---:|---:|
|四城|4 / 4|10 / 9|−1 / −2|−5 / −3|+0.01455 / +0.01262|
|主 52|19 / 23|49 / 53|−4 / −3|−26 / −27|+0.00536 / +0.00564|
|外十二|6 / 9|12 / 13|+2 / +5|−8 / −9|+0.00469 / +0.00509|
|简化同城|37 / 36|55 / 52|+2 / 0|−20 / −16|+0.00289 / +0.00344|
|另 16|2 / 2|8 / 8|−5 / −5|−1 / −1|+0.00391 / +0.00417|

主组只有 2016、2018、2019 年触发，去 2019 后仍少对 22 / 24 次。末 70 期主组没有改判，
不能解释为近期已恢复。放宽到只要求两城时主组少对 98 / 107 次。不采用，保留修订 N。
运行 `python -m scripts.analysis.run_city_resale_splitwave --output artifacts/analysis/city-resale-splitwave-20261215-repeat.json`，
复跑换名。原回执 SHA-256 `cbf0019d0c4aca3f4168a3313bedc5ee1e18db031b9d70adf1b4d079f12bbb6a`。
补类型注解后的 `city-resale-splitwave-20261215-v2.json` 与 v1 逐项对照，除代码与输入指纹链外相同。
v2 SHA-256 `36db0fbe932f5d65d04e9188c0eea25052912cfb1f23cc318f92bdea7d0d2e77`。
