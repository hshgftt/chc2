# VD 项目管理系统 · 后端

FastAPI + SQLAlchemy 2 + Alembic，先跑 SQLite，切 PostgreSQL 只改环境变量
（`$env:VD_DB_URL="postgresql+psycopg://user:pwd@host:5432/vd"`）。

## 运行

```powershell
Set-Location "C:\Users\LAPTOP\Desktop\chc\vd-server"
& ".\.venv\Scripts\python.exe" -m uvicorn app.main:app --host 127.0.0.1 --port 8010
```

首次启动自动建表 + 写演示数据（`VD_AUTO_CREATE=1`、`VD_SEED_DEMO=1`）。
接口文档 `/docs`。

## 测试 / 迁移

```powershell
& ".\.venv\Scripts\python.exe" -m pytest -q                 # 55 passed
& ".\.venv\Scripts\alembic.exe" upgrade head
& ".\.venv\Scripts\alembic.exe" revision --autogenerate -m "xxx"
```

重灌演示数据：停掉服务 → 删 `vd.db` → 重启（或 `alembic upgrade head` 后调 `app.seed.seed_all(session)`）。
当前迁移是单一初始迁移 `3559aa2b1e42_init_v2_schema_22_tables.py`（22 表，不迁移旧库，重建即可）。

## 数据模型（v2 二期 22 表）：结构 / 版本 / 值 / 实体 + 协同

权威设计见 `../数据库设计说明-v2.md`，评审意见见 `../数据库设计说明-v2-review.md`。

| 层 | 表 | 说明 |
| --- | --- | --- |
| 实体 | `platform` / `project` / `sub_project` / `vehicle_ref` / `user_account` / `attachment` | 平台、项目、子项目、竞品车型、用户、附件（附件挂 `revision_id`，升版克隆时 remap）。品牌不进表，是 `constants.BRANDS` 常量。 |
| 结构 | `structure_module` / `structure_row` / `structure_field` | 平台表格接口 JSON 落库：模块（含列定义 `columns`、分组 `group_keys`、分区字段 `section_fields`）/ 行（不同平台、不同悬架下行集合不同）/ 字段。字段带 `auto_label`、`auto_unit`（接口基线）与 `label_override`、`unit_override`（本地覆盖），同步不覆盖本地改动；`source` 由 `auto_label` 是否为空派生（local / external）。同步后本次未下发的旧行置 `is_active=false`（不删数据、不参与展示）；同一模块行名重复时自动补结构字段后缀。悬架方案、减振器类型由 `structure_row` 派生（`derive_schemes` / `derive_damper_types`）。种子使用 `app/seed_data/platform_fixture.json`（35 个模块：衬套/硬点/刚度/弹簧/稳定杆/轮胎/KC/阻尼…，`build_fixture.py` 可重新生成）。 |
| 版本 | `revision` / `revision_ref` | 每个作用域（`platform` / `project` / `sub_project` 目标定义）最多一条在编版本（`uq_revision_one_draft` 部分唯一索引，条件 `status IN ('draft','pending_review')`）；`status` ∈ `draft` / `pending_review` / `published`。`revision_ref` 是目标定义对开发策划的引用：`mode = pinned`（钉住，`ref_revision_id` 指向某个已发布项目版）或 `follow_latest`（跟随最新已发布），`last_seen_revision_id` 记上版冻结/上次见到的上游版本，用于 `stale` 提示；`CHECK (mode='pinned') = (ref_revision_id IS NOT NULL)`。 |
| 值 | `metric_value` / `form_value` / `form_row` / `vehicle_source` / `vehicle_part_choice` / `note` | 一律只挂 `revision_id`，带 `version` 乐观锁计数。`metric_value`：结构行指标格 `(row_id, field_key, dim_key)`。`form_value`：表单/逻辑域字段 `(form_key, sub_key, field_key)`，`form_key` 是逻辑域（`project.profile`、`platform.basic`、`platform.target.position`、`platform.sim.kc`…）不是页面名，页面只是视图配方（`views.py` + `form_key_for()`）。`form_row`：行结构数据 `(form_key, sub_key, row_key)` + `data JSON`（调校计划、项目清单、里程碑、体系文件行）。`vehicle_source`：来源车型（平台/子项目各挂各的版本）。`vehicle_part_choice`：车型选了哪个减振器/弹簧/轮胎（`(revision_id, sub_project_id, module_key, row_key)`）。`note`：`(note_key, row_key)` 软引用，`note_key = "{page_key}.{note_type}"`，同键 upsert。 |
| 权限 | `scope_member` | 作用域成员授权：`(scope_type, scope_id, user_id, role, domain_key)` 唯一；`role` ∈ `owner` / `editor` / `approver` / `viewer`，`domain_key=''` 表示整条作用域轨，否则限定到业务域（如 `planning.sub_project`）。子项目沿 `sub_project → project → platform` 链继承上级授权；`user_account.is_admin=true` 旁路全部检查。 |
| 审批 | `approval` | 审批单：挂 `revision_id`（可空，协作扩展用 `scope_type/scope_id`），`status` ∈ `pending` / `approved` / `rejected` / `cancelled`，记 `submitted_by/at`、`decided_by/at`、`reason`（升版原因）、`comment`、`decision_comment`。通过即发布该版本并自动克隆下一版草稿。 |
| 提醒 | `reminder_rule` / `notification` | `reminder_rule`：`(scope_type, scope_id, rule_type, target_key, offset_days, channel, enabled)`，`rule_type` ∈ `node_due`（项目里程碑/平台表单日期距今天数）/ `approval_pending`（待审批超时）/ `task_due`。`notification`：站内信 + outbox 同表，`channel` ∈ `inapp`/`email`/`im`，`status` ∈ `pending`/`sent`/`failed`；站内信入队即 `sent`，`email`/`im` 由 worker 投递，失败 `attempts+1`、`error` 记原因，`attempts>=3` 不再重试；`payload.dedupe_key` 去重；`read_at` 未读口径。 |
| 审计 | `audit_event` | 只追加流水：`event_type`（`revision.submitted/approved/rejected/cancelled/published/restored`、`member.*`、`approval.*` 等）、`actor_id`、`target_type/target_id`、`scope_type/scope_id`、`summary`、`payload`。 |

为什么不用"一页一张表"：需求文档写明字段来自平台表格接口、不同平台/悬架方案下行集合不同；
页面上的组件（目标定义表格等）以后也可能换。把它们写成列或按页面建表，接口或页面一变就要改表。
现在新增一个部件模块只影响同步数据，`structure_row` 多几行即可；换页面只改 `views.py` 的配方。

## 版本语义与审批流：草稿 → 审批中 → 已发布（自动开下一版草稿）

状态机（`services/versioning.py`）：

```
draft ──提交审批──▶ pending_review ──审批通过──▶ published（并自动克隆出 rev_no+1 的 draft）
  ▲                     │  ├──驳回（必填意见）──▶ draft
  └──────撤销提交───────┘  └──撤销（仅提交人或管理员）
published 只读快照；可 POST /revisions/{草稿id}/restore {from_revision_id} 把历史版内容写回当前草稿
```

- **每个作用域任何时刻最多一条草稿或审批中版本**（`require_draft`）：写接口（PUT/POST/PATCH 值类）
  在 `pending_review` 时返回 `409 REVISION_LOCKED`；对已发布版调写接口同样 409。`draft/current` 解析优先工作版（草稿或审批中），
  `latest` 解析最新已发布版；`GET ...?revision=<id>` 对已发布版照常返回 payload 且 `is_editable=false`。
- **提交审批**：`POST /revisions/{id}/submit` `{reason, comment}`。第 2 版起 `reason` 必填（缺 400 `REASON_REQUIRED`）。
  sub_project 目标定义提交时检查上游项目是否有已发布版（没有则 409 `UPSTREAM_NOT_PUBLISHED`），并把引用**冻结**为
  `pinned` 指向当前最新已发布项目版；同时建 `approval(pending)`、给审批人发通知（`approval.submitted`）、写审计。
- **审批通过**：`POST /approvals/{id}/approve` `{comment}`。`services/versioning.py::approve`：禁止自审（提交人本人审批 → 403 `SELF_APPROVAL_FORBIDDEN`）、
  发布该版本（`published_at`、冻结引用）、**自动克隆下一版草稿**（`_clone_row` 克隆全部值表与附件、value 版本重置 1）、
  通知提交人（`approval.approved`）、写审计 `revision.approved` / `revision.published`。返回 `{revision, next_draft, approval}`。
- **驳回**：`POST /approvals/{id}/reject` `{comment}`，意见必填（缺 400 `COMMENT_REQUIRED`），版本回 `draft`。
- **撤销提交**：`POST /revisions/{id}/cancel`，仅提交人或管理员，否则 403。
- **管理员直接发布**：`POST /revisions/{id}/publish` `{reason}` 仅 `is_admin`（否则 403 `ADMIN_ONLY`）；发布后同样自动开下一版草稿。
- **恢复历史版到草稿**：`POST /revisions/{草稿id}/restore` `{from_revision_id}`，历史版须为同作用域 `published`；清空草稿值表后
  从历史版克隆值、引用与备注，`based_on_revision_id=历史版id`；草稿处于审批中 → 409 `REVISION_LOCKED`；恢复自身/非发布版 → 400。
- **引用开发策划**：`PUT .../pages/{page_key}/pin` body `{ref_revision_id}`。传版本 id 钉住某个
  **已发布**项目版（钉草稿 400），传 `null` 回到跟随最新。
  - 子项目版本发布/提交时若引用为 `follow_latest`，把它**冻结**为 `pinned`。
  - 读取时现算生效版本，不写库；`ref_pin.stale` 表示上游开发策划已发新版而本页仍跟随/落后。

## 权限、乐观锁、通知、审计

- **权限（`services/authz.py`）**：`GET /api/v1/permissions?scope_type&scope_id` 返回当前用户在
  `scope_chain`（sub_project → project → platform）上的合并角色：`can_view / can_edit / can_submit / can_approve / can_manage / is_admin`。
  写接口：`authz.require_page_edit / require_edit / require_approve / require_manage`，无权限 403 `FORBIDDEN`。
  新项目创建时创建人自动成为 `owner`。成员管理 `GET/POST/DELETE /api/v1/members` 需 owner 或管理员。
- **乐观锁（`services/pageview.py`）**：`CellOut` / `FormValueIn` 带 `version`，`CellIn` / `FormBatchIn` 带 `version`、`CellBatchIn` 带 `force`。
  `write_cells` / `write_form`（`force=False`）先校验整批的 `version`：任一格与服务端当前版本不一致则整批不落库，
  返回 `409 {code: "STALE_VERSION", detail: ..., conflicts: [{row_id, field_key, dim_key, expected_version, current_version, updated_by, updated_at}]}`；
  `force=true` 跳过校验直接写。写入成功 `version+1`、`updated_by/updated_at` 记录。表单/单元格 `version` 不传则不做校验（兼容旧调用）。
- **通知（`services/notify.py`）**：`enqueue` 写 `notification`（站内信 `inapp` 入队即 `sent`；`email`/`im` 为 `pending` 等 worker）；
  `run_worker(session, sender=None, limit=50)` 投递（默认 sender 为 dry-run 记日志），失败 `attempts+1`、`status=failed`、`error` 记异常信息，
  `attempts>=3` 不再重试；`POST /api/v1/notifications/run-worker` 仅管理员。审批事件 `notify_submitted / notify_decided / notify_cancelled` 通知
  作用域审批人 / 提交人。`GET /api/v1/notifications?unread=true&limit=` 返回 `{items, unread}`；`POST /api/v1/notifications/{id}/read`、`POST /api/v1/notifications/read-all`。
- **提醒规则与扫描（`services/notify.py`）**：`GET/POST/PUT/DELETE /api/v1/reminders` CRUD；
  `POST /api/v1/reminders/scan`（仅管理员，可传 `{today}`）扫描启用规则：`node_due` 看项目里程碑 form_row（`planning.milestone` 的 `data[node].date_value`）
  与 `platform.basic` 表单日期、`approval_pending` 看 pending 超时、`task_due` 看调校计划/里程碑日期；命中即给作用域 owner 与审批人发 `reminder` 通知，
  `payload.dedupe_key` 保证同一 (用户, 事件, 对象, 日期) 不重复通知。
- **审计（`services/audit.py`）**：`log(session, event_type, actor, target_type, target_id, scope_type, scope_id, summary, payload)`；
  `GET /api/v1/audit?target_type=&target_id=&event_type=&actor_id=&limit=`，`GET /api/v1/revisions/{id}/audit` 返回该版本流水。
- **错误响应统一格式**（`app/errors.py` + `main.py` handler）：`{detail, code, ...extra}`，`code` 取值：
  `FORBIDDEN` / `NOT_FOUND` / `BAD_REQUEST` / `CONFLICT` / `REVISION_LOCKED` / `STALE_VERSION` / `UPSTREAM_NOT_PUBLISHED` /
  `REASON_REQUIRED` / `COMMENT_REQUIRED` / `SELF_APPROVAL_FORBIDDEN` / `ADMIN_ONLY`。

## 目录

```
app/
  constants.py       常量（阶段、节点、8 个平台页、团队角色、受控等级、指标类型、文件清单、品牌、逻辑域 form_key）
  views.py           页面配方（面板 = 模块 + 列角色 + 判定方向 + form_key）、scope_domains、平台 8 页与车型开发 2 页
  module_catalog.py  结构接口 → 行/字段；字段中文名与行名拼接规则
  errors.py          AppError / ForbiddenError / NotFoundError / BadRequestError / ConflictError / StaleVersionError
  models/            structure / versioning / value / project / refdata / access / notify / audit / base（22 表）
  services/
    formstore.py     form_value / form_row 通用读写（bool/list/数字编码）
    structure.py     接口 JSON 同步（columns / sectionFields / groupKeys / 旧行停用 / 行名去重）、本地字段补录、悬架方案/减振器派生
    pageview.py      页面装配、平台方案合成、看板派生、备注、乐观锁 write_cells/write_form
    versioning.py    草稿/审批中/发布/克隆/提交/通过/驳回/撤销/恢复历史/引用（follow_latest / pinned / 冻结 / stale）
    planning.py      开发策划读写（全部落 form_value / form_row）
    verdict.py       判定与 BDS 派生（纯函数）
    authz.py         角色与作用域链、权限汇总、成员管理
    approval.py      审批单输出与列表（status / scope / todo / mine / can_decide）
    notify.py        outbox 通知、worker 重试、提醒规则与扫描
    audit.py         审计流水
  api/               meta / structure / projects / pages / platforms / revisions / access
  seed_data/         platform_fixture.json（35 模块平台表格接口样例）、build_fixture.py
migrations/versions/ 单一初始迁移 3559aa2b1e42_init_v2_schema_22_tables.py（22 表）
tests/               47+8=55 条：pages / phase2 / planning / platform / revision_history / v2_semantics / verdict / versioning
```

## 接口一览

### 页面与版本

| 方法 | 路径 | 用途 |
| --- | --- | --- |
| GET | `/api/v1/platforms` | 平台列表 + 草稿/已发布/待审批版本号 |
| GET | `/api/v1/platforms/{id}/pages/{page_key}` | 8 个页面任一页的 payload（`?revision=current|latest|draft|<id>`） |
| PUT | `.../pages/{page_key}/cells` | 批量写指标格（`{items, force}`，带 `version` 乐观锁） |
| PUT | `.../pages/{page_key}/sources` | 参考车型 |
| PUT | `.../pages/{page_key}/form` | 表单值（`{items, force}`，按 `form_key_for(page_key, section_key)` 落 `form_value`） |
| POST | `.../compose-scheme` | 悬架方案 + 动力总成 → 平台方案文本 |
| POST | `.../notes` | 页面备注（`note` 表 upsert） |
| PUT | `.../pages/{page_key}/pin` | 引用开发策划：钉某个已发布项目版，`null` 取消钉住 |
| GET | `/api/v1/platforms/{id}/revisions`、`/api/v1/projects/{id}/revisions`、`/api/v1/sub-projects/{id}/revisions` | 版本列表（`rev_no` / `status` / `reason` / `is_editable`） |
| POST | `/api/v1/revisions/{id}/submit` | 提交审批（`{reason, comment}`；第 2 版起 reason 必填） |
| POST | `/api/v1/revisions/{id}/cancel` | 撤销提交（提交人或管理员） |
| POST | `/api/v1/revisions/{id}/approve` 等价入口 → `POST /api/v1/approvals/{id}/approve` | 审批通过 → 发布 + 自动开下一版草稿 |
| POST | `/api/v1/revisions/{id}/publish` | 管理员直接发布（普通用户 403 `ADMIN_ONLY`），发布后自动开下一版草稿 |
| POST | `/api/v1/revisions/{id}/draft` | 手动开下一版草稿（从当前最新已发布克隆） |
| POST | `/api/v1/revisions/{id}/restore` | 把某个已发布历史版恢复到当前草稿 `{from_revision_id}` |
| GET | `/api/v1/revisions/{id}/audit` | 该版本的审计流水 |
| GET | `/api/v1/sub-projects/{sid}/pages/{page_key}` | 目标定义页 payload |

### 审批 / 权限 / 通知 / 提醒 / 审计

| 方法 | 路径 | 用途 |
| --- | --- | --- |
| GET | `/api/v1/approvals?status=&scope_type=&scope_id=&todo=true&mine=true&limit=` | 审批单列表（`todo=true` 返回待我审批且 `can_decide=true`） |
| GET | `/api/v1/approvals/{id}`、`/api/v1/approvals/{id}/can_decide` | 审批单详情 / 当前用户能否裁决 |
| POST | `/api/v1/approvals/{id}/approve`、`/reject` | 通过（禁自审）/ 驳回（必填意见） |
| GET | `/api/v1/users` | 用户列表（假登录切换用） |
| GET / POST / DELETE | `/api/v1/members`（`DELETE /members/{id}`） | 作用域成员（owner/editor/approver/viewer + 域名） |
| GET | `/api/v1/permissions?scope_type=&scope_id=` | 当前用户合并权限 |
| GET / POST / PUT / DELETE | `/api/v1/reminders`（`PUT/DELETE /reminders/{id}`） | 提醒规则 CRUD |
| POST | `/api/v1/reminders/scan` | 管理员手动扫描到期提醒（幂等去重） |
| GET | `/api/v1/notifications?unread=true&limit=` | 通知列表 `{items, unread}` |
| POST | `/api/v1/notifications/{id}/read`、`/read-all`、`/run-worker` | 标记已读 / 全部已读 / 投递外部渠道（仅管理员） |
| GET | `/api/v1/audit?target_type=&target_id=&event_type=&actor_id=&limit=` | 审计流水 |

### 其它

| 方法 | 路径 | 用途 |
| --- | --- | --- |
| GET | `/api/v1/brands` | 品牌常量列表 |
| GET | `/api/v1/dashboard` | 车型看板（派生：悬架方案、部件配置、品牌名、节点、体系文件状态） |

假登录：所有接口用请求头 `X-User-Id`（工号 `employee_no`）认人，缺省 `10000`（管理员）。
种子用户：`10000` 管理员、`10086` 刘博（项目/平台编辑 + 项目审批人）、`10087` 平台主管（审批人 + 只读）。

设计说明见 `../数据库设计说明-v2.md`；早期总体方案见 `../VD系统重构设计与数据库方案.html`。