# 技术架构

| 层 | 推荐方案 | 责任 |
|---|---|---|
| 前端 | Vue 3、TypeScript、Vite、OpenLayers、Element Plus、ECharts、Pinia、Vue Router | 模块化 GIS 工作台，统一筛选、地图图层、图例及地图与图表联动 |
| API 与服务 | Python 3.12、FastAPI、Pydantic | 请求验证、业务编排、结果元数据与可诊断错误 |
| 数据访问与测试 | SQLAlchemy、GeoAlchemy2、PostgreSQL 驱动、Pytest | 数据访问、空间类型映射与后端测试 |
| 数据库 | 用户现有 PostgreSQL 18 / PostGIS | 基础数据、空间索引及空间查询，按实际 DDL 审查扩展 |
| 地图发布 | GeoServer | WMS 渲染、WFS 要素服务及必要缓存 |
| 分析计算 | PostGIS、NumPy、Pandas、GeoPandas、PySAL 相关工具、scikit-learn | 空间查询、需求建模、空间统计、运营行为分析 |
| 路网与优化 | pgRouting 优先验证，SciPy、PuLP、pymoo 按模型评估 | 路网拓扑、成本矩阵、模型求解及方案评价 |

地图发布链路由 GeoServer 读取授权数据，前端按需请求地图或要素。分析链路由前端发起 API 请求，业务服务调用数据访问层和分析算法层，返回结果、口径、参数与版本。空间过滤和可复用的空间查询优先使用 PostGIS。计算密集型操作的预计算、缓存和异步执行策略应在有基准结果后确定。

前端界面使用紧凑布局、清晰图例与地图主工作区。切换筛选和情景时同步更新地图、图表与统计范围。后端区分 API、业务服务、数据访问、数据模型与分析算法层。

保留基础数据 Schema，后续可对 `analysis`、`routing`、`planning` 等扩展 Schema 进行设计审查。数据库源数据为 EPSG:4326，地图显示 CRS 与分析 CRS 分别声明。米制距离与面积计算须选用适合武汉范围的投影或明确的地理计算方法，并记录转换、单位和误差。

## 待验证

- Phase 0.2 核实 Node.js、Python 和基础工具兼容性，选定并锁定最小依赖。
- Phase 1 根据 DDL 验证驱动、PostGIS 版本、空间类型、索引和权限。
- Phase 2 验证 GeoServer 与 PostGIS、OpenLayers 之间的 CRS、WMS/WFS 轴顺序、请求边界和访问控制。
- Phase 7 验证 pgRouting 对本地 PostgreSQL 18 / PostGIS 的兼容性，以及原始路网属性能否支持通行方向、桥隧分层和拓扑。必要时比较其他网络计算方案。
- Phase 8 用可手算实例和代表性规模验证求解工具、可行状态、求解时间及内存。按阶段引入分析依赖。
