# EV_webgis_202612
武汉市电动汽车充电设施 WebGIS 小组项目。

## 在 Windows 上运行

先安装 Git、Python 3.12 和 Node.js 22.12 或更新版本，确保 `git`、`python` 和 `npm.cmd` 能在 PowerShell 中运行。

首次运行时，在 PowerShell 中输入以下命令。已有本地仓库的队友可以进入项目目录，切换到 `feature/supply-demand-mvp` 分支并更新后，从安装命令开始运行。

```powershell
git clone --branch feature/supply-demand-mvp https://github.com/fff112506/EV_webgis_202612.git
cd EV_webgis_202612
powershell -NoProfile -ExecutionPolicy Bypass -File .\setup.ps1
notepad .\backend\.env
```

`setup.ps1` 会安装前后端依赖、构建前端，并用 `backend/.env.example` 创建缺失的 `backend/.env`。向组内负责数据和服务的同学获取连接配置，在 `backend/.env` 中填写可达的 PostgreSQL/PostGIS 数据库地址、库名、账号和密码，以及所需的 SuperMap iServer 地址和服务名。供需分析等功能依赖已有空间业务数据。数据库、服务和本机配置需要单独准备。

保存配置后，在项目根目录运行以下命令。之后日常启动也使用这条命令。

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\start.ps1
```

保持终端开启，在浏览器访问 [平台首页](http://127.0.0.1:8000/) 或 [供需分析](http://127.0.0.1:8000/analysis/?view=supply-demand)。如需停止服务，在启动终端按 `Ctrl+C`。

