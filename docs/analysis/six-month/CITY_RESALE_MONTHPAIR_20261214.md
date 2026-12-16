# 同月成交和价格都强于新房：仍不能据此改报上涨

2026-12-14 · [回放约定](CITY_RESALE_MONTHPAIR_PROTOCOL_20261214.md) · [计算](../../../scripts/analysis/city_resale_monthpair.py) · [入口](../../../scripts/analysis/run_city_resale_monthpair.py)

## 新增同月原表

按[中银 52 份月报](CITY_RESALE_MONTHLY_SOURCES_20261214.json)的 PDF SHA 逐件读回。
[提取器](../../../scripts/analysis/run_city_resale_monthpair_source.py)在第 4–11 页识别到 41 份符合表头的新房月表，
11 份未核得同一格式，不以年表补。20 城 633 行，2 行数值不全，631 行面积、环比和同比同时通过
PyMuPDF 坐标提取与 pypdf 文字核对；另按城市名和数值正则独立重取也逐行一致。
例如 [2024 年 12 月第 8、10 页](https://pdf.dfcfw.com/pdf/H3_AP202501271642591900_1.pdf)
北京新房 64 万平、环比 +7%、同比 −6%，二手房 202 万平、+21%、+73%。两者不等于纯住宅网签套数。

- 12 份新房表缺创建时间不使用。29 份经时钟和字段筛选保留 442 个新房城月，
  与[二手月表](CITY_RESALE_MONTHLY_20261214.md)同版同商且在 t 月 12 日前已公开的 t−2 配对 186 个。
  两次出判复用这些信息。以两种面积环比、同比和官方两种价格环比各自末位半格为边界，
  不把二手相对新房更强当作个体议价或购房动机证据。

## 增量结果

主 52 城 115 次可比，19 次实涨。A 初判仍判跌 107 次，漏涨 11 次；更新判跌 108 次，漏涨 13 次。
二手面积环比同比都增长且都胜过新房的 20 行里，只有 2 行半年实涨。按相对价格分：

|价格环比相对新房|实涨 / 全部|A 判跌中改对 / 改错（两时钟相同）|
|---|---:|---:|
|更强|0 / 7|0 / 7|
|无法分开|1 / 7|0 / 6|
|更弱|1 / 6|1 / 5|

B 只取更强，深圳 4、北京 2、韶关 1 次都改错。6 个触发月里从同月放量候选按相同数量盲选也恰好净 −7。
同城至少隔半年再取 5 次都错。四城初判 565 → 563、更新 575 → 573 / 700，外十二各净 −4。
主 52 城 MAE 增加 0.001501 / 0.001500 个百分点，方向覆盖不变；只取二手月价本身上涨各净 −4。
另 16 城 71 次可比，7 次实涨，B 改错杭州 2、南京 1 次。**不采用。**
独立重算公开日、两张表、各臂、方向覆盖、误差、逐月盲选和区块，270 项输入和 551 项代码摘要核对一致。

原表提取时钟 2026-12-14T12:18:52.997712+08:00，回执 city-resale-monthpair-source-20261214-v1.json SHA-256：
`ed28d9d95266cc3b95f6b2c7abb4bfa351707c3ab3170d899edf8dba409a65b7`。以编号.pdf 命名的原件目录为 `$cache`，安装 PyMuPDF 和 pypdf 后可重取；新时间不得替换旧回执。

```powershell
venv/Scripts/python -B -X utf8 -m scripts.analysis.run_city_resale_monthpair_source --cache $cache --output artifacts/analysis/city-resale-monthpair-source-20261214-repeat.json
```

仅按历史公开日模拟，非前瞻核验。冻结留出及已发预测不动，实际取得时钟的前瞻准确率为 null。
复算需保留父回执、原始输入与代码版本，指定未占用的新路径。

```powershell
venv/Scripts/python -B -X utf8 -m scripts.analysis.run_city_resale_monthpair --output artifacts/analysis/city-resale-monthpair-20261214-repeat.json
```

回执 city-resale-monthpair-20261214-v1.json SHA-256：`3977589fa70bc064e30b2b25794e10de353367a31d067aff8efa3f8fd9e9f65a`。
