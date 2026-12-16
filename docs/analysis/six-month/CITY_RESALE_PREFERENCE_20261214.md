# 储蓄和投资意愿多覆盖 18 个月，新增改涨全部误报

2026-12-14 · [回放约定](CITY_RESALE_PREFERENCE_PROTOCOL_20261214.md) · [计算](../../../scripts/analysis/city_resale_preference.py) · [入口](../../../scripts/analysis/run_city_resale_preference.py)

重新核了[央行 49 期储户问卷](CITY_EXPECTATIONS_20261213.md)中连续发布的 147 个比例。可比调查从
[原购房项](CITY_RESALE_INTENT_20261214.md)的 33 份增加到 40 份，起点月从 94 增至 112。
**增加资料没有增加有效预警。** 两日程各多 936 个城月，其中 624 个来自 2017 年问法切换，
只有 312 个来自 2025-08、09、11、12 和 2026-02、03。[本次所见央行目录](https://www.pbc.gov.cn/diaochatongjisi/116219/116227/index.html)
最新核到 2025Q4，不能假设缺报月份有上一期的信号。

- 新增月份中满足名单、D 报跌、三月价格明确下跌的初判 156 行、更新 164 行，含 28 / 29 次漏涨，
  没有一次同时满足储蓄意愿同比下降、投资意愿上升、净看涨改善。2025Q3 三者分别 −1.7、+6.9、−1.1 个百分点；
  2025Q4 为 +1.5、+1.0、−8.5。不能把意愿当真实资金流。
- 与[原补涨 R](CITY_RESALE_RECOVERY_20261214.md)相比，B 新增动作初判 8 次、更新 10 次全错，
  全是 2021Q2 问卷，且不在上面的新增月份。旧信号重叠部分初判净 +1、更新 −4。
  52 城相对 D 为 6,593 → 6,586、6,749 → 6,735，MAE 由 2.10140 / 2.01161
  升至 2.10207 / 2.01311 个百分点；同城隔半年净 −4 / −7。改用消费净 −10 / −21。
- 四城没有改判，仍 557 / 575，外十二净 −4 / −6；简化 52 城 0 / −6，另 16 城 +2 / −3。
  B 与 R 取并集为 6,609 / 6,753，仍不及 R 的 6,617 / 6,763。保持覆盖，保留修订 N。

[提取器](../../../scripts/analysis/city_resale_preference_source.py)按字段名处理表述顺序变化，
2014Q3 和 2015Q1 采用固定指纹的第 2 页目读，储蓄 / 投资 / 消费为 46 / 36 / 18 和 45.6 / 35.9 / 18.5。
其余 PyMuPDF 与 pypdf 逐值核对，存在一份 PDF 图层告警但读数一致。原附件 12 月 13 日取得，14 日重新提取。
使用 `-m scripts.analysis.city_resale_preference_source --cache <缓存> --output <新路径>`，重提按数值而非提取时间核对。
`city-resale-preference-source-20261214-v1.json` SHA-256 `58b1885e6a60969dd0a785370aecaf50e4d480e129433fafb72fa4dae5c96b6d`。
另从原问卷比例、公开日及月价独立核对逐次改判、各臂各组、半年间隔、删单季和区块，核 196 项输入、409 项代码。

仅按历史公开日模拟，非前瞻核验。冻结留出及已发预测不动，实际取得时钟的前瞻准确率为 null。
复算需保留父回执、原始输入与代码版本，指定未占用的新路径。

```powershell
venv/Scripts/python -B -X utf8 -m scripts.analysis.run_city_resale_preference --output artifacts/analysis/city-resale-preference-20261214-repeat.json
```

回执 city-resale-preference-20261214-v1.json SHA-256：`22e2f00cd9b08dea6acf28b01e09e477767fd0c7f273c256fc2d0e2df70abd10`。
