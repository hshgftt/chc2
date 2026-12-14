def test_health(client):
    assert client.get("/health").json()["status"] == "ok"


def test_planning_skeleton_is_complete(demo):
    planning = demo["planning"]
    assert len(planning["sub_projects"]) == 2
    sub = planning["sub_projects"][0]
    # 1 张工作阶段策划 + 6 张进程管控表
    assert len(sub["checklists"]) == 7
    assert len(sub["milestones"]) == 10
    assert sub["vehicle_param"]["cg_height_mm"] == 520.0


def test_profile_patch(client, demo):
    project_id = demo["project"]["id"]
    resp = client.patch(f"/api/v1/projects/{project_id}/planning", json={"driving_style": "舒适为主"})
    assert resp.status_code == 200, resp.text
    assert resp.json()["profile"]["driving_style"] == "舒适为主"


def test_vehicle_param_write(client, demo):
    project_id = demo["project"]["id"]
    sub_id = demo["planning"]["sub_projects"][0]["id"]
    resp = client.put(
        f"/api/v1/projects/{project_id}/planning/sub-projects/{sub_id}/vehicle-param",
        json={"front_axle_load_half_kg": 900},
    )
    assert resp.status_code == 200, resp.text
    param = resp.json()["sub_projects"][0]["vehicle_param"]
    assert param["front_axle_load_half_kg"] == 900.0
    # 未提交的字段保持原值（PATCH 语义，不是整包覆盖）
    assert param["wheelbase_mm"] == 2920.0


def test_assume_same(client, demo):
    sub = demo["planning"]["sub_projects"][0]
    other = demo["planning"]["sub_projects"][1]
    work_stage = next(c for c in sub["checklists"] if c["kind"] == "work_stage")
    resp = client.post(
        f"/api/v1/planning/checklists/{work_stage['id']}/assume-same",
        json={"item_codes": ["n_sim", "system_target"], "source_sub_project_id": other["id"]},
    )
    assert resp.status_code == 200, resp.text

    planning = client.get(f"/api/v1/projects/{demo['project']['id']}/planning").json()
    items = {i["item_code"]: i for i in planning["sub_projects"][0]["checklists"][0]["items"]}
    assert items["n_sim"]["state"] == "same"
    assert items["n_sim"]["ref_sub_project_id"] == other["id"]


def test_add_tuning_plan(client, demo):
    project_id = demo["project"]["id"]
    sub_id = demo["planning"]["sub_projects"][0]["id"]
    resp = client.post(
        f"/api/v1/projects/{project_id}/planning/sub-projects/{sub_id}/tuning-plans",
        json={"domain": "tire", "seq": 1, "result_kind": "borrow", "detail": {"front_tire_spec": "245/45R19"}},
    )
    assert resp.status_code == 201, resp.text
    planning = client.get(f"/api/v1/projects/{project_id}/planning").json()
    tires = [p for p in planning["sub_projects"][0]["tuning_plans"] if p["domain"] == "tire"]
    assert tires and tires[0]["detail"]["front_tire_spec"] == "245/45R19"


def test_milestone_three_states(client, demo):
    project_id = demo["project"]["id"]
    sub_id = demo["planning"]["sub_projects"][0]["id"]
    resp = client.put(
        f"/api/v1/projects/{project_id}/planning/sub-projects/{sub_id}/milestones/a_data",
        json={"state": "na"},
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["state"] == "na"

    bad = client.put(
        f"/api/v1/projects/{project_id}/planning/sub-projects/{sub_id}/milestones/a_data",
        json={"state": "whatever"},
    )
    assert bad.status_code == 400