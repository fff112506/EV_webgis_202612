# 项目状态

| 项目 | 当前记录 |
|---|---|
| 仓库 | `shagang/EV_webgis` |
| 初始提交 | `9c37021e718ac6953c8ff25202159e26cc068e78`，初始仓库仅含 `README.md` |
| 交付阶段 | Phase 0.1 项目规范与总体设计，提交后待 PR 审阅 |
| 开发分支 | 云环境最初检出 `work` |
| 技术基线 | 全新工程，Vue 3 / OpenLayers、Python 3.12 / FastAPI、PostgreSQL / PostGIS、GeoServer |
| 云环境 | Python 3.12.14、Node.js 24.22.3、npm 11.19.1、Git 2.56.1，约 4 核 CPU 配额、32 GiB 内存上限、约 60 GiB 可用磁盘 |
| 环境使用 | `pip` / `pip3` 启动失败，统一使用 `python -m pip` |

## 已完成

- 核对云环境和初始仓库。
- 建立开发规范、忽略规则和八份设计文档，覆盖业务、架构、数据库契约、阶段、测试及协作。

## 前置条件与下一步

- Phase 0.2 等待用户确认。按 [开发路线](05_DEVELOPMENT_ROADMAP.md#phase-02-开工准备) 准备最小前后端工程与运行验证。
- Phase 1 接入前取得真实 DDL 和脱敏结构证据。真实联调在用户本地开展。
- GeoServer 服务配置、pgRouting 兼容性、路网属性和求解器性能留待对应阶段验证。
