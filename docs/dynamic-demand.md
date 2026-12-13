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

不再传入旧参数 --cutoff。命令默认连接超时 10 秒，单条 SQL 超时 180 秒，可用 --timeout 300 调整，允许范围为 1 至 3600 秒。它不限制整个进程或网络传输总时长。专用站名单默认空，确认编码和实际 ID 后可重复传入 --exclude-station 后接整数 ID。没有依据时保持默认。

七步均刷新输出，耗时较长时每 15 秒打印当前阶段及已用时间。Ctrl+C 中止并释放会话，驱动或操作系统可能延迟响应。若某一步较慢，请记录步骤、规模、耗时及错误类型，不分享连接字符串、订单或快照。

1. 在独立只读、可重复读事务中读取 charging_demand 与 charging_station。PostGIS 将 WGS84 投影到 EPSG:32650。
2. 单次查询 charging_order 按站点、上海本地日期、开始小时和车辆标签聚合。Python 每批处理至多 5 万行聚合数据，最终保留聚合结果。关闭会话后执行建模。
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
