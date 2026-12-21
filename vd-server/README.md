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
& ".\.venv\Scripts\python.exe" -m pytest -q                 # 47 passed
& ".\.venv\Scripts\alembic.exe" upgrade head
& ".\.venv\Scripts\alembic.exe" revision --autogenerate -m "xxx"
```

重灌演示数据：停掉服务 → 删 `vd.db` → 再启动。

## 数据模型（v2 一期 17 表）：结构 / 版本 / 值 / 实体，不按页面建表

权威设计见 `../数据库设计说明-v2.md`，评审意见见 `../数据库设计说明-v2-review.md`。

| 层 | 表 | 说明 |
| --- | --- | --- |
| 实体 | `platform` / `project` / `sub_project` / `vehicle_ref` / `user_account` / `attachment` | 平台、项目、子项目、竞品车型、用户、附件（附件挂 `revision_id`，升版克隆时 remap）。品牌不进表，是 `constants.BRANDS` 常量。 |
| 结构 | `structure_module` / `structure_row` / `structure_field` | 平台表格接口 JSON 落库：模块（含列定义 `columns`、分组 `group_keys`、分区字段 `section_fields`）/ 行（不同平台、不同悬架下行集合不同）/ 字段。字段带 `auto_label`、`auto_unit`（接口基线）与 `label_override`、`unit_override`（本地覆盖），同步不覆盖本地改动；`source` 由 `auto_label` 是否为空派生（local / external）。悬架方案、减振器类型由 `structure_row` 派生（`derive_schemes` / `derive_damper_types`），不再单独建表。 |
| 版本 | `revision` / `revision_ref` | 每个作用域（`platform` / `project` / `sub_project` 目标定义）最多一条在编版本（`uq_revision_one_draft` 部分唯一索引，条件 `status IN ('draft','pending_review')`）；发布后只读，升版靠克隆。`revision_ref` 是目标定义对开发策划的引用：`mode = pinned`（钉住，`ref_revision_id` 指向某个已发布项目版）或 `follow_latest`（跟随最新已发布），`last_seen_revision_id` 记上版冻结/上次见到的上游版本，用于 `stale` 提示；`CHECK (mode='pinned') = (ref_revision_id IS NOT NULL)`。 |
| 值 | `metric_value` / `form_value` / `form_row` / `vehicle_source` / `vehicle_part_choice` / `note` | 一律只挂 `revision_id`，带 `version` 乐观锁计数。`metric_value`：结构行指标格 `(row_id, field_key, dim_key)`。`form_value`：表单/逻辑域字段 `(form_key, sub_key, field_key)`，`form_key` 是逻辑域（`project.profile`、`platform.basic`、`platform.target.position`、`platform.sim.kc`…）不是页面名，页面只是视图配方（`views.py` + `form_key_for()`）。`form_row`：行结构数据 `(form_key, sub_key, row_key)` + `data JSON`（调校计划、项目清单、里程碑、体系文件行）。`vehicle_source`：来源车型（平台/子项目各挂各的版本）。`vehicle_part_choice`：车型选了哪个减振器/弹簧/轮胎（`(revision_id, sub_project_id, module_key, row_key)`）。`note`：`(note_key, row_key)` 软引用，`note_key = "{page_key}.{note_type}"`，同键 upsert。 |

为什么不用"一页一张表"：需求文档写明字段来自平台表格接口、不同平台/悬架方案下行集合不同；
页面上的组件（目标定义表格等）以后也可能换。把它们写成列或按页面建表，接口或页面一变就要改表。
现在新增一个部件模块只影响同步数据，`structure_row` 多几行即可；换页面只改 `views.py` 的配方。

二期（文档已列、暂不实现）：`scope_member` / `approval` / `approval_step` / `reminder_rule` / `notification` / `audit_event`。

## 版本语义：历史版只读可看，升版即归档 + 克隆

- 每个作用域任何时刻最多一条 `draft`，写接口只认草稿（`require_draft`）：对已发布版调
  PUT/POST/PATCH 一律 409。`pending_review` 预留二期审批，同样不可写。
- **历史版能看不能改**：`GET ...?revision=<id>` 对已发布版照常返回 payload，`is_editable=false`。
- **升版 = 归档 + 克隆**：`POST /revisions/{id}/publish` 冻结草稿为 `published`；
  `POST /revisions/{id}/draft` 以它为基线克隆出 `rev_no+1` 的新草稿（6 张值表 + 附件行全部克隆，
  `attachment_id` 重映射）。
- **升版原因**：写进 `revision.reason`；第 2 版起必填（缺了 400），首发可空。
- **引用开发策划**：`PUT .../pages/{page_key}/pin` body `{ref_revision_id}`。传版本 id 钉住某个
  **已发布**项目版（钉草稿 400），传 `null` 回到跟随最新。
  - 子项目版本发布时若引用为 `follow_latest`，把它**冻结**为 `pinned` 指向当时最新的项目已发布版
    （`last_seen_revision_id` 记下）。
  - 升版克隆时引用**重置**为 `follow_latest`、`last_seen_revision_id` = 上一版冻结的版本；
    之后项目若又发了新版，读取时 `ref_pin.stale = true` 提示上游已更新，是否重新钉住由用户决定。
  - 读取时现算生效版本，不写库。

## 目录

```
app/
  constants.py       常量（阶段、节点、8 个平台页、团队角色、受控等级、指标类型、文件清单、品牌、逻辑域 form_key）
  views.py           页面配方（面板 = 模块 + 列角色 + 判定方向 + form_key），平台 8 页与车型开发 2 页
  module_catalog.py  结构接口 → 行/字段；字段中文名与行名拼接规则
  models/            structure / versioning / value / project / refdata / base（17 表）
  services/
    formstore.py     form_value / form_row 通用读写（bool/list/数字编码）
    structure.py     接口 JSON 同步、本地字段补录、悬架方案/减振器派生
    pageview.py      页面装配、平台方案合成、看板派生、备注
    versioning.py    草稿/发布/克隆/引用（follow_latest / pinned / 冻结 / stale）
    planning.py      开发策划读写（全部落 form_value / form_row）
    verdict.py       判定与 BDS 派生（纯函数）
  api/               meta / structure / projects / pages / platforms / revisions
migrations/versions/ 单一初始迁移 a69607b222fe_init_v2_phase1_schema.py（17 表）
```

## 接口一览（平台侧）

| 方法 | 路径 | 用途 |
| --- | --- | --- |
| GET | `/api/v1/brands` | 品牌常量列表 |
| GET | `/api/v1/platforms` | 平台列表 + 草稿/已发布版本号 |
| GET | `/api/v1/platforms/{id}/pages/{page_key}` | 8 个页面任一页的 payload |
| PUT | `.../pages/{page_key}/cells` | 批量写指标格（含受控等级 / 指标类型 / 截图 / 确认） |
| PUT | `.../pages/{page_key}/sources` | 参考车型 |
| PUT | `.../pages/{page_key}/form` | 表单值（按 `form_key_for(page_key, section_key)` 落 `form_value`） |
| POST | `.../compose-scheme` | 悬架方案 + 动力总成 → 平台方案文本 |
| POST | `.../notes` | 页面备注（`note` 表 upsert） |
| GET | `.../revisions` | 版本列表（`rev_no` / `status` / `reason` / `is_editable`） |
| POST | `/api/v1/revisions/{id}/publish` | 升版：草稿 → 已发布，第 2 版起 `reason` 必填 |
| POST | `/api/v1/revisions/{id}/draft` | 开下一版草稿，从上一版克隆 |
| PUT | `.../pages/{page_key}/pin` | 引用开发策划：钉某个已发布项目版，`null` 取消钉住 |
| GET | `/api/v1/dashboard` | 车型看板（派生：悬架方案、部件配置、品牌名、节点、体系文件状态） |

设计说明见 `../数据库设计说明-v2.md`；早期总体方案见 `../VD系统重构设计与数据库方案.html`。