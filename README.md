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
