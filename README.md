# 武汉市充电设施 WebGIS 决策平台

## 1. 项目简介

本项目面向武汉市新能源汽车充电设施规划与空间决策，集成数据管理、供需时空分析、供需平衡诊断及设施选址模拟功能。

## 2. 功能模块

| 模块 | 主要功能 |
| --- | --- |
| 数据与方案管理 | 设施查看、地图选点、属性编辑、批量导入、历史方案管理 |
| 充电供需时空分析 | 需求POI与动态潜在需求、设施分布与样本运营统计、直线及路网可达性分析 |
| 充电供需平衡诊断 | 城市—行政区—街道多尺度分析；小区需求、居住地及工作地供给、公共充电需求、综合诊断与24小时分析 |
| 充电设施选址与模拟 | 智能选址、多方案比较、设施建设模拟；具体功能以当前代码为准 |

城市与小区分析采用独立模型，计算口径不同。潜在需求指标不等同于实际订单量，公共充电需求分配也不代表公共设施实际供给满足率。

## 3. 技术栈与目录

- 前端：Vue 3、Vite、OpenLayers、Three.js
- 后端：Python、FastAPI、SQLAlchemy、Uvicorn
- 数据库及地图服务：PostgreSQL、PostGIS、GeoServer

```text
EV_webgis/
├── backend/
│   ├── app/                 # 后端业务接口与服务
│   ├── legacy/              # 兼容接口及既有算法
│   ├── tests/               # 测试
│   ├── data/                # 本地分析结果（按需提供）
│   ├── .dynamic-demand/     # 动态需求模型及缓存（按需提供）
│   ├── .env                 # 本地配置，自行创建
│   └── requirements.txt
├── frontend/                # 前端源码与构建配置
├── docs/                    # 项目文档
├── scripts/                 # 辅助脚本
└── README.md
```

## 4. 环境安装（Windows PowerShell）

原开发环境为 Python 3.13、Node.js 24、PostgreSQL 18 / PostGIS 3.6。建议使用相近版本。以下命令从解压后的项目根目录开始执行。

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r backend/requirements.txt
npm.cmd --prefix frontend ci
```

使用 npm.cmd 和虚拟环境中的 python.exe 可以避免 PowerShell 脚本执行策略造成的启动问题。

## 5. 数据库与地图服务配置

在 backend 下创建 .env 文件。以下为配置示例，实际地址、账号、密码及数据库名称向项目数据库负责人确认，不要直接使用占位值。

```dotenv
POSTGRES_HOST=数据库服务器地址
POSTGRES_PORT=5432
POSTGRES_DB=WH_before_restructure
POSTGRES_USER=数据库用户名
POSTGRES_PASSWORD=数据库密码
```

数据库名称对应的环境变量请以 backend/app/core/config.py 或项目已有 .env.example 为准（若配置字段为 postgres_database，应使用 POSTGRES_DATABASE 替代 POSTGRES_DB）。GeoServer 地址及其他地图服务参数也以实际配置类为准。远程数据库和地图服务需要先确保网络连通；使用团队私有网络时须获得访问授权。

项目依赖已有空间数据、充电订单、设施及小区分析表，空数据库无法直接运行全部业务功能。不要未经确认执行建表、恢复或覆盖团队数据库的操作。

## 6. 启动项目

### 完整运行

```powershell
npm.cmd --prefix frontend run build
cd backend
..\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

浏览器打开 http://127.0.0.1:8000/ ，接口文档为 http://127.0.0.1:8000/docs 。使用 Ctrl+C 停止后端。

### 前端开发

保持后端运行，在另一个终端的项目根目录执行：

```powershell
npm.cmd --prefix frontend run dev
```

按 Vite 输出的地址访问（通常为 http://localhost:5173/）。接口代理配置以项目实际 Vite 配置为准。修改后端代码后需重启后端；修改生产版前端后需重新构建并刷新网页。

## 7. 数据与协作交接

- backend/data/ 中必要的城市供需分析结果及 latest-city.txt 等索引应配套保留。
- backend/.dynamic-demand/ 中必要的模型快照应保留；原始数据缓存须检查敏感信息后再共享。
- 不共享真实 .env、.venv、node_modules、.git 或含敏感信息的日志和数据。
- 本地结果缺失时，部分功能可能需要重新计算；动态需求模型的重建方法以项目 scripts、docs 中的说明为准。
- 若使用 Git 协作，请先确认当前分支和版本，不要直接覆盖同伴尚未合并的修改。

## 8. 当前状态与测试

交接基线：main @ 29a1e68（2026-12-18）。前端构建成功，第三模块页面功能已完成交互验收。此前本地 unittest 检查59项通过、6项空间数据库测试跳过、3个测试模块因缺少 pytest 未执行。真实路网可达性完整验证及第四模块另行修改的合并状态仍待确认。

如需执行完整回归测试，可另行安装 pytest 后，在 backend 目录运行：

```powershell
..\.venv\Scripts\python.exe -m pip install pytest
..\.venv\Scripts\python.exe -m pytest tests -q
```

后续工作以首页、统一导航、地图制图、业务页面、统计图表、交互与性能优化为主。
