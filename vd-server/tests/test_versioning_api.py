"""版本与不可变性测试。这是原系统最容易出事的一块，单独列。"""


def test_project_has_v1_published_and_v2_draft(demo):
    rev = demo["planning"]["revision"]
    assert rev["rev_no"] == 2
    assert rev["status"] == "draft"
    assert rev["is_editable"] is True


def test_read_published_version_is_readonly(client, demo):
    project_id = demo["project"]["id"]
    body = client.get(f"/api/v1/projects/{project_id}/planning?revision=latest").json()
    assert body["revision"]["status"] == "published"
    assert body["revision"]["is_editable"] is False


def test_publish_requires_reason_from_v2(client, demo):
    project_id = demo["project"]["id"]
    draft_id = demo["planning"]["revision"]["id"]
    resp = client.post(f"/api/v1/revisions/{draft_id}/publish", json={})
    assert resp.status_code == 400

    ok = client.post(f"/api/v1/revisions/{draft_id}/publish", json={"reason": "调整驾驶风格定位"})
    assert ok.status_code == 200, ok.text
    assert ok.json()["status"] == "published"


def test_published_version_is_immutable(client, demo):
    """发布后自动开新草稿：写操作进入新草稿，归档版只读、不被修改。"""
    import pytest

    from app.db import SessionLocal
    from app.services import versioning as vs

    project_id = demo["project"]["id"]
    published = client.get(f"/api/v1/projects/{project_id}/planning?revision=latest").json()
    before = published["profile"]["driving_style"]
    pub_rev_no = published["revision"]["rev_no"]
    pub_rev_id = published["revision"]["id"]

    resp = client.patch(f"/api/v1/projects/{project_id}/planning", json={"driving_style": "试图修改归档"})
    assert resp.status_code == 200, resp.text
    assert resp.json()["revision"]["status"] == "draft"
    assert resp.json()["revision"]["rev_no"] == pub_rev_no + 1

    after = client.get(f"/api/v1/projects/{project_id}/planning?revision=latest").json()
    assert after["profile"]["driving_style"] == before

    # 服务层：显式指定已发布版本 id 做写校验 → RevisionLocked(409)
    with SessionLocal() as session:
        with pytest.raises(vs.RevisionLocked):
            vs.require_draft(session, "project", project_id, pub_rev_id)


def test_new_draft_clones_published_content(client, demo):
    """开新草稿 = 复制最新已发布版内容，用户感觉不到"建草稿"这一步。"""
    project_id = demo["project"]["id"]
    published = client.get(f"/api/v1/projects/{project_id}/planning?revision=latest").json()

    # 归档版上开草稿（已存在则直接返回）
    opened = client.post(f"/api/v1/revisions/{published['revision']['id']}/draft")
    assert opened.status_code == 200, opened.text

    draft = client.get(f"/api/v1/projects/{project_id}/planning?revision=current").json()
    assert draft["revision"]["status"] == "draft"
    assert draft["revision"]["rev_no"] == published["revision"]["rev_no"] + 1
    # 子项目、整车参数、清单都完整克隆
    assert len(draft["sub_projects"]) == len(published["sub_projects"])
    assert draft["sub_projects"][0]["vehicle_param"]["wheelbase_mm"] == 2920.0
    assert len(draft["sub_projects"][0]["checklists"]) == 7

    # 改草稿不影响归档版
    client.patch(f"/api/v1/projects/{project_id}/planning", json={"series": "唐"})
    still = client.get(f"/api/v1/projects/{project_id}/planning?revision=latest").json()
    assert still["profile"]["series"] != "唐"


def test_target_definition_pins_reference_version(client, demo):
    sub = demo["planning"]["sub_projects"][0]
    resp = client.get(f"/api/v1/sub-projects/{sub['id']}/pages/target-definition")
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["ref_pin"]["pinned"] is True
    rev = body["revision"]
    assert rev["rev_no"] >= 1 and rev["status"] == "draft"

    # 引用钉的是 V1，不会因为后来出了 V2 而漂移
    revisions = client.get(f"/api/v1/projects/{demo['project']['id']}/revisions").json()
    pinned = next(r for r in revisions if r["id"] == body["ref_pin"]["revision_id"])
    assert pinned["rev_no"] == 1
    assert pinned["status"] in {"published", "superseded"}


def test_target_definition_publish_blocks_writes(client, demo):
    """目标定义的发布在 test_pages_api 里覆盖；这里只校验读已发布版是只读。"""
    sub = demo["planning"]["sub_projects"][0]
    body = client.get(f"/api/v1/sub-projects/{sub['id']}/pages/target-definition?revision=latest").json()
    assert body["revision"]["status"] in {"published", "superseded"}
    assert body["revision"]["is_editable"] is False