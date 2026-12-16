# 江苏、福建和河北：连续警报没能在新九城复现

2026-12-15 · [协议](CITY_RESALE_CASHGEO_PROTOCOL_20261215.md) · [405 份清单](CITY_RESALE_CASHGEO_SOURCES_20261215.csv) · [提取](../../../scripts/analysis/city_resale_cashgeo_source.py) · [计算](../../../scripts/analysis/city_resale_cashgeo.py) · [回放](../../../scripts/analysis/run_city_resale_cashgeo.py)

按目录连续性、链接与表式选择三个新省份，在计分前锁定。照搬 [CASHSHIFT](CITY_RESALE_CASHSHIFT_20261215.md)，
只把本地价与本省同日可见的预警配对。不是将[湖北信号直接套用外省](CITY_RESALE_CASHPLACE_20261215.md)。
**新增动作两版均为零，不能视为复现。** 失去本地减速限制会改错 4 / 7 次，失去连续两份要求会改错 1 / 0 次。

|初判 / 更新，156 期|连续 17 月可算起点|其中 J、月价与年价都涨的城次|两份警报起点|警报且三涨城次|再经本地减速|
|---|---:|---:|---:|---:|---:|
|江苏：徐州、扬州、无锡、南京|38 / 38|68 / 64|1 / 1|0 / 0|0 / 0|
|福建：福州、厦门|67 / 70|37 / 36|3 / 3|0 / 1|0 / 0|
|河北：唐山、石家庄、秦皇岛|71 / 72|89 / 90|3 / 4|4 / 6|0 / 0|

- 连续两表均要求近三月增量比上年同期住户存款多增、企业存款少增、企事业等贷款多增。最新已知二手价近三月连乘须弱于此前三月，
  向不利方向各挪半格仍成立才改 −J/2。两版各自签发前取最新 t−1、t−2 省表，价格到 t−2 / t−1，目标 t+1…6。
  河北 2018-09 同一份表被两个更新起点看到。即使警报在前，三涨的城市半年后全部继续上涨。
- 相对原组合，四城仍 600 / 612（各 700），覆盖 694 / 695，MAE 2.53899 / 2.38880 个百分点；主 52 城 6772 / 6878，
  余 48 城 6225 / 6323，另 16 城 2080 / 2097（只南京在新增范围）。全期与末 70 期均未改变。
  原始 J 四城仍是 579 / 594。未把历史已见的城市真值算独立时间盲测。

## 版本与核对

- [江苏](https://nanjing.pbc.gov.cn/nanjing/117532/index.html)、[福建](https://fuzhou.pbc.gov.cn/fuzhou/126786/index.html)、
  [河北](https://shijiazhuang.pbc.gov.cn/shijiazhuang/131438/index.html)，2015-01…2026-03 各 135 份，人民币表。
  37 张目录页、398 篇正文、7 条直链。出版日、正文日、可辨链接日和工作簿元数据取最晚，
  49、7、6 份晚于目录日。实际取得在所有签发之后，不能倒填。仅使用当月列并检查后列为空。
- 405 份中 404 个不同文件摘要。[江苏 2016-01](https://nanjing.pbc.gov.cn/nanjing/articleFileDir/2016-03/01/3024072/2016030117263480391.xls)
  与[上月](https://nanjing.pbc.gov.cn/nanjing/articleFileDir/2016-02/02/3014387/2016020216503347660.xls)字节相同，表内只有 2015 年；
  2017-12…2018-12 另 13 份无法从表内确认年月和单位，均隔离。福建[目录写 2019112](https://fuzhou.pbc.gov.cn/fuzhou/126786/3967403/index.html)，
  附件题名和工作簿月末日期共同确认 2019-12；不以标题猜值。江苏按两位月、河北按不补零文本月定位，避免混用一月与十月。
- 391 份有效表（322 XLS、69 XLSX），独立用 xlrd、openpyxl 和 lxml 核对 2346 个余额、链接、摘要、日期及异常；
  另从清单重建 17 月资格、两版动作、整数连乘、全期与近期指标，核 335 项来源、600 项输入、1164 项代码。
  实收前瞻为空，保留 J、实发和冻结留出。后续：[预警能否领先价格一季](CITY_RESALE_CASHLEAD_20261215.md)。

原件提取核对：`python -m scripts.analysis.city_resale_cashgeo_source --copies <原件目录>`，需 python_calamine、olefile。
离线复跑用新名：`python -m scripts.analysis.run_city_resale_cashgeo --output artifacts/analysis/city-resale-cashgeo-repeat.json`。
回执 SHA-256 `a5a3ab5f2e1ab85fa750398239f42aa8299427742eba90576bfc0091b131e183`。
