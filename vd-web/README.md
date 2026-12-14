# vd-web —— VD 项目管理系统前端

Vue 3 + TypeScript + Vite，无 UI 框架、无状态库。左侧目录树按《最新需求说明》的
三级结构走，右侧明细页完全由后端 payload 驱动：前端不硬编码指标名、字段名、
悬架方案或衬套清单，换平台 / 换悬架 / 接口多下发一个部件模块都不用改前端。

## 跑起来

先后端（端口 8010，本机 8000 已被别的服务占用）：

```powershell
Set-Location ..\vd-server
& ".\.venv\Scripts\python.exe" -m uvicorn app.main:app --host 127.0.0.1 --port 8010
```

再前端：

```powershell
Set-Location .
npm install          # 首次
npm run dev -- --port 5180 --strictPort
```

浏览器打开 `http://localhost:5180/`（用 localhost，不要用 127.0.0.1：vite 绑的是 ::1）。
开发服务器把 `/api` 代理到 `http://127.0.0.1:8010`，见 `vite.config.ts`。
其他脚本：`npm run typecheck`、`npm run build`。

## 信息架构（与需求文档 1:1）

```
车型看板            项目信息汇总（17 列 + 体系文件状态，到期未生成标红，点行跳项目）
平台开发
  └ XX 平台
      1 基本信息            节点 / 团队 / 平台输入 / 平台方案 / 三项设计原则
      2 平台目标            平台定位、车辆基本信息对比、主观一级 + 三张客观表（含受控等级 / 指标类型）
      3 系统&零部件性能目标 结构接口下发的模块（衬套、刚度、硬点…）+ 截图 + 主管确认
      4 基础性能仿真设计     K&C / 模态（仿真方案由平台方案自动生成）
      5 拓展性能仿真设计     弹簧 / 稳定杆 / 轮胎 / 阻尼 / 操控 / 舒适
      6 虚拟调校             保留入口
      7 实车验证             保留入口
      8 体系文件             7 份文件按最新已发布版本导出
车型开发
  └ VD-PJ-xxx
      开发策划 / 目标定义
```

路由：`/dashboard`、`/platform/:platformId/:pageKey`、`/p/:projectId/planning`、
`/s/:subId/target`、`/s/:subId/modules`、`/projects`。

## 后端 payload 怎么落到组件

`GET /api/v1/platforms/{pid}/pages/{page_key}` 与
`GET /api/v1/sub-projects/{sid}/pages/{page_key}` 同构：

```ts
PageView {
  revision, platform | sub_project,
  panels: Panel[]   // { key, label, layout, columns[], fields[], rows[], row_columns[], meta, hint }
}
```

按 `layout` 分发组件：

| layout | 组件 | 用在哪 |
| --- | --- | --- |
| `form` | `FormPanel.vue` | 基本信息、仿真方案（脏值检测 + 一次保存） |
| `vehicle_compare` | `CompareTable.vue` | 平台目标·车辆基本信息（本平台手填 vs 竞品只读 vs 优劣势） |
| `metric_by_dim` | `PanelTable.vue` | 主观/客观目标，另加 `row_columns`（受控等级、指标类型） |
| `field_by_dim` | `PanelTable.vue` | 零部件模块，`row_columns` = 截图 / 主管确认 |
| `sources` | `SourcePicker.vue` | 平台输入里的参考车型 |
| `docs` | `DocList.vue` | 体系文件清单 + 未发布提示 |
| `placeholder` | `PlatformPageView.vue` | 虚拟调校、实车验证 |

细节约定：

- 值的键是 `${field_key}|${dim_key}`；`dim_key` ∈ `platform` / `project` /
  `vehicle:<id>` / `stage:<code>` / `bds`。判定（`row.verdict`）由后端算，前端只渲染。
- 平台页 8 个共用一条版本轨，切换页面时 `<component :key="route.fullPath">` 强制重挂，
  否则共用组件的 setup 会把 pageKey 固化成第一次的值。
- 接口没下发行的模块（`rows` 与 `fields` 都为空）不占正文，收进页面底部折叠区，
  只显示模块名 —— 保证接口补齐后自动出现。
- 零部件行名由后端拼好（如「下摆臂前衬套 · 静刚度」），前端不再靠猜字段。

## 已知边界

- 假登录：请求头 `X-User-Id` 取 `localStorage['vd.userId']`，默认 10000，没有鉴权拦截。
- 未做：数据对比页、平台设置、文档导出、虚拟调校/实车验证具体内容（需求文档里也是待澄清）。
- 平台结构接口目前用种子样例（`vd-server/app/seed.py` 里的 `_sample_interface`），
  真接口接入后只需替换同步入口，表结构与前端都不动。
- 没有前端自动化测试，只有 `vue-tsc` 类型检查和人工冒烟。