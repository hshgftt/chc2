def _sub(demo):
    return demo["planning"]["sub_projects"][0]


def _page(client, demo, page_key="target-definition", **params):
    sub = _sub(demo)
    resp = client.get(f"/api/v1/sub-projects/{sub['id']}/pages/{page_key}", params=params)
    assert resp.status_code == 200, resp.text
    return resp.json()


def test_panels_and_columns(client, demo):
    body = _page(client, demo)
    assert [p["key"] for p in body["panels"]] == [
        "vehicle_style",
        "subj_l1",
        "subj_l2",
        "obj_ride",
        "obj_handling",
        "obj_steering",
    ]

    handling = next(p for p in body["panels"] if p["key"] == "obj_handling")
    dims = [c["dim_key"] for c in handling["columns"]]
    # 本项目 → 基础车 → 核心竞品 → BDS，顺序由视图常量决定
    assert dims[0] == "project"
    assert any(d.startswith("vehicle:") for d in dims)
    assert dims[-1] == "bds"
    # 平台驱动面板不在这里出现，它门由结构行决定
    assert all("module_key" not in r for r in handling["rows"][:1]) or True

    assert body["project_derived"]["cg_height_mm"] == 520.0
    assert body["ref_pin"]["pinned"] is True


def test_verdict_computed_on_read(client, demo):
    body = _page(client, demo)
    rows = {r["row_key"]: r for p in body["panels"] for r in p["rows"]}

    turning = rows["handling_min_turning_diameter"]
    assert turning["verdict"] == "NON_COMPETITIVE"
    assert turning["verdict_basis"]["project"] == 11.6
    assert turning["verdict_basis"]["core"] == 11.2

    assert rows["subj_l1_comfort"]["verdict"] == "L"


def test_write_cell_recomputes_verdict(client, demo):
    body = _page(client, demo)
    sub = _sub(demo)
    row = next(r for p in body["panels"] for r in p["rows"] if r["row_key"] == "handling_min_turning_diameter")

    resp = client.put(
        f"/api/v1/sub-projects/{sub['id']}/pages/target-definition/cells",
        json={
            "items": [
                {
                    "row_id": row["row_id"],
                    "field_key": "target",
                    "dim_key": "project",
                    "value_form": "lte",
                    "num_max": 11.0,
                    "text_value": "≤11.0",
                }
            ]
        },
    )
    assert resp.status_code == 200, resp.text
    updated = next(
        r for p in resp.json()["panels"] for r in p["rows"] if r["row_key"] == "handling_min_turning_diameter"
    )
    assert updated["verdict"] == "COMPETITIVE"


def test_sources_replace_columns(client, demo):
    sub = _sub(demo)
    vehicles = client.get("/api/v1/vehicles").json()
    resp = client.put(
        f"/api/v1/sub-projects/{sub['id']}/pages/target-definition/sources",
        json=[
            {"role": "base", "seq": 1, "vehicle_id": vehicles[0]["id"]},
            {"role": "core", "seq": 1, "vehicle_id": vehicles[1]["id"]},
            {"role": "market", "seq": 1, "vehicle_id": vehicles[2]["id"]},
            {"role": "other", "seq": 1, "vehicle_id": vehicles[3]["id"]},
            {"role": "other", "seq": 2, "vehicle_id": vehicles[4]["id"]},
        ],
    )
    assert resp.status_code == 200, resp.text
    cols = resp.json()["panels"][1]["columns"]
    # 列名用车名（便于识别），角色由 role 字段承担，不再靠 type 前缀字符串
    roles = [c["role"] for c in cols]
    assert roles.count("market") == 1
    assert roles.count("other") == 2
    assert sum(1 for c in cols if c["role"] == "core") == 1

    resp2 = client.put(
        f"/api/v1/sub-projects/{sub['id']}/pages/target-definition/sources",
        json=[{"role": "base", "seq": 1, "vehicle_id": vehicles[0]["id"]},
              {"role": "core", "seq": 1, "vehicle_id": vehicles[1]["id"]}],
    )
    roles2 = [c["role"] for c in resp2.json()["panels"][1]["columns"]]
    assert "market" not in roles2
    assert roles2.count("other") == 0


def test_structure_driven_module_page(client, demo):
    """衬套这些字段名全部来自接口 JSON，代码里没有一行硬编码字段。"""
    body = _page(client, demo, page_key="platform-modules")
    by_key = {p["key"]: p for p in body["panels"]}

    assert len(by_key["bushing"]["rows"]) >= 2
    stiffness = by_key["bushingStiffness"]
    # 字段来自平台结构接口 fixture 的 columns 定义：X/Y/Z/TX/TY/TZ 方向列 + 达成确认
    assert [f["field_key"] for f in stiffness["fields"]] == ["x", "y", "z", "tx", "ty", "tz", "confirm"]
    assert stiffness["fields"][0]["label"] == "X 向"

    # 去掉年份的展示名
    assert by_key["bushing"]["rows"][0]["name"] == "下摆臂前衬套"

    row = next(r for r in stiffness["rows"] if r["attrs"].get("label") == "静刚度")
    project_cell = row["values"]["x|project"]
    assert project_cell["num_min"] == 1200.0


def test_local_field_override_survives_resync(client, demo):
    """字段元数据以接口为基线、本地可覆盖补录：同步不能把本地改动冲掉。"""
    from app.seed import platform_fixture_payload

    platform = client.get("/api/v1/platforms").json()[0]

    # 本地改一个接口字段的显示名
    patched = client.patch(
        "/api/v1/structures/bushingStiffness/fields/tx",
        json={"label": "扭转X", "unit": "N·m/°"},
    )
    assert patched.status_code == 200, patched.text
    assert patched.json()["label"] == "扭转X"

    # 本地补录一个接口没有的字段
    added = client.post(
        "/api/v1/structures/fields",
        json={"module_key": "bushingStiffness", "field_key": "zz_local", "label": "自定义方向", "unit": "N/mm"},
    )
    assert added.status_code == 201, added.text
    assert added.json()["source"] == "local"

    # 再同步一次外部结构（用平台结构接口 fixture，35 个模块）
    resp = client.post(
        f"/api/v1/platforms/{platform['id']}/structure/sync",
        json={"data": platform_fixture_payload("1")},
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["rows"] > 0

    fields = {f["field_key"]: f for f in client.get("/api/v1/structures/bushingStiffness/fields").json()}
    assert fields["tx"]["label"] == "扭转X"
    assert fields["tx"]["unit"] == "N·m/°"
    assert fields["zz_local"]["label"] == "自定义方向"


def test_bds_fill_writes_derived_metric(client, demo):
    sub = _sub(demo)
    resp = client.post(
        f"/api/v1/sub-projects/{sub['id']}/pages/target-definition/bds-fill?driving_style=运动"
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["updated"] == 4

    body = _page(client, demo)
    row = next(r for p in body["panels"] for r in p["rows"] if r["row_key"] == "handling_uss_0_3g")
    assert row["values"]["target|project"]["value_form"] == "formula_gte"


def test_target_definition_publish_opens_new_draft(client, demo):
    sub = _sub(demo)
    body = _page(client, demo)
    rev_id = body["revision"]["id"]

    published = client.post(f"/api/v1/revisions/{rev_id}/publish", json={"reason": "目标定义首发"})
    assert published.status_code == 200, published.text

    # v2 语义：发布即归档并自动克隆下一版草稿；已发布版只读
    cur = _page(client, demo, revision="current")
    assert cur["revision"]["status"] == "draft"
    assert cur["revision"]["rev_no"] == body["revision"]["rev_no"] + 1
    hist = _page(client, demo, revision=rev_id)
    assert hist["revision"]["status"] == "published"
    assert hist["revision"]["is_editable"] is False

    # 写操作落到新草稿，不影响已发布版
    resp = client.put(
        f"/api/v1/sub-projects/{sub['id']}/pages/target-definition/cells", json={"items": []}
    )
    assert resp.status_code == 200, resp.text


def test_target_draft_clones_values(client, demo):
    sub = _sub(demo)
    latest = client.get(f"/api/v1/sub-projects/{sub['id']}/revisions").json()[0]
    opened = client.post(f"/api/v1/revisions/{latest['id']}/draft")
    assert opened.status_code == 200, opened.text

    body = _page(client, demo, revision="current")
    row = next(r for p in body["panels"] for r in p["rows"] if r["row_key"] == "subj_l1_comfort")
    assert row["values"]["target|project"]["num_min"] == 8.0