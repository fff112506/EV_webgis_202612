# 合并后的工程

主站和分析页已合并为 `frontend` 一个 Vite 多页面工程，两个后端已合并为 `backend` 一个 FastAPI 服务。

```text
浏览器 http://127.0.0.1:8000
  /             主站（三维地图、登录、选址）
  /analysis/    Vue 分析页（覆盖、热点、方案比较）
  /api/*        原主站接口
  /api/v1/*     原分析接口
  /docs         两组接口的统一文档
```

构建后由 FastAPI 提供 frontend/dist 静态文件，只启动一个服务。开发时可另开 Vite，5173 的 /api 请求代理至 8000。分析页面仍通过同源 iframe 打开，以保留现有地图样式、生命周期和消息交互；尚未改写为单一 Vue 页面。SQLite 用户及方案库和 PostgreSQL 空间数据库仍分别保存，不做表结构合并。

## 使用方法

在工程根目录 PowerShell 执行：

```powershell
.\setup.ps1
# 编辑 backend/.env，填写实际 PostgreSQL 和 SuperMap 配置
.\start.ps1
```

打开 http://127.0.0.1:8000，Ctrl+C 停止服务。启动前请关闭占用 8000 的其他服务。使用根目录的安装和启动脚本。

setup.ps1 安装 Python 依赖，按 package-lock.json 安装 Node 依赖并构建前端，在缺失时从示例生成 backend/.env。修改源码后，重新执行 frontend 中的 npm run build，并重启后端。

## 仍需提供的本地资源

当前交付源码没有以下运行资源，需要从原环境补齐：

- SuperMap3D SDK 放至 frontend/public/SuperMap3D，然后重新构建。
- 主站静态业务数据放至 frontend/public/data（包括 spatiotemporal 等原有子目录）。
- 选址 POI 默认读取 backend/data/export.csv，可用环境变量 LEGACY_POI_CSV 指定绝对路径。
- 现有用户及方案库可放至 backend/wuhan_ev.db，也可用环境变量 LEGACY_DATABASE_PATH 指定绝对路径。
- PostgreSQL 和 SuperMap iServer 由原有环境独立启动，连接配置填入 backend/.env。数据库内容和 SuperMap 服务不包含在源码中。

.env 含密码，不提交或共享。前端业务源码在 frontend/src 和 frontend/public，后端业务源码在 backend/app 和 backend/legacy。legacy 包仍承担主站登录、历史方案和原有选址接口，不是废弃副本。

数据生成工具在 scripts/process_spatiotemporal_data.py 和 scripts/build_operations_data.py，输出已调整到 frontend/public/data。运营数据源根目录可通过 EV_DATA_ROOT 环境变量指定。生成数据后重新构建前端。

## 验证

```powershell
cd frontend
npm.cmd run build
cd ..\backend
..\.venv\Scripts\python.exe -m unittest discover -s tests -p test_unified_app.py
..\.venv\Scripts\python.exe -m unittest discover -s tests -p test_siting_service.py
```

合并检查覆盖两组接口注册、登录注册、静态页面与不存在接口的响应。它不连接 PostgreSQL 或 SuperMap，实际空间分析及三维地图需在补齐外部资源后验证。
