# 2011 年早期四城原表：补上三月双证，五月仍不满足数值要求

2026-12-15 · [原有缺口](CITY_COMPLEMENT_20261212.md) · [来源和时钟](CITY_RESALE_EARLYPROOF_SOURCES_20261215.json) · [重验入口](../../../scripts/analysis/city_resale_earlyproof.py)

从新浪 2011 年[4 月 18 日国内新闻目录](https://rss.sina.com.cn/rollnews/news_gn/20110418.js)找回当日
[统计局署名转载](https://news.sina.com.cn/c/2011-04-18/104622312147.shtml)及[附图](https://i3.sinaimg.cn/dy/2011/0418/U2107P1DT20110418104359.jpeg)。
目读下段表 3 二手住宅，四城环比、同比、定基共 12 格均与[博思表](https://www.bosidata.com/fangdichanshuju1105/157198496C.html)一致。
按[既定要求](CITY_PATH_PROTOCOL_20261212.md)取两份转载中较晚的日期。数据可能源自同一张表，不算两个市场样本。

|观察月|可用日（历史模拟）|北京|武汉|温州|宜昌|
|---|---|---:|---:|---:|---:|
|[1 月](https://www.stats.gov.cn/sj/zxfb/202303/t20230301_1919242.html)|02-18|100.3|100.4|102.1|100.4|
|[2 月](https://www.stats.gov.cn/english/NewsEvents/201103/t20110322_26431.html)|03-22|100.4|100.2|100.9|100.1|
|3 月|05-21|99.9|99.8|99.8|100.1|
|[4 月](https://www.stats.gov.cn/sj/zxfb/202303/t20230301_1919262.html)|05-18|100.1|100.2|99.5|100.0|

只列环比，上月为 100。四月的统计局原页比三月第二份转载早三天。即使以后补齐五月，也不能把三月提前用于
5 月 12 日初判或 5 月 18 日更新。6 月 12 日初判已有二至四月，但缺更新所需的五月。七、八月两版均缺五月，
九月初判仍缺，九月更新可用的六月至八月已在上一轮单列。**成对新增起点为零**，不跨缺口计分。

五月在[6 月 18 日财经目录](https://rss.sina.com.cn/rollnews/finance/20110618.js)找到
[新浪财经表 3](https://finance.sina.com.cn/roll/20110618/100810012022.shtml)，四城依上表顺序为 99.8、99.9、99.5、100.2。
[中新网](https://www.chinanews.com.cn/estate/2011/06-18/3120278.shtml)整理了 23 个二手住宅环比下跌城市，
前三城在内，宜昌不在；未列跌不等于确认涨幅。两个旧官方链接均返回 404。
[经管之家相关帖子](https://bbs.pinggu.org/thread-11363536-1-1.html)发布于 2022 年，不能回填当时的资料。
数值只进 `unconfirmed`，不给可用日，不用后月倒推。未访问付费附件。

七份 HTML 与一份原图在北京时间 2026-12-15 07:40:45 至 07:41:48 实收，独立通过 BeautifulSoup 和分数重读
五张数值表。只提取四城；不修改历史回执、现有 175 个月比较、冻结留出或任何实发。
原件目录内文件 `artifacts/analysis/city-resale-earlyproof-copies-20261215-v1.json`，
SHA-256 `21394cfc1936dfc690e5ee591dafdb10ec0c487db8f0b15cf3922ca86c49e738`。
执行 `venv/Scripts/python -B -m scripts.analysis.city_resale_earlyproof` 复核；
脚本 SHA-256 `9aae830c10704579a45751b6f7bfe7eb20583ddf58f76f288a03cd6d04686cc3`，
来源表 `14d86a26b4aeaf968c723099db2285fb01a7379594f90af613fe051b7cca4b60`。
