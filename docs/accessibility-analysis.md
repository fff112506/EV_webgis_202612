# 充电设施空间可达性分析

门户入口及独立视图 /analysis/?view=coverage 使用 OpenLayers、天地图和 wh_district。旧版页面可通过 view=legacy-coverage 访问。设施清单与首页、全域供给共用 charging_poi 空间关联和 select_stations 去重规则。需求来自当前有效快照中的 points。行政区选择按点的 district_id 评价。设施范围单独按设施区名或所选 ID 筛选。

|方法|路程及面积|
|---|---|
|直线距离|PostGIS 在 EPSG:4547 生成米制缓冲并合并。点位含边界计为覆盖。|
|路网距离|从 cWH_road 建图，以反向边和多个设施种子共用一次 Dijkstra。设施端和需求端接入长度以及各端在路段上的部分长度都消耗预算。同段设施允许直接到达，遵守单行方向。|
|路网时间|按道路长度和静态 maxspeed 换算分钟，接入段按项目配置速度计算。|

网络服务面积采用可达道路及设施接入段的缓冲带近似。对每区裁剪后以覆盖面积除以行政区面积；当前统计假设行政区面内部互不重叠。道路通行可跨越区界。点数覆盖率分母为评价区全部有效需求点，无法吸附或坐标不可用的点留在分母。基于可达标记，分别按场景累计基础权重的已覆盖量和总量，乘快照日期系数及小时权重后求比。零分母显示缺值。M1 共用时间规律，M0 仅展示静态加权率。有快照才能评价需求，没有快照仍可生成空间范围。

## 接口与运行

GET /api/v1/coverage/facilities 获取设施。POST /api/v1/coverage/jobs 提交 area、district 或 ids、method 和 threshold。GET /api/v1/coverage/jobs/{token} 轮询阶段及结果。DELETE 同路径请求取消。旧 validate/analyze 接口继续可用。

单进程一次执行一个空间任务。最多保存八项，按设施范围、评价区、方法、阈值和模型生成时间复用，路网结果还需匹配有效的道路图缓存代次。任务缓存最长五分钟。源设施短时间内变更须等待缓存到期。取消标记在阶段切换、吸附与图搜索中检查。正在执行的 PostGIS 和几何合并会在调用结束后响应，数据库语句超时为 120 秒。当前任务状态位于服务进程内，使用项目默认单 worker 启动。浏览器直接消费两类日期各 24 个覆盖率，切换时间和图层仅更新显示。

在本地已配置项目环境的仓库根目录执行

~~~powershell
git fetch origin
git switch feature/charging-accessibility-analysis
git pull --ff-only
npm --prefix frontend run build
.\start.ps1
~~~

本地应核对当前设施及有效需求点数量、全市路网首次建图与查询耗时、峰值内存、区级面积和单站单行路实例。模拟截图见 [可达性页面](screenshots/accessibility.png)。
