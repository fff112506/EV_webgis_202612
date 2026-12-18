# 阶段 3.1 动态潜在公共充电需求 · 轻量构建

## Windows 本地运行

从仓库根目录进入已配置好的后端环境，使用已有 Python 依赖、数据库配置和具备 SELECT 权限的账号。需要 PostgreSQL 12+、PostGIS 和三张 public 表。构建无需启动 Web 服务。首次运行前确认当前分支和本地修改。

```powershell
git switch feature/spatiotemporal-demand-model
git pull --ff-only origin feature/spatiotemporal-demand-model
cd backend
python -m app.dynamic.train
Get-Content .\.dynamic-demand\build.json -Raw -Encoding UTF8 | ConvertFrom-Json | Select-Object -ExpandProperty meta
```

## 读取模式与故障定位

以下命令都在 backend 目录运行，每次选择一条。保留原项目虚拟环境和本机配置，离线与 CSV 模式无需数据库在线。三个模式选项互斥。

```powershell
# 默认优先读完整缓存
python -m app.dynamic.train

# 忽略缓存，从远程重新读取全部三张表
python -m app.dynamic.train --refresh

# 仅使用完整缓存，缺失或校验失败直接退出
python -m app.dynamic.train --offline

# Python 读取大页不稳定时减小页长
python -m app.dynamic.train --refresh --page-size 250 --timeout 120 --read-timeout 900

# 全期订单聚合超时时，改为每 31 天一个区间
python -m app.dynamic.train --refresh --order-days 31 --read-timeout 1800
```

如没有可用完整缓存，省略 --refresh 可续用同一来源 24 小时内的基础表进度，包括首次订单失败后改用 --order-days 31 的情况。若已有完整缓存，默认始终优先使用它。完整缓存不自动过期，源表变化后需主动刷新。快照的 30 天有效期与输入缓存分开计算。

- 每张表单独启动 spawn 进程，独立只读、可重复读事务。连接超时 10 秒，SQL 超时默认 180 秒，服务端游标分次 FETCH，每个进程从启动到退出默认最多 600 秒。失败后整表最多重试一次，超时或 Ctrl+C 时终止子进程，必要时强制结束。不同表读取时间可能不同，不保证跨表处于同一个数据库快照。构建期间不要并发运行多次。
- charging_demand 先计数，随后按 id 严格递增分页，默认 1000 行，校验顺序与总数。charging_station 计数后一次读取必要字段，build.json 的 meta.station_records 记录实际数量。用户本机曾查得 76 条，不预设固定条数，也不更换来源。只传 WGS84 经纬度，不传几何对象，使用已有 Rasterio 在本地批量转 EPSG:32650。
- charging_order 默认只执行一条聚合查询，按站点、上海日期、小时、标签分组。PostgreSQL 服务端游标每批传输至多 10000 个聚合行，直接写入本地临时文件。模型计算时 pandas 仍会加载完整聚合表，需预留内存。按日期备用模式先取最早和最晚日期，再按左闭右开区间聚合，另查时间为空的订单。各自然日不会跨批。若时间字段缺索引，分批可能重复扫描，优先用默认全期查询。
- 每步输出开始、结束、耗时与规模，长步骤每 15 秒提示。记录 SQL 超时、读取进程超时、传输失败或缓存错误对应的表和批次。查询与网络延迟仍可能叠加，不能只依据总时间断定原因。专用站名单默认空，仅确认真实 ID 后重复传入 --exclude-station 后接整数。

## 本地缓存与 CSV 备用导入

缓存位于 backend/.dynamic-demand/cache/。current.json 指向已通过校验的整批文件，partial.json 仅保存未完成远程批次的基础表进度。清单包含来源、批次、表名、各表生成时间、字段版本、行数及 SHA-256。远程来源按主机、端口、库及用户的摘要核验。不同来源不拼接；CSV 三表必须来自同一批导出。旧内容文件不会自动清理，注意本地空间。整个 .dynamic-demand 目录已被 Git 忽略，仍须保护本机文件。不要提交导出数据。

1. 在 DBeaver 使用新连接，打开 [完整只读 SQL](dynamic-demand-export.sql)。在同一会话执行开头的事务与时区设置，逐条执行三个 SELECT 并导出全部结果，完成后执行 ROLLBACK。不要让导出另开连接、只导出当前页或截断文本。
2. 将三个文件放在同一目录，例如 backend/.dynamic-demand/import/。使用 UTF-8（允许 BOM）、英文逗号、首行字段名、双引号包裹含特殊字符字段、空字段表示 NULL、日期 YYYY-MM-DD、小数点和无千分位数字。保留 SQL 的列名及顺序。total_rows 是整个结果的行数，用于识别截断导出。空文件或仅含表头的导出会被拒绝。
3. 文件及字段如下。订单文件只能包含聚合数据。

| 文件 | 字段顺序 |
|---|---|
| charging_demand.csv | id,district_id,poi_type,keyword,poi_name,district,longitude,latitude,total_rows |
| charging_station.csv | id,district_id,station_type,internal_station,longitude,latitude,total_rows |
| charging_order.csv | station_id,day,hour,tag,n,total_rows |

```powershell
python -m app.dynamic.train --csv-dir .\.dynamic-demand\import
python -m app.dynamic.train --offline
```

导入成功后，该批 CSV 成为当前缓存。远程与 CSV 均走相同的本地投影、清洗、场景构建与拟合流程。首次构建如果仅远程订单读取失败而无旧快照或完整缓存，可发布静态 M0，保留基础表以便续传，不能把该批次当作完整离线缓存。刷新出错时保留已有有效快照和完整缓存。各文件独立原子替换，快照最后发布，正常异常时作回滚。若系统断电，请比对 build.json 的 inputs.batch、快照 meta.input_batch 和 current.json 的 batch。

## 构建步骤

1. 读取或导入基础点并本地投影。
2. 读取聚合订单或本地缓存。
3. 排除缺失站点或时间、位置不可关联、明确公交专用站、名单站和公交订单。站名不参与判断，数字编码不作推断，缺失用途或车型不单独剔除。去掉首末观测日期，内部无单日计零。要求至少 30 个内部日、100 单，两类日期各有订单。按自然工作日和周末计算日均小时量，各自归一化。内部缺报与停运不可区分。
4. 复用 legacy/demand.py 的分类、去重、设施排除及九类基础权重。办公、商业、交通分别保留，其余有效类别归入综合公共服务。按严格小于 50 米的连通分量分组。只计算 1000 米内的邻域，按基础权重乘 exp(−距离² / (2 × 500²)) 累加为四场景占比。无覆盖站只贡献全局时间规律和规模。按 500 米格、区和场景预聚合。
5. 检查矩阵及样本条件，最多拟合一次。没有参数搜索、交叉验证、消融或留出实验。
6. 确定 M2、M1 或 M0，检查输出有效性并记录来源。
7. 写入 backend/.dynamic-demand/model.json，另存 build.json。两者均为本地文件，不提交。报告中的 seconds 记录七步耗时，meta 记录筛选、有效站点与订单、空间组、场景支持度、秩、条件数、拟合状态、权重、模型类型和原因，snapshot 给出路径。核对两个文件的 meta.created 是否对应同一次构建。

## 模型与降级

工程默认值未经真实数据选优。q 取 log(1+单数) × √min(天数,365) / 组内站数，再缩放至均值 1。全局 T₀ 为各站归一化曲线 P 的 q 加权平均。日期系数 R 为各站两类日总量除以本站两类算术均值后的 q 加权平均。动态指数为 POI 基础权重 W × 时间权重 T × R。跨小时共用尺度，不能换算为订单、电量或未满足量。

| 输出 | 条件与行为 |
|---|---|
| M2 | 至少 4 个有覆盖站、3 个有覆盖独立组，每类占比达到 10% 的站至少 2 个，矩阵秩为 4、条件数不超过 100。投影梯度最小化 Σ q‖P−XT‖² + 1.0‖T−T₀‖²，最多 2500 步，容差 1e-8。收敛且四场景两类日期权重有限、非负、每天 24 小时和为 1 时启用 |
| M1 | 场景条件不满足、数值异常、未收敛或权重非法，所有场景共用真实订单 T₀ |
| M0 | 订单为空、无有效站点曲线或全局时间规律无效时，仅返回 W。首次构建若基础数据已读成功但订单查询失败，也可发布 M0。时间权重和日期系数均为 null |
| 不可用 | 无有效 POI 或无法核验设施时构建报错。无可用快照时 GET 返回 503 |

数据库异常不替换已有快照。订单查询成功但返回空集属于数据降级，会生成 M0。模型与简报分别使用同目录临时文件原子发布，写入中断不会发布半个文件。快照按修改时间缓存并校验 SHA-256，有效期 30 天。兼容有效的 3.1.0 旧快照，3.1.1 才是轻量版本。数据变化需手动重建。

## 本地接口验收与前端接入

启动现有后端后，在 PowerShell 中按实际端口检查。

```powershell
$base = 'http://127.0.0.1:8000/api/v1/demand/dynamic'
(Invoke-RestMethod "$base/model").data
(Invoke-RestMethod "$base/pois?source=raw&limit=5").data
(Invoke-RestMethod "$base/pois?source=effective&limit=5").data
(Invoke-RestMethod "${base}?day=weekday&hour=8&detail=summary").data
(Invoke-RestMethod "${base}?day=weekend&hour=18&scene=office&detail=heat").data
```

- 先检查 model_type、dynamic_supported、fallback、sources 和 created。M1 应说明场景共用时间规律。M0 禁用日期、时间切换并隐藏曲线，仍传合法 day、hour，hourly 为 null，intensity 为静态总强度。503 展示服务状态，不补假数据。
- 支持 day=weekday 或 weekend、hour=0 至 23、scene=office/commercial/transport/public、district_id。省略场景或行政区即全选。detail=points 为 WGS84 点，heat 为米制格心三元组，summary 省略空间数组。核对同一筛选下 intensity、分区之和、点之和及热力之和。动态模式应与 hourly 对应小时一致。
- 原 POST /api/v1/demand/hotspot 继续保留。当前仅完成隔离测试，仍需本地验证实际编码、数据库聚合耗时、样本支持、模型快照及 HTTP 响应。样本站点地理集中、快充偏多和用途缺失会限制解释范围。

## 阶段 3.2 充电需求分析页面

在已配置 backend/.env、虚拟环境与前端依赖的仓库根目录执行。已有有效快照或基础表缓存时可以直接构建前端并启动。只有需要准备数据时才在 backend 目录选择前文的一条构建命令。

```powershell
npm --prefix frontend run build
.\start.ps1
```

打开 http://127.0.0.1:8000/analysis/?embed=1&view=hotspot 或从门户进入充电需求分析。每日订单分布仍可从页头打开，保留 view=orders。没有独立网格页。

- GET /api/v1/demand/dynamic/base 优先校验完整批次或续传清单中的 charging_demand 文件，读取原始点。订单文件缺失不影响使用。没有可读缓存时尝试有效快照的 raw，早期快照可能没有名称和区名。基础模式按 keyword 统计，缺失时用 poi_type。筛选数量除以全市原始点数。缺少可用坐标的记录计入统计并在地图提示。
- GET /api/v1/demand/dynamic/atlas 返回模型状态、时间权重、按区与场景汇总的有效点数，以及格心数组 [经度, 纬度, district_id, scene, 基础权重和]。后端用 Rasterio 将 EPSG:32650 格心转为 EPSG:4326，浏览器用 OpenLayers 转至 EPSG:3857。场景贡献始终使用所选区全部场景作分母，行政区排名使用当前场景全市合计作分母。热力色阶上界取全市各格内各场景跨两类日期、全部小时的峰值之和的最大值，切换时段不重新拉伸。地图用屏幕核平滑，颜色适合在同一缩放级别比较。
- 没有可用快照时，atlas 按现有清洗与聚合规则在内存中生成 M0。若仅有 POI 文件，可排除分类识别的充电站，无法核对 charging_station 同址记录，页面会注明。此时不会发布新快照，原有依赖快照的接口仍可返回 503。缺少基础数据时按前文准备缓存后点击重试。
- 选择时间和场景仅使用页面缓存。重新构建后刷新页面或在各模式点重新加载。天地图、/api/community/districts 和 /api/v1/supply-demand/home-map/boundary 仍需要服务可用。离线模型缓存不包含底图。
- 隔离验收截图使用模拟底图与模拟数据，仅展示交互和布局。[基础数据分析](screenshots/demand-base.png) · [潜在需求分析](screenshots/demand-potential.png)
