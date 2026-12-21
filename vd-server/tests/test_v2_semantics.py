"""v2 值层 / 引用语义回归（独立新建项目，不依赖 demo 项目状态）。

覆盖：
- 开发策划内容落 form_value / form_row 后读写一致（含升版克隆）；
- 目标定义引用开发策划：未钉住跟随最新已发布；上一版冻结的引用版本
  在新草稿里表现为 follow_latest + last_seen（stale 提示）；
- note 按 (note_key, row_key) upsert；
- 字典派生：品牌常量、悬架方案从结构行派生。
"""


def _sub(planning):
    return planning["sub_projects"][0]


def _open_page(client, sub_id, revision="current"):
    resp = client.get(f"/api/v1/sub-projects/{sub_id}/pages/target-definition", params={"revision": revision})
    assert resp.status_code == 200, resp.text
    return resp.json()


def test_v2_value_layer_and_reference_semantics(client):
    created = client.post(
        "/api/v1/projects",
        json={"code": "VD-V2-001", "name": "v2 语义验证", "sub_project_names": ["X1", "X2"]},
    )
    assert created.status_code == 201, created.text
    project_id = created.json()["project_id"]

    planning = client.get(f"/api/v1/projects/{project_id}/planning").json()
    sub = _sub(planning)
    assert len(sub["checklists"]) == 7 and len(sub["milestones"]) == 10
    assert sub["vehicle_param"] is None

    # 开发策划 22 字段 / 整车参数：form_value 落库，PATCH 语义
    patched = client.patch(f"/api/v1/projects/{project_id}/planning", json={"driving_style": "运动"})
    assert patched.status_code == 200, patched.text
    assert patched.json()["profile"]["driving_style"] == "运动"
    assert patched.json()["profile"]["perf_improve_directions"] == []

    param = client.put(
        f"/api/v1/projects/{project_id}/planning/sub-projects/{sub['id']}/vehicle-param",
        json={"cg_height_mm": 510, "track_width_text": "1600±10mm"},
    )
    assert param.status_code == 200, param.text
    vp = param.json()["sub_projects"][0]["vehicle_param"]
    assert vp["cg_height_mm"] == 510.0
    assert vp["track_width_text"] == "1600±10mm"

    # 发布项目 V1（首发版不需要原因）
    project_revs = client.get(f"/api/v1/projects/{project_id}/revisions").json()
    project_draft_id = project_revs[0]["id"]
    pub1 = client.post(f"/api/v1/revisions/{project_draft_id}/publish", json={"reason": None})
    assert pub1.status_code == 200, pub1.text
    v1_id = pub1.json()["id"]

    # 目标定义：未钉住 → 跟随最新已发布（项目 V1），派生值来自开发策划
    page = _open_page(client, sub["id"])
    assert page["ref_pin"]["pinned"] is False
    assert page["ref_pin"]["revision_id"] == v1_id
    assert page["ref_pin"]["stale"] is False
    assert page["project_derived"]["cg_height_mm"] == 510.0

    # 项目升版到 V2：目标定义草稿自动跟随到 V2（读取现算，读取不写库）
    new_project_draft = client.post(f"/api/v1/revisions/{v1_id}/draft")
    assert new_project_draft.status_code == 200, new_project_draft.text
    client.patch(f"/api/v1/projects/{project_id}/planning", json={"driving_style": "舒适"})
    pub2 = client.post(
        f"/api/v1/revisions/{new_project_draft.json()['id']}/publish", json={"reason": "调整驾驶风格"}
    )
    assert pub2.status_code == 200, pub2.text
    v2_id = pub2.json()["id"]

    page = _open_page(client, sub["id"])
    assert page["ref_pin"]["pinned"] is False
    assert page["ref_pin"]["revision_id"] == v2_id

    # 钉住 V1 → 目标定义发布时冻结在 V1
    pinned = client.put(
        f"/api/v1/sub-projects/{sub['id']}/pages/target-definition/pin", json={"ref_revision_id": v1_id}
    )
    assert pinned.status_code == 200 and pinned.json()["ref_revision_id"] == v1_id
    page = _open_page(client, sub["id"])
    assert page["ref_pin"]["pinned"] is True and page["ref_pin"]["rev_no"] == 1

    target_rev_id = page["revision"]["id"]
    target_pub = client.post(f"/api/v1/revisions/{target_rev_id}/publish", json={"reason": None})
    assert target_pub.status_code == 200, target_pub.text

    # 升版后的目标定义草稿：引用重置为 follow_latest，last_seen 记下 V1 → 跟随到 V2 且提示上游已更新
    opened = client.post(f"/api/v1/revisions/{target_rev_id}/draft")
    assert opened.status_code == 200, opened.text
    page = _open_page(client, sub["id"], revision="current")
    assert page["revision"]["rev_no"] == 2
    assert page["ref_pin"]["pinned"] is False
    assert page["ref_pin"]["revision_id"] == v2_id
    assert page["ref_pin"]["stale"] is True

    # note 按 (note_key, row_key) upsert：同键再写不新增行
    note_body = {"page_key": "target-definition", "note_type": "summary", "content": "第一版备注"}
    first = client.post(f"/api/v1/sub-projects/{sub['id']}/pages/target-definition/notes", json=note_body)
    assert first.status_code == 201, first.text
    client.post(
        f"/api/v1/sub-projects/{sub['id']}/pages/target-definition/notes",
        json={**note_body, "content": "改过的备注"},
    )
    page = _open_page(client, sub["id"], revision="current")
    assert len(page["notes"]) == 1
    assert page["notes"][0]["note_type"] == "summary"
    assert page["notes"][0]["content"] == "改过的备注"


def test_brand_and_scheme_are_derived_not_tables(client):
    brands = client.get("/api/v1/brands").json()
    assert len(brands) == 5 and brands[0]["code"] == "wangchao"

    platform = client.get("/api/v1/platforms").json()[0]
    schemes = client.get(f"/api/v1/platforms/{platform['id']}/schemes", params={"domain": "suspension"}).json()
    assert {s["category"] for s in schemes} >= {"前悬架", "后悬架"}
    dampers = client.get(f"/api/v1/platforms/{platform['id']}/damper-types").json()
    assert {d["damper_type"] for d in dampers} == {"普通减振器", "云辇C", "云辇A"}  # 来自平台结构 fixture 的 damper 行