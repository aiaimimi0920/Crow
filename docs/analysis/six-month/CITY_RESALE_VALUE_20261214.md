# 新增 152 期销售额：只等本城出现反向月，漏掉了绝大多数机会

2026-12-14 · [回放约定](CITY_RESALE_VALUE_PROTOCOL_20261214.md) · [计算](../../../scripts/analysis/city_resale_value.py) · [入口](../../../scripts/analysis/run_city_resale_value.py)

[上轮](CITY_RESALE_LAYERS_20261214.md)52 城首次更新有 1,067 次错判从 U 至 N 都没有改向。
如果同时要求最新本城环比已反对 N，全期只有 **47 行**能进筛选，其中仅 26 次原判错误。
在简化市场，这个条件与原模型结构冲突：本城末月非零时 U 已跟随它，U 和 N 一致便不会有反向月。
所以双迁移零动作是结构限制，不是稳健。下一步应在本城尚未转向时测增量。

## 新数据和时钟

- [提取入口](../../../scripts/analysis/run_city_resale_value_source.py)对照库存回执同一批原件及 SHA，
  2013-02 至 2026-10，无单独一月。104 份统计局中文、33 份英文、15 份政府转载。
  商品房及其中住宅销售额各 152 个年内累计同比。独立用 lxml 验 138 份表、14 份正文，
  304 值一致。[2013-03](https://www.stats.gov.cn/sj/zxfb/202302/t20230203_1898283.html)
  仍无按揭，不填零；[2021-02](https://www.stats.gov.cn/sj/zxfb/202302/t20230203_1901027.html)
  正文用倍数，主值取表格精度。加工时点 2026-12-14 03:18:08 +08:00。
- 仅用出判前一日及以前公开、统计月不早于 t−2 的最新一期。同一报告中，按揭、定金及预收款
  增速与全部商品房销售额增速对比；住宅销售额增速与住宅销售面积增速对比。均须同向超出
  0.1 个百分点。不是购房按揭比例，也不是同质住宅成交价格，更不能替代二手住宅真值。
- 数据回执 city-resale-value-source-20261214-v1.json SHA-256：`7e39fe7e658edf842cf5d7b328479d96bb55c69b6ffb548c6e3b8ae6249567a3`。
  重提需给原件目录和新回执名，重提时间会变化，后续使用前须另核版本，不能覆盖旧件。

```powershell
venv/Scripts/python -B -X utf8 -m scripts.analysis.run_city_resale_value_source --cache $cache --output artifacts/analysis/city-resale-value-source-20261214-repeat.json
```

## 两次触发用了哪份月报

- [2015-02](https://www.stats.gov.cn/english/PressRelease/201503/t20150311_692843.html)，
  03-11 公开。总销售额 −15.8%，住宅金额 −16.7%、面积 −17.8%，定金 −10.3%、按揭 +2.1%。
  2015-03 更新与 04 初判各改对一次，使用同一份月报，不能相加。
- [2021-12](https://www.stats.gov.cn/sj/zxfb/202302/t20230203_1901340.html)，
  2022-01-17 公开。总销售额 +4.8%，住宅金额 +5.3%、面积 +1.1%，定金 +11.1%、按揭 +8.0%。
  2022-02 更新误改一次。全期 52 城初判净 +1，更新持平，更新 MAE 略升；排除 2015 和 2023
  后净 0 / −1。外十二净 0 / −1，四城无动作。未通过，不替换 N。
- 双时钟全期和近期命中、覆盖、MAE、区块、条件分组及去指定年独立复核。141 项输入、
  299 项代码摘要核对通过。

仅按历史公开日模拟，非前瞻核验。冻结留出及已发预测不动，实际取得时钟的前瞻准确率为 null。
复算需保留父回执、原始输入与代码版本，指定未占用的新路径。

```powershell
venv/Scripts/python -B -X utf8 -m scripts.analysis.run_city_resale_value --output artifacts/analysis/city-resale-value-20261214-repeat.json
```

回执 city-resale-value-20261214-v1.json SHA-256：`663beee42e270270c3cba72b4e6140f4668788b02412f81f3d2aad373abdf724`。
