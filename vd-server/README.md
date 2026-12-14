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
& ".\.venv\Scripts\python.exe" -m pytest -q                 # 42 passed
& ".\.venv\Scripts\alembic.exe" upgrade head
& ".\.venv\Scripts\alembic.exe" revision --autogenerate -m "xxx"
```

重灌演示数据：停掉服务 → 删 `vd.db` → 再启动。

## 数据模型：三层，不按页面建表

| 层 | 表 | 说明 |
| --- | --- | --- |
| 结构层 | `structure_snapshot` / `structure_row` / `structure_field` | 平台表格接口 JSON 落库：有哪些模块、每模块有哪些行（衬套/硬点/弹簧…）、每行有哪些字段。字段带 `auto_label`（接口基线）与 `label_zh`/`unit`（本地覆盖），同步接口不覆盖本地改动。行名由 `module_catalog.row_name` 拼（「下摆臂前衬套 · 静刚度」）。 |
| 值层 | `metric_value` / `page_form_value` / `vehicle_source` / `vehicle_part_choice` / `page_note` | 一律只挂 `revision_id`。指标值键 `(row_id, field_key, dim_key)`；表单值键 `(page_key, section_key, field_key)`；来源车型 `sub_project_id IS NULL` 即平台级；部件配置用 `(module_key, row_id)` 引用结构行。 |
| 版本层 | `revision` / `revision_ref_pin` | 两条轨：`scope_type=platform`（平台 8 页共用）与 `sub_target`（子项目目标）。草稿可改，发布后只读；升版靠克隆，所以"信息变更只能升版"是结构保证的。 |

为什么不用"一页一张表"：需求文档已经写明字段来自平台表格接口、且不同平台 / 不同
悬架方案下行集合不同。把它们写成列，接口一变就要改表 + 改接口 + 改前端。现在
新增一个部件模块（例如缓冲体）只影响种子数据，`structure_row` 多几行即可。

平台作用域的两个特例：

- 平台级没有子项目 → `vehicle_source.sub_project_id` 允许 NULL。
- 车型"选了哪个减振器/弹簧/轮胎" → `vehicle_part_choice(module_key, row_id)`，
  看板直接按 module 归并成一句人话，不加列。

## 版本语义：历史版只读可看，升版即归档 + 克隆

- 每个作用域（平台 / 项目 / 子项目目标）任何时刻最多一条 `draft`，写接口只认草稿：
  对 `published`/`superseded` 调 PUT/POST 一律 409。
- **历史版能看不能改**：`GET ...?revision=<id>` 对已发布版照常返回 payload，
  `is_editable=false`；保存入口在服务层被判 409 拦下，不需要在库里做"另一套只读表"。
- **升版 = 归档 + 克隆**：`POST /revisions/{id}/publish` 把当前草稿冻结为 `published`
  （旧 `published` 变 `superseded`），随后 `POST /revisions/{id}/draft` 以它为基线克隆出
  `rev_no+1` 的新草稿（内容、引用钉一起复制），用户升完版可以直接接着改。
- **升版原因**：写进 `revision.reason`；第 2 版起必填（缺了返回 400），首发可空。
  历史版页面显示该版原因，等于给这条快照留了"为什么改"。
- **引用开发策划可钉可解**：`PUT .../pages/{page_key}/pin` body `{ref_revision_id}`；
  传版本 id 钉住某个**已发布**项目版（钉草稿 400），传 `null` 回到"跟随最新已发布"。
  钉的是当前草稿，所以升版时随克隆带过去；找不到钉行就自动跟随最新。

## 目录

```
app/
  constants.py       常量（阶段、节点、8 个平台页、团队角色、受控等级、指标类型、文件清单、零部件模块）
  views.py           页面配方（面板 = 模块 + 列角色 + 判定方向），平台 8 页在这里
  module_catalog.py  结构接口 → 行/字段；字段中文名与行名拼接规则
  models/            structure / value / versioning / project / planning / refdata
  services/
    structure.py     接口 JSON 同步、本地字段补录
    pageview.py      页面装配、平台方案合成、看板派生
    versioning.py    草稿/发布/克隆/引用钉（平台 scope 与子项目 scope 共用克隆逻辑）
    planning.py      开发策划读写
    verdict.py       判定与 BDS 派生（纯函数）
  api/               meta / structure / projects / pages / platforms / revisions
```

## 接口一览（平台侧）

| 方法 | 路径 | 用途 |
| --- | --- | --- |
| GET | `/api/v1/platforms` | 平台列表 + 草稿/已发布版本号 |
| GET | `/api/v1/platforms/{id}/pages/{page_key}` | 8 个页面任一页的 payload |
| PUT | `.../pages/{page_key}/cells` | 批量写指标格（含受控等级 / 指标类型 / 截图 / 确认） |
| PUT | `.../pages/{page_key}/sources` | 参考车型（平台级，`sub_project_id` 为空） |
| PUT | `.../pages/{page_key}/form` | 表单值（节点 / 团队 / 输入 / 方案 / 原则） |
| POST | `.../compose-scheme` | 悬架方案 + 动力总成 → 平台方案文本 |
| POST | `.../notes` | 页面备注 |
| GET | `.../revisions` | 版本列表（`rev_no` / `status` / `reason` / `is_editable`） |
| POST | `/api/v1/revisions/{id}/publish` | 升版：草稿 → 已发布，第 2 版起 `reason` 必填 |
| POST | `/api/v1/revisions/{id}/draft` | 开下一版草稿（升版后自动调用），从上一版克隆 |
| PUT | `.../pages/{page_key}/pin` | 引用开发策划：钉某个已发布项目版，`null` 取消钉住 |
| GET | `/api/v1/dashboard` | 车型看板（派生：悬架方案、部件配置、品牌名、节点、体系文件状态） |

设计说明见 `../VD系统重构设计与数据库方案.html`（平台开发章节尚未补进那篇 HTML）。