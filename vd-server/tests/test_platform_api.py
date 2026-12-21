"""平台开发：8 个页面 + 看板。重点是"结构驱动"，不是页面各自的表。"""

import pytest


@pytest.fixture(scope="module")
def platform(client):
    platforms = client.get("/api/v1/platforms").json()
    assert platforms, "种子数据里应有平台"
    return platforms[0]


def _page(client, platform, page_key):
    resp = client.get(f"/api/v1/platforms/{platform['id']}/pages/{page_key}")
    assert resp.status_code == 200, resp.text
    return resp.json()


def test_eight_pages_share_one_revision(client, platform):
    keys = [
        "platform-basic",
        "platform-target",
        "platform-system-parts",
        "platform-sim-basic",
        "platform-sim-ext",
        "platform-virtual-tuning",
        "platform-real-vehicle",
        "platform-docs",
    ]
    rev_ids = set()
    for key in keys:
        body = _page(client, platform, key)
        assert body["page_key"] == key
        assert body["platform"]["id"] == platform["id"]
        assert body["sub_project"] is None  # 平台页不属于任何子项目
        rev_ids.add(body["revision"]["id"])
    assert len(rev_ids) == 1, "8 个页面必须共用一条平台版本轨"


def test_basic_info_has_nodes_team_and_inputs(client, platform):
    body = _page(client, platform, "platform-basic")
    sections = {p["meta"]["section_key"]: p for p in body["panels"] if p["layout"] == "form"}
    assert {"nodes", "team", "input"} <= set(sections)
    assert len(sections["team"]["meta"]["fields"]) == 5  # 平台总监/研发经理/VD 主管/底盘主管/底盘经理
    assert sections["input"]["meta"]["values"]["suspension_scheme"].startswith("前")

    sources = next(p for p in body["panels"] if p["layout"] == "sources")
    assert sources["label"] == "参考车型"


def test_platform_target_governance_columns(client, platform):
    body = _page(client, platform, "platform-target")
    tables = [p for p in body["panels"] if p["layout"] == "metric_by_dim"]
    assert [t["key"] for t in tables] == ["subj_l1", "obj_ride", "obj_handling", "obj_steering"]

    for table in tables:
        cols = [c["field_key"] for c in table["row_columns"]]
        assert cols == ["control_level", "metric_scope"]
        assert table["row_columns"][0]["options"][0]["value"] == "A"  # 受控等级 A/B/C

    compare = next(p for p in body["panels"] if p["layout"] == "vehicle_compare")
    metrics = [m["key"] for m in compare["meta"]["metrics"]]
    assert "cg_height" in metrics
    assert compare["meta"]["advantage"]["cg_height"]["code"] in {"better", "worse", "even"}
    # 平台方案列是本页手填，不能来自车型库
    assert compare["meta"]["platform_dim"] == "platform"


def test_parts_page_rows_come_from_structure(client, platform):
    body = _page(client, platform, "platform-system-parts")
    panels = {p["key"]: p for p in body["panels"]}
    stiffness = panels["parts_bushingStiffness"]
    assert stiffness["rows"], "衬套静刚度行来自平台结构接口"
    names = [r["name"] for r in stiffness["rows"]]
    assert len(names) == len(set(names)), "行名必须唯一（对象 + 静/动刚度）"
    assert all("·" in n for n in names)

    # 接口 fixture 下发了 kc 模块，行不再为空
    assert panels["parts_kc"]["rows"], "kc 行来自平台结构接口 fixture"
    # 每个零部件面板都带「截图 + 主管确认」两列治理字段
    cols = [c["field_key"] for c in stiffness["row_columns"]]
    assert cols == ["evidence", "confirmed"]


def test_sim_scheme_is_generated_from_platform_scheme(client, platform):
    body = _page(client, platform, "platform-sim-basic")
    values = {p["meta"]["section_key"]: p["meta"]["values"] for p in body["panels"]}
    assert "单球头麦弗逊" in values["kc"]["scheme"]
    assert "模态" in values["modal"]["scheme"]

    ext = _page(client, platform, "platform-sim-ext")
    ext_values = {p["meta"]["section_key"]: p["meta"]["values"] for p in ext["panels"]}
    assert "弹簧" in ext_values["spring"]["scheme"]


def test_placeholders_keep_entry(client, platform):
    for key in ("platform-virtual-tuning", "platform-real-vehicle"):
        body = _page(client, platform, key)
        assert body["panels"][0]["layout"] == "placeholder"


def test_docs_list_waits_for_publish(client, platform):
    body = _page(client, platform, "platform-docs")
    docs = body["panels"][0]
    assert docs["layout"] == "docs"
    assert len(docs["meta"]["items"]) == 7
    # 种子故意不发布平台版本 → 体系文件全部未生成
    assert all(i["status"] == "missing" for i in docs["meta"]["items"])
    assert docs["meta"]["version"] is None


def test_dashboard_derives_from_projects(client):
    rows = client.get("/api/v1/dashboard").json()["rows"]
    assert rows
    row = rows[0]
    for key in (
        "suspension",
        "damper_config",
        "spring_config",
        "tire_config",
        "brand",
        "milestones",
        "doc_warning",
    ):
        assert key in row
    assert row["suspension"].startswith("前：")
    assert row["damper_config"] in {"普通减振器", "云辇C", "云辇A"}
    assert row["brand"] != "wangchao"  # 品牌显示中文名，不是编码
    assert row["doc_warning"] is True


def test_platform_write_goes_to_draft_only(client, platform):
    body = _page(client, platform, "platform-target")
    table = next(p for p in body["panels"] if p["key"] == "subj_l1")
    row = table["rows"][0]

    resp = client.put(
        f"/api/v1/platforms/{platform['id']}/pages/platform-target/cells",
        json={
            "items": [
                {
                    "row_id": row["row_id"],
                    "field_key": "target",
                    "dim_key": "platform",
                    "value_form": "plain",
                    "num_min": 8.6,
                    "num_max": 8.6,
                    "text_value": "8.6",
                }
            ]
        },
    )
    assert resp.status_code == 200, resp.text
    saved = next(r for p in resp.json()["panels"] if p["key"] == "subj_l1" for r in p["rows"] if r["row_id"] == row["row_id"])
    assert saved["values"]["target|platform"]["num_min"] == 8.6


