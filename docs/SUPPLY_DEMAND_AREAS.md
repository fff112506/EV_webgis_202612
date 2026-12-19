# 城市供需分析片区统计

## 数据源与导入

片区取自 `public."cWH_administration"` 的街道和乡镇层级（`admin_level8`、`admin_level9`），沿用源表 `id` 和 `name`。源数据为 EPSG:4326 多面。北湖管委会（63）与江汉经济开发区（94）的几何被其他同层级区域覆盖，沿用既有行政区聚合逻辑排除。导入后共 131 个片区，覆盖约 3,100.78 km²，占武汉行政区合并面积的约 36.1%。未覆盖区域仍完整展示原全市格网。

在项目根目录执行以下命令。源表更新后可重复执行，发布后的版本按几何与属性内容唯一识别。

```powershell
$env:PYTHONPATH = 'backend'
@'
from pathlib import Path
from app.core.database import engine

with engine.begin() as connection:
    connection.exec_driver_sql(Path('backend/app/services/area_balance.sql').read_text(encoding='utf-8'))
'@ | .\.venv\Scripts\python.exe -
```

导入统一使用 UTM 50N（EPSG:32650），校验空几何、名称和面重叠。源边界按全市范围裁剪，片区独立于区界存储，不记录唯一归属行政区。

## 接口与统计口径

- `GET /api/v1/supply-demand/areas` 返回独立边界图层与覆盖范围。可传 `area_id` 获取指定片区的精确边界，传 `version` 固定边界版本，或传 `district_id` 获取裁剪到指定行政区的片区。
- `GET /api/v1/supply-demand/tasks/{task_id}/areas` 返回已保存全市或区级任务的片区统计，按已确认未满足需求排序。可传 `area_id` 查询单片区。在全市任务上指定 `district_id` 时，仅汇总该区内的相交部分。区级任务直接汇总自身格网。返回值包含分析任务、统计行政区、边界版本、格网版本和规格。
- 武汉全域和行政区沿用原有任务及 `/regional` 接口。片区汇总复用区域累加逻辑。满足率和有效评价面积比由分子分母加总后重算。路网接入不足的需求单列。格网服务量按陆地相交面积分配；候选站按点所在片区计数，共边上的站仅计入一个片区。

## 持久化与性能

`sd_area_versions` 和 `sd_areas` 保存边界版本与地图几何，`sd_grid_versions` 和 `sd_grids` 保存格网规格及用于统计的陆地几何，`sd_area_grid_versions` 和 `sd_area_grids` 保存相交面积及权重，`sd_area_results` 按任务、行政区、片区版本和结果文件版本缓存统计。边界和格网具有 GiST 索引。任务首次请求时创建或复用空间关联，后续直接读取缓存。修改格网尺寸、陆地几何或更新边界会使用新的关联版本。前端在同一次浏览会话内保留格网、边界和当前统计，选择片区不发起模型请求。

本机 1000 米结果测得首次空间关联及汇总约 23 秒，复用空间关联汇总另一全市任务约 3.9 秒，读取已计算结果约 9–14 毫秒。这些计时直接调用后端服务。浏览器使用已加载的统计切换片区约 20–61 毫秒。

## 集成测试

完成导入后可运行以下 PostGIS 集成测试。测试事务中的样例数据会回滚。

```powershell
$env:PYTHONPATH = 'backend'
$env:EV_TEST_POSTGIS = '1'
.\.venv\Scripts\python.exe -m unittest discover -s backend/tests -p test_area_balance.py
```
