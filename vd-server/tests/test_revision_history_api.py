"""升版与引用：历史版能看不能改，引用能钉能解，钉草稿要被拦。"""

import pytest


@pytest.fixture(scope="module")
def platform_rev(client):
    """平台种子是 V1 草稿，未发布。返回 (platform_id, revisions)。"""
    platform = client.get("/api/v1/platforms").json()[0]
    revs = client.get(f"/api/v1/platforms/{platform['id']}/revisions").json()
    return platform, revs


def test_list_revisions_carries_status_and_reason(client, platform_rev):
    platform, revs = platform_rev
    assert revs
    for rev in revs:
        assert {"id", "rev_no", "status", "reason", "is_editable"} <= set(rev)
    draft = next(r for r in revs if r["status"] == "draft")
    assert draft["is_editable"] is True


def test_history_version_readable_but_locked(client, platform_rev):
    """升版后老版本必须还能打开（只读），且不能再写。"""
    platform, _ = platform_rev
    page_url = f"/api/v1/platforms/{platform['id']}/pages/platform-target"

    draft = client.get(f"{page_url}?revision=draft").json()["revision"]
    assert draft["status"] == "draft"

    published = client.post(
        f"/api/v1/revisions/{draft['id']}/publish", json={"reason": "平台目标首版归档"}
    )
    assert published.status_code == 200, published.text

    # 1) 历史版仍然可以读，且 is_editable=False
    history = client.get(f"{page_url}?revision={draft['id']}")
    assert history.status_code == 200, history.text
    body = history.json()
    assert body["revision"]["status"] == "published"
    assert body["revision"]["is_editable"] is False
    assert body["panels"], "历史版也要能渲染出内容"

    # 2) 历史版不能写
    resp = client.put(
        f"{page_url}/cells",
        json={"items": [{"row_id": "x", "field_key": "target", "dim_key": "platform", "value_form": "plain", "num_min": 1}]},
    )
    assert resp.status_code in (400, 409)

    # 3) 升版后能继续编辑：新草稿从归档版克隆
    new_draft = client.post(f"/api/v1/revisions/{draft['id']}/draft").json()
    assert new_draft["rev_no"] == draft["rev_no"] + 1
    assert new_draft["status"] == "draft"


def test_pin_and_unpin_project_reference(client, demo):
    """引用开发策划：能钉某个已发布版，也能取消钉住回到跟随最新。"""
    sub = demo["planning"]["sub_projects"][0]
    project_id = demo["project"]["id"]
    project_revs = client.get(f"/api/v1/projects/{project_id}/revisions").json()
    published = [r for r in project_revs if r["status"] != "draft"]
    draft = [r for r in project_revs if r["status"] == "draft"]
    assert published, "种子里项目应有已发布版"
    assert draft, "种子里项目应有草稿"

    pin_url = f"/api/v1/sub-projects/{sub['id']}/pages/target-definition/pin"

    # 钉草稿：拒绝（草稿随时变，不能当引用基线）
    bad = client.put(pin_url, json={"ref_revision_id": draft[0]["id"]})
    assert bad.status_code == 400

    # 钉已发布版
    ok = client.put(pin_url, json={"ref_revision_id": published[0]["id"]})
    assert ok.status_code == 200, ok.text
    assert ok.json()["ref_revision_id"] == published[0]["id"]

    page = client.get(f"/api/v1/sub-projects/{sub['id']}/pages/target-definition").json()
    assert page["ref_pin"]["pinned"] is True
    assert page["ref_pin"]["rev_no"] == published[0]["rev_no"]

    # 取消钉住 → 跟回最新已发布
    off = client.put(pin_url, json={"ref_revision_id": None})
    assert off.status_code == 200, off.text
    assert off.json()["ref_revision_id"] is None
    page = client.get(f"/api/v1/sub-projects/{sub['id']}/pages/target-definition").json()
    assert page["ref_pin"]["pinned"] is False
    assert page["ref_pin"]["rev_no"] == max(r["rev_no"] for r in published)

    # 还原成钉住：后续用例（test_versioning_api）依赖种子里的钉住状态
    restore = client.put(pin_url, json={"ref_revision_id": published[0]["id"]})
    assert restore.status_code == 200