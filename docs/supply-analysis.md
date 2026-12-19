# 充电设施供给分析

门户入口位于充电服务时空智能感知分析菜单。可直接打开 /analysis/?embed=1&view=supply 或 view=sample。历史 view=orders 保留。前端复用 OpenLayers、天地图、武汉市界与区界。

|范围|实际来源及口径|
|---|---|
|全域设施供给|首页 home-map.js 调用 charging-stations/home-map。新接口复用 charging_station_service.get_map_stations。public.charging_poi 与 wh_district 空间相交，取一个行政区，经 select_stations 排除专用等标签，按规范化名称和五位小数坐标去重。数量指此口径下的设施 POI。行政区面积用 PostGIS geography 平方米换算 km²。|
|用户设施|station_input_service 读写 ev_input.stations 和配套设备表。单独管理。|
|订单样本|public.charging_order.station_id 左连接 public.charging_station.id，再关联 wh_district。用户本地基线分别为 1715927 笔订单、76 条目录记录及 68 个非空订单站点 ID。地图只突出有当前订单且坐标有效的站点。两套设施记录的对应关系需本地核验。|
|GIS|community_spatial 中 charging_poi 是可选 GeoServer 图层。应在本地 GeoServer 图层资源中核对工作空间、数据存储与原生表名。|

本地可执行 [只读核查 SQL](supply-source-check.sql)。同名匹配仅供核实。运营与时空服务提供已有站点和日历口径；新运营接口将站点、日期、小时、充电起止时长桶汇总为后端聚合缓存，按请求生成小型统计响应。每进程缓存 15 分钟，首次 SQL 超时 120 秒。获取设施与运营分别使用 GET /api/v1/supply-analysis/facilities 和 /operations（同一前缀）。区域筛选时仅纳入有对应行政区的订单。起止时间差以秒计算，缺失或非正时长单列。年、日型按开始日期统计，节假日与补班按现有日历表。超出已有日历覆盖范围的日期需要维护日历。

日均电量使用所选站点首末订单日之间符合日期筛选的日历天数。单均电量以有电量值的订单数作分母。连续性展示有订单天数及无观测订单天数；设备运行状态仍需设备侧数据核验。

在已配置本机环境的仓库根目录运行：

~~~powershell
npm --prefix frontend run build
.\start.ps1
~~~

首次真实聚合执行计划、耗时、内存，行政区面积及设施名录覆盖率待本地确认。
