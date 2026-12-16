# 定金和按揭仍高于去年，不代表市场还会涨

2026-12-14 · [约定](CITY_RESALE_FUNDDIFF_PROTOCOL_20261214.md) · [取数](../../../scripts/analysis/run_city_resale_funddiff_source.py) · [计算](../../../scripts/analysis/city_resale_funddiff.py)

从已有 152 份房地产开发月报复核出 151 组定金及预收款、个人按揭贷款累计金额，共 302 个数。
2013-03 缺两项，未补。比较同年相邻累计之差与上年同期之差，分别用上年原报及当年累计同比反推基数。
两个基数均可能受修订影响，尤其注意 [2023 年 3→4 月口径变化](CITY_FUNDS_MOMENTUM_20261213.md)；
这里研究发布值的变化，不把差值当可比月度流量或二手房交易。

- 156 个月中初判满足四份月报公开日及数值要求的 118 月，两项、两种基数一致向上 47 月、向下 45 月，
  其余 26 月无共识。更新可用仅 55 月，27 / 14 / 14。两种基数都给出明确合票时没有相反方向。
- 若本城 A 刚翻向，资金仍支持旧方向就暂缓。主 52 初判救 36 误 86，更新救 13 误 26。
  数量必错由 1144 / 1060 升到 1232 / 1091，MAE 增加 0.00462 / 0.00056 个百分点。
  相比 A 仅用原报净 −53 / −14，仅用隐含 −50 / −13，只看累计同比变速 −13 / +3。
- 四城 565 → 558、575 → 574 / 700，外十二 −5 / −4，简化同城 −33 / −31，另 16 城 −10 / −8。
  覆盖不变，**不替换修订 N**。不能因四城仍略胜 N 就忽略相对研究对照 A 的退步。

## 最大的一次损失

2021-07 初判以 [4 月](https://www.stats.gov.cn/sj/zxfb/202302/t20230203_1901101.html)和
[5 月](https://www.stats.gov.cn/sj/zxfb/202302/t20230203_1901128.html)表计算的两项差额为
7376、2662 亿元，仍高于上年的 5489、2553；但两项累计同比已分别从 74.1%、41.3% 放缓到 62.9%、32.0%。
这次暂缓改了 48 城，救 6 误 42，独占净损失 36 次。即便事后删掉该月仍净 −14。
下一步检验**边际同比是否放缓**，而不是同比是否还在增长。

独立使用 lxml 重读表格与转载，核对 302 个金额；枚举金额、增长率舍入角点，逐月核对信号和两时点五组
各臂全期及近期命中、幅度、覆盖和动作月，核对 278 份输入及 565 项代码。仅历史公开日模拟，
实际提取时间 2026-12-14 15:07:42 +08:00，前瞻准确率 null，不动冻结留出或已发预测。

```powershell
venv/Scripts/python -B -X utf8 -m scripts.analysis.run_city_resale_funddiff_source --cache $cache --output artifacts/analysis/city-resale-funddiff-source-repeat.json
venv/Scripts/python -B -X utf8 -m scripts.analysis.run_city_resale_funddiff --output artifacts/analysis/city-resale-funddiff-repeat.json
```

正式取数 city-resale-funddiff-source-20261214-v2.json SHA-256：`7252fd07a95a56565969e6aca70c539228e77197f25228ab4818a8c8b101c2ef`。
重新取数时间不同，不覆盖正式输入。回执 city-resale-funddiff-20261214-v1.json SHA-256：`2752ca171b77a9716c69a434686f20f65e4e717bd7a1ecd665e309bdd0354b68`。
