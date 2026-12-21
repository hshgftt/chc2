# vd-web —— VD 项目管理系统前端

Vue 3 + TypeScript + Vite + Pinia（状态管理），无 UI 框架。左侧目录树按《最新需求说明》的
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
`/s/:subId/target`、`/s/:subId/modules`、`/projects`、`/approvals`（审批中心，从页头「待我审批」徽标进入，不占一级目录）。

## 状态管理（Pinia）

全局与页面状态统一放 `src/stores/`，组件只读 store、不互相传状态；Vue Devtools 里能直接看每个 store。

| store | 管什么 | 谁在用 |
| --- | --- | --- |
| `auth` | 假登录（`userId` 存工号，`localStorage['vd.userId']`，请求头 `X-User-Id`）、`users` 用户列表、按 `scope_type:scope_id` 缓存的 `permissions`（`can_edit/can_submit/can_approve/can_manage/is_admin`）；切用户清空权限缓存 | `api/client.ts`（请求头）、`App.vue` 用户切换、`usePageView` / `planning` 权限判定 |
| `toast` | 全局轻提示队列 | `useToast()` 兼容入口、`App.vue` |
| `meta` | 主数据 / 字典缓存：品牌、平台、竞品车型、体系常量 `catalog`、各平台悬架方案、项目版本列表；并发请求去重 | 开发策划、目标定义、平台页、`RevisionBar`、项目列表 |
| `nav` | 左侧目录树（平台 / 项目 / 子项目懒加载）+ 面包屑名字缓存，`PLATFORM_PAGES` 常量 | `NavTree`、`App.vue` 面包屑、各页登记名字 |
| `pageView` | 页面装配结果状态机，按 `kind:scopeId:pageKey` 分槽：`data` / `revisions` / `pending` 格子 / `conflict`（409 冲突明细）/ `loading` / `saving` / `error`；切版本、提交审批、撤销、恢复历史、管理员发布、引用钉住、乐观锁保存、BDS | `composables/usePageView.ts` 把它包成 `PageContext` 门面给所有面板组件 |
| `planning` | 开发策划页：`view`、版本列表、`perm` 权限、`profile/directions/params/subForm` 编辑草稿、调校策划 / 清单 / 里程碑写入、提交审批 / 撤销 / 恢复历史 / 管理员发布；写操作统一 `guardEditable()` 守卫 | `PlanningView.vue` |
| `approval` | 审批中心：`todo`（待我审批）/ `mine`（我提交的）/ `all`、`pendingByScope`（某作用域最新 pending 单，版本条展示提交人 / 能否裁决）、`approve / reject` | `ApprovalsView.vue`、`App.vue` 待审批徽标、`RevisionBar` / `PlanningView` 审批条、`usePageView` |
| `notify` | 通知中心：`items`、`unread`；`load / markRead / markAllRead` | `App.vue` 铃铛下拉（60s 轮询）、审批动作后刷新 |
| `dashboard` | 车型看板行数据 | `DashboardView.vue` |

约定：

- store 里放「数据 + 异步动作」；纯展示配置（`PARAM_GROUPS`、`DETAIL_FIELDS`、列标题映射）留在组件。
- `usePageView(scope, pageKey)` 是组件门面：状态和动作都在 `pageView` store 的槽位里（切页回来不丢、防抖保存定时器不随组件卸载中断），组件拿到的还是原来的 `PageContext` 形状；另外透出 `permissions / pendingApproval / conflict / editable / isHistory / isPendingReview / submit / cancelSubmit / restore / resolveConflictRefresh / resolveConflictForce`。
- 保存策略：「本地 pending → 450ms 防抖批量 PUT（每格带服务端 `version`）→ 用后端回传 payload 覆盖本地」，不在前端重算判定；409 `STALE_VERSION` 时保留 pending 并弹冲突框，用户选「采用服务器最新值（放弃我的修改）」或「用我的值覆盖（`force=true`）」。
- `editable` = 版本是草稿（`revision.is_editable`）且当前用户有该作用域编辑权限（`permissions.can_edit`）——fail-closed，权限没加载到一律只读；切用户时 `auth` 清空权限缓存，`usePageView` / `PlanningView` 监听 `auth.userId` 重新拉权限与待审批单。
- 主数据（catalog / brands / platforms / vehicles / schemes / projectRevisions）在 `meta` store 里按需加载一次全站复用；提交 / 通过 / 发布 / 恢复后调用 `invalidateProjectRevisions` 让目标定义页的引用下拉重新取。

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

## 版本切换、审批与引用（页头那条审批条）

`src/components/ApprovalBar.vue`（纯展示，页面级与开发策划页共用）+ `RevisionBar.vue`（页面级包装：接 `PageContext`、冲突弹窗、引用选择）+ `usePageView.ts` / `planning` store 实现：

| 能力 | 交互 | 实现要点 |
| --- | --- | --- |
| 看历史版 | 页头下拉选 `V3 · 已发布` | 走 `?revision=<id>`，后端返回 payload 且 `revision.is_editable=false`；徽标「历史版 · 只读」+ 只读提示（含升版原因），保存/提交/发布按钮隐藏，下拉与引用选择禁用 |
| 停靠版本 | 刷新还停在看过的那一版 | `localStorage['vd.stopRev:<pathname>']`；版本不存在自动回退当前版并清 key |
| 提交审批 | 草稿态点「提交审批」→ 弹窗填升版原因（第 2 版起必填）+ 提交说明 | `POST /revisions/{id}/submit`；对象是当前草稿（即使正在看历史版）；成功后整页变为「审批中 · 锁写」，`pending_review` 时编辑控件全禁用 + 提示提交人/时间/原因 |
| 审批通过 / 驳回 | 审批人（且不是提交人）在版本条或审批中心看到「通过」「驳回」 | `POST /approvals/{id}/approve|reject`；通过后版本发布 + 后端自动克隆下一版草稿，页面刷新回新草稿可编辑；驳回必填意见，退回草稿可继续改；提交人本人审批被后端 403 `SELF_APPROVAL_FORBIDDEN` |
| 撤销提交 | 「审批中」时提交人本人或管理员看到「撤销提交」 | `POST /revisions/{id}/cancel`，退回草稿 |
| 管理员直接发布 | 管理员在草稿态看到「直接发布」（弹窗填原因） | `POST /revisions/{id}/publish`，普通用户 403 `ADMIN_ONLY`；发布后自动开下一版草稿 |
| 恢复历史版 | 看已发布版时点「恢复此版本到草稿」→ 确认 | `POST /revisions/{草稿id}/restore {from_revision_id}`，把历史版的值与引用写回当前草稿（覆盖草稿内容，历史版不变）；没有可写草稿或无编辑权限时按钮禁用；审批中 409 `REVISION_LOCKED` |
| 保存冲突（乐观锁） | 编辑并保存返回 409 `STALE_VERSION` → 弹冲突框（字段/维度/你基于的版本/服务器版本/最后修改时间） | 「采用服务器最新值（放弃我的改动）」=`resolveConflictRefresh`（清 pending 重载）；「用我的值覆盖」=`resolveConflictForce`（`force=true` 重发整批）；冲突未解决前「提交审批」被拦住 |
| 权限只读 | 无编辑权限的账号（如审批人/只读） | 显示「只读权限」徽标，隐藏提交/发布/撤销，单元格与表单只读；开发策划页整块 `<fieldset :disabled>`；后端 403 `FORBIDDEN` 兜底 |
| 引用开发策划 | 目标定义页页头下拉 + 上游更新提示 | 默认「跟随最新已发布（活表）」，可钉到某个已发布项目版；`ref_pin.stale` 或钉住版本落后于最新已发布时出现「开发策划已更新 / 有新版本 Vn」+「采用 Vn」一键钉到最新；提交/通过时引用冻结为 pinned；看历史版或无编辑权限时禁用 |

`App.vue` 顶栏：用户下拉切换（10000 管理员 / 10086 刘博 / 10087 平台主管，切换后清空权限与审批缓存并重新拉取）、「待我审批 N」徽标（进 `/approvals`）、通知铃铛（未读红点、下拉列表、点条目标已读并跳转、全部已读，60s 轮询）。
`ApprovalsView.vue`：待我审批 / 我提交的 / 全部审批单（按状态筛选），行内通过 / 驳回（弹窗填意见）、查看页面。

## 已知边界

- 假登录：`api/client.ts` 从 Pinia `auth` store 取工号放进请求头 `X-User-Id`，没有真正的登录鉴权；用户 / 成员管理目前只暴露了 API，没有专门的成员授权界面。
- 通知投递：站内信落库即可见（`status=sent`）；`email` / `im` 渠道后端 worker 默认是 dry-run（未接 SMTP / IM）。
- 提醒扫描（`POST /reminders/scan`）目前没有定时调度，需要管理员手动触发或后续接 cron。
- 表单（`FormPanel`）保存暂不带 `version`（不做乐观锁校验）；单元格（`PanelTable`）的乐观锁与冲突弹窗已完整接入。
- 未做：数据对比页、平台设置、文档导出、虚拟调校/实车验证具体内容（需求文档里也是待澄清）。
- 平台结构接口种子来自 `vd-server/app/seed_data/platform_fixture.json`（35 模块）；真接口接入后只需替换同步入口，表结构与前端都不动。
- 没有前端自动化测试，只有 `vue-tsc` 类型检查、`vite build` 和人工浏览器冒烟。