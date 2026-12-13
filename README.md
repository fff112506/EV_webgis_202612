# EV_webgis_202612
武汉市电动汽车充电设施 WebGIS 小组项目。

## 在 Windows 上运行

先安装 Git、Python 3.12 和 Node.js 22.12 或更新版本，确保 `git`、`python` 和 `npm.cmd` 能在 PowerShell 中运行。

首次运行时，在 PowerShell 中输入以下命令。已有本地仓库的队友可以进入项目目录，更新当前开发分支后，从安装命令开始运行。

```powershell
git clone https://github.com/shagang/EV_webgis.git
cd EV_webgis
powershell -NoProfile -ExecutionPolicy Bypass -File .\setup.ps1
notepad .\backend\.env
```

`setup.ps1` 会安装前后端依赖、构建前端，并用 `backend/.env.example` 创建缺失的 `backend/.env`。向组内负责数据和服务的同学获取连接配置，在 `backend/.env` 中填写可达的 PostgreSQL/PostGIS 数据库地址、库名、账号和密码，以及 GeoServer 的 `COMMUNITY_GEOSERVER_WMS_URL`。供需分析等功能依赖已有空间业务数据。数据库、服务和本机配置需要单独准备。

保存配置后，在项目根目录运行以下命令。之后日常启动也使用这条命令。

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\start.ps1
```

保持终端开启，在浏览器访问 [平台首页](http://127.0.0.1:8000/) 或 [供需分析](http://127.0.0.1:8000/analysis/?view=supply-demand)。如需停止服务，在启动终端按 `Ctrl+C`。


## GIS 服务与方案分析

社区底图沿用 OpenLayers 和 GeoServer WMS。方案分析接口 `POST /api/v1/siting/schemes/{scheme_id}/analyze` 继续返回 `map_result.service_areas`，每个站点对应一个 WGS84 GeoJSON 要素。

- `buffer` 使用 PostGIS geography 直接缓冲，支持 meter 和 kilometer。无需创建中间数据表。
- `network_distance` 使用米或千米，`network_time` 使用分钟，请显式传入阈值和 minute。旧客户端时间模式下的默认 meter 仍按分钟处理。
- 路网来自 PostGIS 的 `public."cWH_road"`。按方向和静态限速计算可到达站点的路段，使用 EPSG:4547 下的吸附、接驳、路廊宽度及缓存配置（`COVERAGE_*`）。结果是道路走廊缓冲面，与历史服务区边界可能不同。吸附或接驳失败返回 422，路网缺失或方向、限速无效返回 503，不使用直线缓冲替代。
- 已保存的历史分析仍按原样读取。需要新边界时，在获准写入的环境中重新生成分析。原有方案保存流程会更新指标与分析记录。选址求解距离矩阵及城市供需计算未随服务区适配改变。

## 门户选址的 POI 数据（阶段 1.2）

启动不加载业务数据。首次访问候选预览、优化或门户热力接口时，使用已有 PostgreSQL 会话在同一只读事务内读取以下对象。账号需要两个表的 SELECT 权限，不需要导出 CSV。

|来源|用途|
|---|---|
|public.charging_demand 的 id、poi_name、district、poi_type、keyword|保留标识和行政区，按中文多级分类判定需求和候选资格|
|lng_wgs84、lat_wgs84|经 longitude、latitude 映射到算法的 lng、lat，WGS84 度|
|public.charging_station 的 wgs84_lng、wgs84_lat|沿用每日订单地图的坐标字段，筛查所有有坐标站点，不要求有订单|

按武汉外围包络（东经 113–116°、北纬 29–32°）排除异常点。需求按坐标及规范化名称去重，候选按坐标去重。停车、出入口和充电设施不贡献普通需求。关键词只辅助识别需求，不单独赋予候选资格。公共停车场优先，混合模式增加商业、办公、园区、场馆和医院等参考点。旧请求的 all 按 mixed 处理。所有点均需另核权属、停车和电网条件。

可在 backend/.env 中按需覆盖以下值，重启后生效。

- LEGACY_POI_CACHE_SECONDS 默认 300，按进程缓存清洗结果和空间索引。0 表示每次重新加载。过期后读取失败返回 503，后续请求可重试。现状站无有效坐标时同样停止推荐。
- LEGACY_STATION_TOLERANCE_M 默认 10 米，用于容忍同址标注偏差，属待核初值，可设为 0 仅排除同坐标。对 POI、网格、手动及上传点都生效。现有站表和 POI 识别出的充电站都参与筛查。
- LEGACY_PARKING_PRIORITY_M 默认 100 米，沿用旧版混合模式的停车场优先距离，仅过滤邻近停车场的补充参考点。

权重集中在 backend/legacy/demand.py 的 WEIGHTS。邻域沿用 0.005 度及对数平滑。新报告标记 coverage_basis=charging_demand_v1。coverage_poi 为各类需求点计数，coverage_poi_total 为总点数，coverage_poi_weight 为启发式权重之和。按站独立统计，多个服务圈可能重叠。不可将其相加解释为城市总需求、订单或电量。历史报告不回填，新旧口径不可直接比较。新版方案评价仍沿用原有需求表优先级和权重规则。

本地核验时先确认站点 WGS84 字段和有效率、候选数量及排除样本。分别预览 parking、mixed，选同一区域执行优化，对照站点、服务半径及分类构成。只读检查请勿调用保存、同步、方案比较等可能触发写库的接口。
