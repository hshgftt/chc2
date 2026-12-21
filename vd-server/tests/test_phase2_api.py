"""二期能力测试：权限 403 / 审批流（提交锁写、禁自审、通过自动开草稿、驳回、撤销）/
乐观锁 409 整批回滚 / 恢复历史版 / 通知 outbox worker 重试 / 提醒扫描去重 / 审计 / 平台结构 fixture。

用独立项目 VD-P2 跑，避免影响其它测试文件依赖的 demo 项目草稿状态。
"""

import pytest
from sqlalchemy import select

ADMIN = {"X-User-Id": "10000"}
EDITOR = {"X-User-Id": "10086"}    # 刘博：编辑 + 审批人（用于自审拦截）
APPROVER = {"X-User-Id": "10087"}  # 平台主管：审批人 + 只读


def _cells_url(sub_id):
    return f"/api/v1/sub-projects/{sub_id}/pages/target-definition/cells"


def _cell_payload(row_id, value, version=None, dim="project"):
    item = {
        "row_id": row_id,
        "field_key": "target",
        "dim_key": dim,
        "value_form": "plain",
        "num_min": value,
        "num_max": value,
        "text_value": str(value),
    }
    if version is not None:
        item["version"] = version
    return item


def _row(page, row_key):
    return next(r for p in page["panels"] for r in p["rows"] if r["row_key"] == row_key)


@pytest.fixture(scope="module")
def p2(client, demo):
    platform_id = demo["project"]["platform_id"]
    resp = client.post(
        "/api/v1/projects",
        json={"code": "VD-P2", "name": "二期审批验证项目", "platform_id": platform_id, "sub_project_names": ["E9"]},
        headers=ADMIN,
    )
    assert resp.status_code == 201, resp.text
    project_id = resp.json()["project_id"]
    users = {u["employee_no"]: u for u in client.get("/api/v1/users").json()}

    for no, role in (("10086", "editor"), ("10086", "approver"), ("10087", "approver"), ("10087", "viewer")):
        r = client.post(
            "/api/v1/members",
            json={"scope_type": "project", "scope_id": project_id, "user_id": users[no]["id"], "role": role},
            headers=ADMIN,
        )
        assert r.status_code == 201, r.text

    planning = client.get(f"/api/v1/projects/{project_id}/planning", headers=EDITOR).json()
    sub = planning["sub_projects"][0]
    # 发布开发策划 V1（管理员直接发布 → 自动开 V2 草稿），作为目标定义的上游引用
    pub = client.post(
        f"/api/v1/revisions/{planning['revision']['id']}/publish", json={"reason": "首发"}, headers=ADMIN
    )
    assert pub.status_code == 200, pub.text
    target = client.get(f"/api/v1/sub-projects/{sub['id']}/pages/target-definition", headers=EDITOR).json()
    return {
        "project_id": project_id,
        "platform_id": platform_id,
        "sub_id": sub["id"],
        "target_rev": target["revision"],
        "users": users,
    }


# ------------------------------------------------------------------ fixture
def test_fixture_structure_has_full_modules(client):
    platforms = {p["code"]: p for p in client.get("/api/v1/platforms").json()}
    assert set(platforms) == {"FEA", "R0", "R1"}
    for code in ("FEA", "R1"):
        structure = client.get(f"/api/v1/platforms/{platforms[code]['id']}/structure").json()
        modules = {m["module_key"]: m["rows"] for m in structure["modules"]}
        assert len(modules) == 35, f"{code} 应同步 35 个结构模块，实际 {len(modules)}"
        assert {"kc", "bushingStiffness", "hardpoint", "damperCell", "spring", "stabilizer", "ptMountHardpoint", "tire"} <= set(modules)
        assert len(modules["kc"]) == 10, "KC 表 10 行"
        names = [r["name"] for r in modules["bushingStiffness"]]
        assert len(names) == len(set(names)) == 12, "行名必须唯一（重名自动补结构字段）"
        assert modules["hardpoint"], "硬点行来自 fixture"
        assert modules["damperCell"], "阻尼数据来自 fixture"
    # R0 用 detail 2：只有部分模块带行数据，结构同样已同步
    structure_r0 = client.get(f"/api/v1/platforms/{platforms['R0']['id']}/structure").json()
    modules_r0 = {m["module_key"]: m["rows"] for m in structure_r0["modules"]}
    assert len(modules_r0) >= 8 and {"kc", "bushingStiffness", "suspension", "tire"} <= set(modules_r0)
    assert len({r["name"] for r in modules_r0["bushingStiffness"]}) == len(modules_r0["bushingStiffness"])


# ------------------------------------------------------------------ 权限
def test_permission_matrix_and_member_management(client, p2):
    project_id = p2["project_id"]

    # 审批人 + 只读 → 不能编辑
    r = client.patch(f"/api/v1/projects/{project_id}/planning", json={"series": "越权"}, headers=APPROVER)
    assert r.status_code == 403 and r.json()["code"] == "FORBIDDEN"
    # 编辑可以写
    r = client.patch(f"/api/v1/projects/{project_id}/planning", json={"series": "合法编辑"}, headers=EDITOR)
    assert r.status_code == 200, r.text

    perm_editor = client.get(
        "/api/v1/permissions", params={"scope_type": "project", "scope_id": project_id}, headers=EDITOR
    ).json()
    assert perm_editor["can_edit"] is True and perm_editor["can_approve"] is True and perm_editor["is_admin"] is False
    perm_approver = client.get(
        "/api/v1/permissions", params={"scope_type": "project", "scope_id": project_id}, headers=APPROVER
    ).json()
    assert perm_approver["can_edit"] is False and perm_approver["can_approve"] is True

    # 子项目沿作用域链继承项目授权：编辑能读目标定义
    assert client.get(f"/api/v1/sub-projects/{p2['sub_id']}/pages/target-definition", headers=EDITOR).status_code == 200
    # 没有任何平台角色的用户（此处只把 10087 挂成平台 approver/viewer，见 seed）→ 平台页写 403
    # 注意：10086 在 seed 里被挂成所有平台的 editor，不能拿来验证平台 403
    r = client.put(
        f"/api/v1/platforms/{p2['platform_id']}/pages/platform-target/form",
        json={"items": [{"page_key": "platform-target", "section_key": "position", "field_key": "market_position", "value_text": "B"}]},
        headers=APPROVER,
    )
    assert r.status_code == 403 and r.json()["code"] == "FORBIDDEN"

    # 非 owner / 非管理员不能授权
    r = client.post(
        "/api/v1/members",
        json={"scope_type": "project", "scope_id": project_id, "user_id": p2["users"]["10087"]["id"], "role": "editor"},
        headers=EDITOR,
    )
    assert r.status_code == 403

    # owner(管理员) 授权 / 查看 / 撤销
    created = client.post(
        "/api/v1/members",
        json={
            "scope_type": "project",
            "scope_id": project_id,
            "user_id": p2["users"]["10087"]["id"],
            "role": "viewer",
            "domain_key": "project.profile",
        },
        headers=ADMIN,
    )
    assert created.status_code == 201, created.text
    member_id = created.json()["id"]
    members = client.get("/api/v1/members", params={"scope_type": "project", "scope_id": project_id}).json()
    assert any(m["id"] == member_id and m["user_name"] == "平台主管" for m in members)
    assert client.delete(f"/api/v1/members/{member_id}", headers=ADMIN).status_code == 204
    # 编辑不能删除成员
    target_member = next(m for m in members if m["role"] == "approver")
    assert client.delete(f"/api/v1/members/{target_member['id']}", headers=EDITOR).status_code == 403


# ------------------------------------------------------------------ 审批：提交
def test_submit_locks_writes_and_self_approval_forbidden(client, p2):
    sub_id = p2["sub_id"]
    rev_id = p2["target_rev"]["id"]

    r = client.post(f"/api/v1/revisions/{rev_id}/submit", json={"comment": "请审批"}, headers=EDITOR)
    assert r.status_code == 200, r.text
    body = r.json()
    approval = body["approval"]
    assert approval["status"] == "pending" and body["revision"]["status"] == "pending_review"

    # 审批中锁写
    page = client.get(f"/api/v1/sub-projects/{sub_id}/pages/target-definition", headers=EDITOR).json()
    row = _row(page, "subj_l1_comfort")
    w = client.put(_cells_url(sub_id), json={"items": [_cell_payload(row["row_id"], 1.0)]}, headers=EDITOR)
    assert w.status_code == 409 and w.json()["code"] == "REVISION_LOCKED"

    # 重复提交 / 已提交不能开草稿
    again = client.post(f"/api/v1/revisions/{rev_id}/submit", json={}, headers=EDITOR)
    assert again.status_code == 409

    # 自审拦截：提交人同时是审批人 → 403 SELF_APPROVAL_FORBIDDEN
    self_approve = client.post(f"/api/v1/approvals/{approval['id']}/approve", json={}, headers=EDITOR)
    assert self_approve.status_code == 403 and self_approve.json()["code"] == "SELF_APPROVAL_FORBIDDEN"

    # 审批人收到通知；待我审批可见且可裁决
    notifs = client.get("/api/v1/notifications", headers=APPROVER).json()
    assert any(n["event_type"] == "approval.submitted" for n in notifs["items"])
    todo = client.get("/api/v1/approvals", params={"todo": "true"}, headers=APPROVER).json()["items"]
    assert any(a["id"] == approval["id"] and a["can_decide"] for a in todo)

    # 提交时引用冻结为 pinned（上游开发策划 V1）
    page2 = client.get(f"/api/v1/sub-projects/{sub_id}/pages/target-definition", headers=EDITOR).json()
    assert page2["ref_pin"]["pinned"] is True and page2["ref_pin"]["rev_no"] == 1


# ------------------------------------------------------------------ 审批：通过
def test_approve_publishes_and_opens_next_draft(client, p2):
    sub_id = p2["sub_id"]
    rev_id = p2["target_rev"]["id"]

    pending = client.get(
        "/api/v1/approvals",
        params={"scope_type": "sub_project", "scope_id": sub_id, "status": "pending"},
        headers=APPROVER,
    ).json()["items"]
    approval_id = pending[0]["id"]

    r = client.post(f"/api/v1/approvals/{approval_id}/approve", json={"comment": "同意发布"}, headers=APPROVER)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["revision"]["status"] == "published" and body["revision"]["rev_no"] == 1
    assert body["next_draft"]["status"] == "draft" and body["next_draft"]["rev_no"] == 2

    # 新草稿可写
    page = client.get(f"/api/v1/sub-projects/{sub_id}/pages/target-definition", headers=EDITOR).json()
    assert page["revision"]["rev_no"] == 2 and page["revision"]["status"] == "draft"
    row = _row(page, "subj_l1_comfort")
    w = client.put(_cells_url(sub_id), json={"items": [_cell_payload(row["row_id"], 7.0)]}, headers=EDITOR)
    assert w.status_code == 200, w.text

    # 已发布版只读
    hist = client.get(
        f"/api/v1/sub-projects/{sub_id}/pages/target-definition", params={"revision": rev_id}, headers=EDITOR
    ).json()
    assert hist["revision"]["status"] == "published" and hist["revision"]["is_editable"] is False

    # 审批单重复处理 → 409
    again = client.post(f"/api/v1/approvals/{approval_id}/approve", json={}, headers=APPROVER)
    assert again.status_code == 409

    # 提交人收到通过通知
    notifs = client.get("/api/v1/notifications", headers=EDITOR).json()["items"]
    assert any(n["event_type"] == "approval.approved" for n in notifs)


# ------------------------------------------------------------------ 审批：驳回 / 撤销
def test_v2_submit_requires_reason_reject_requires_comment_and_cancel(client, p2):
    sub_id = p2["sub_id"]
    page = client.get(f"/api/v1/sub-projects/{sub_id}/pages/target-definition", headers=EDITOR).json()
    draft2 = page["revision"]["id"]
    assert page["revision"]["rev_no"] == 2

    # 第 2 版起不填升版原因 → 400
    r = client.post(f"/api/v1/revisions/{draft2}/submit", json={}, headers=EDITOR)
    assert r.status_code == 400 and r.json()["code"] == "REASON_REQUIRED"

    # 填原因提交
    r = client.post(f"/api/v1/revisions/{draft2}/submit", json={"reason": "调整舒适目标"}, headers=EDITOR)
    assert r.status_code == 200, r.text
    approval_id = r.json()["approval"]["id"]

    # 驳回不填意见 → 400
    r = client.post(f"/api/v1/approvals/{approval_id}/reject", json={}, headers=APPROVER)
    assert r.status_code == 400 and r.json()["code"] == "COMMENT_REQUIRED"

    # 驳回 → 退回草稿，可继续编辑
    r = client.post(f"/api/v1/approvals/{approval_id}/reject", json={"comment": "目标值依据不足"}, headers=APPROVER)
    assert r.status_code == 200 and r.json()["revision"]["status"] == "draft"
    notifs = client.get("/api/v1/notifications", headers=EDITOR).json()["items"]
    assert any(n["event_type"] == "approval.rejected" and "依据不足" in (n["body"] or "") for n in notifs)
    row = _row(client.get(f"/api/v1/sub-projects/{sub_id}/pages/target-definition", headers=EDITOR).json(), "subj_l1_comfort")
    w = client.put(_cells_url(sub_id), json={"items": [_cell_payload(row["row_id"], 7.2)]}, headers=EDITOR)
    assert w.status_code == 200

    # 撤销提交：非提交人且非管理员 → 403；提交人本人 → 200 退回草稿
    r = client.post(f"/api/v1/revisions/{draft2}/submit", json={"reason": "再提交"}, headers=EDITOR)
    assert r.status_code == 200
    assert client.post(f"/api/v1/revisions/{draft2}/cancel", headers=APPROVER).status_code == 403
    r = client.post(f"/api/v1/revisions/{draft2}/cancel", headers=EDITOR)
    assert r.status_code == 200 and r.json()["revision"]["status"] == "draft"

    # 审计留痕
    events = client.get(f"/api/v1/revisions/{draft2}/audit").json()["items"]
    event_types = {e["event_type"] for e in events}
    assert {"revision.submitted", "revision.rejected", "revision.cancelled"} <= event_types
    all_audit = client.get("/api/v1/audit", params={"target_type": "revision", "event_type": "revision.rejected"}).json()["items"]
    assert all_audit and all_audit[0]["actor_name"] == "平台主管"


# ------------------------------------------------------------------ 乐观锁
def test_optimistic_lock_409_rolls_back_and_force_overrides(client, p2):
    sub_id = p2["sub_id"]
    url = _cells_url(sub_id)
    page = client.get(f"/api/v1/sub-projects/{sub_id}/pages/target-definition", headers=EDITOR).json()
    row = _row(page, "subj_l1_comfort")
    other = _row(page, "subj_l1_handling")

    # 第一次写入 → version 在原有基础上 +1（前序测试可能已写过该格）
    existing = _row(page, "subj_l1_comfort")["values"].get("target|project")
    prev_v = existing["version"] if existing else 0
    r = client.put(url, json={"items": [_cell_payload(row["row_id"], 7.0)]}, headers=EDITOR)
    assert r.status_code == 200
    cell = _row(r.json(), "subj_l1_comfort")["values"]["target|project"]
    v1 = cell["version"]
    assert v1 == prev_v + 1 and cell["num_min"] == 7.0

    # 带正确版本写 → 200，版本递增
    r = client.put(url, json={"items": [_cell_payload(row["row_id"], 7.4, version=v1)]}, headers=EDITOR)
    assert r.status_code == 200, r.text
    cell = _row(r.json(), "subj_l1_comfort")["values"]["target|project"]
    v2 = cell["version"]
    assert v2 == v1 + 1 and cell["num_min"] == 7.4

    # 用旧版本写 → 409 STALE_VERSION，带 conflicts 明细
    r = client.put(url, json={"items": [_cell_payload(row["row_id"], 9.9, version=v1)]}, headers=EDITOR)
    assert r.status_code == 409
    body = r.json()
    assert body["code"] == "STALE_VERSION"
    conflict = body["conflicts"][0]
    assert conflict["expected_version"] == v1 and conflict["current_version"] == v2
    assert conflict["field_key"] == "target" and conflict["dim_key"] == "project"

    # 冲突批次里另一条正常格也不落库（整批回滚）
    r = client.put(
        url,
        json={
            "items": [
                _cell_payload(other["row_id"], 9.0),
                _cell_payload(row["row_id"], 8.8, version=v1),
            ]
        },
        headers=EDITOR,
    )
    assert r.status_code == 409
    page_after = client.get(f"/api/v1/sub-projects/{sub_id}/pages/target-definition", headers=EDITOR).json()
    assert _row(page_after, "subj_l1_comfort")["values"]["target|project"]["num_min"] == 7.4
    assert "target|project" not in _row(page_after, "subj_l1_handling")["values"]

    # force=True 可强制覆盖旧版本
    r = client.put(
        url,
        json={"items": [_cell_payload(row["row_id"], 8.0, version=v1)], "force": True},
        headers=EDITOR,
    )
    assert r.status_code == 200, r.text
    cell = _row(r.json(), "subj_l1_comfort")["values"]["target|project"]
    assert cell["num_min"] == 8.0

    # 表单接口也支持乐观锁：第一遍写后带旧版本写 → 409
    form_url = "/api/v1/platforms/{pid}/pages/platform-basic/form"
    # 平台 scope 上用管理员（owner/管理员旁路）验证
    plat_url = form_url.format(pid=p2["platform_id"])
    r1 = client.put(
        plat_url,
        json={"items": [{"page_key": "platform-basic", "section_key": "team", "field_key": "platform_director", "value_text": "陈总"}]},
        headers=ADMIN,
    )
    assert r1.status_code == 200, r1.text
    r2 = client.put(
        plat_url,
        json={"items": [{"page_key": "platform-basic", "section_key": "team", "field_key": "platform_director", "value_text": "李总", "version": 99}]},
        headers=ADMIN,
    )
    assert r2.status_code == 409 and r2.json()["code"] == "STALE_VERSION"


# ------------------------------------------------------------------ 恢复历史版
def test_restore_history_into_draft(client, p2):
    sub_id = p2["sub_id"]
    url = _cells_url(sub_id)
    revs = client.get(f"/api/v1/sub-projects/{sub_id}/revisions").json()
    hist = next((r for r in revs if r["status"] == "published"), None)
    draft = next((r for r in revs if r["status"] == "draft"), None)
    if hist is None or draft is None:
        pytest.skip("依赖前面审批通过产生的已发布版 + 自动新草稿")

    # 当前草稿先写入一个值（已发布 V1 当时没有任何格子）
    page = client.get(f"/api/v1/sub-projects/{sub_id}/pages/target-definition", headers=EDITOR).json()
    row = _row(page, "subj_l1_comfort")
    w = client.put(url, json={"items": [_cell_payload(row["row_id"], 8.0)]}, headers=EDITOR)
    assert w.status_code == 200
    assert _row(w.json(), "subj_l1_comfort")["values"]["target|project"]["num_min"] == 8.0

    # 恢复到已发布 V1 → 草稿内容与 V1 一致（格子被清掉）
    r = client.post(
        f"/api/v1/revisions/{draft['id']}/restore", json={"from_revision_id": hist["id"]}, headers=EDITOR
    )
    assert r.status_code == 200, r.text
    page2 = client.get(f"/api/v1/sub-projects/{sub_id}/pages/target-definition", headers=EDITOR).json()
    assert "target|project" not in _row(page2, "subj_l1_comfort")["values"]
    assert page2["revision"]["based_on_revision_id"] == hist["id"]
    # 已发布历史版内容本身保持不变（只读）
    hist_page = client.get(
        f"/api/v1/sub-projects/{sub_id}/pages/target-definition", params={"revision": hist["id"]}, headers=EDITOR
    ).json()
    assert hist_page["revision"]["is_editable"] is False

    # 不能恢复到草稿版本 / 不能恢复自身
    r = client.post(
        f"/api/v1/revisions/{draft['id']}/restore", json={"from_revision_id": draft["id"]}, headers=EDITOR
    )
    assert r.status_code == 400

    # 提交审批期间不允许恢复历史
    r = client.post(f"/api/v1/revisions/{draft['id']}/submit", json={"reason": "恢复后提交"}, headers=EDITOR)
    assert r.status_code == 200, r.text
    r = client.post(
        f"/api/v1/revisions/{draft['id']}/restore", json={"from_revision_id": hist["id"]}, headers=EDITOR
    )
    assert r.status_code == 409 and r.json()["code"] == "REVISION_LOCKED"
    assert client.post(f"/api/v1/revisions/{draft['id']}/cancel", headers=EDITOR).status_code == 200


# ------------------------------------------------------------------ 通知 worker / 提醒
def test_notification_worker_retry_and_reminder_scan(client, p2):
    from app.db import SessionLocal
    from app.models import Notification, UserAccount
    from app.services import notify as notify_svc

    project_id = p2["project_id"]

    # 管理员手动触发 worker 接口；非管理员 403
    res = client.post("/api/v1/notifications/run-worker", headers=ADMIN)
    assert res.status_code == 200
    assert client.post("/api/v1/notifications/run-worker", headers=EDITOR).status_code == 403

    # 直接测 outbox：站内信落库即 sent；email 走 worker；注入失败 sender → attempts 累加到 3 后不再重试
    with SessionLocal() as session:
        admin = session.execute(select(UserAccount).where(UserAccount.employee_no == "10000")).scalar_one()
        n = notify_svc.enqueue(
            session,
            user_id=admin.id,
            scope_type="project",
            scope_id=project_id,
            event_type="test.worker",
            title="投递成功测试",
            channel="email",
        )
        session.flush()
        nid = n.id
        session.commit()

        res_ok = notify_svc.run_worker(session, limit=50)
        session.commit()
        row = session.get(Notification, nid)
        assert res_ok["sent"] >= 1
        assert row.status == "sent" and row.attempts == 1 and row.sent_at is not None and row.error is None

        n2 = notify_svc.enqueue(
            session,
            user_id=admin.id,
            scope_type="project",
            scope_id=project_id,
            event_type="test.worker",
            title="重试测试",
            channel="email",
        )
        session.flush()
        nid2 = n2.id
        session.commit()

        def boom(_notification):
            raise RuntimeError("smtp down")

        r1 = notify_svc.run_worker(session, sender=boom, limit=50)
        session.commit()
        row2 = session.get(Notification, nid2)
        assert r1["failed"] >= 1
        assert row2.status == "failed" and row2.attempts == 1 and "smtp down" in (row2.error or "")

        notify_svc.run_worker(session, sender=boom, limit=50)
        notify_svc.run_worker(session, sender=boom, limit=50)
        session.commit()
        row2 = session.get(Notification, nid2)
        assert row2.status == "failed" and row2.attempts == 3

        # 达到重试上限后不再处理
        r_after = notify_svc.run_worker(session, sender=None, limit=50)
        assert r_after["processed"] == 0
        assert session.get(Notification, nid2).attempts == 3

    # 提醒规则：项目节点到期（sop 节点设一个 400 天内的日期）
    put = client.put(
        f"/api/v1/projects/{project_id}/planning/sub-projects/{p2['sub_id']}/milestones/sop",
        json={"state": "date", "date_value": "2027-03-01"},
        headers=EDITOR,
    )
    assert put.status_code == 200, put.text
    rule = client.post(
        "/api/v1/reminders",
        json={
            "scope_type": "project",
            "scope_id": project_id,
            "rule_type": "node_due",
            "target_key": "sop",
            "offset_days": 400,
            "channel": "inapp",
        },
        headers=ADMIN,
    )
    assert rule.status_code == 201, rule.text

    # 非管理员不能扫描
    assert client.post("/api/v1/reminders/scan", headers=EDITOR).status_code == 403
    scan1 = client.post("/api/v1/reminders/scan", headers=ADMIN)
    assert scan1.status_code == 200 and scan1.json()["created"] >= 1

    # 再扫一次：同一 (用户, 事件, dedupe_key) 不重复通知
    scan2 = client.post("/api/v1/reminders/scan", headers=ADMIN)
    assert scan2.json()["created"] == 0

    unread = client.get("/api/v1/notifications", params={"unread": "true"}, headers=ADMIN).json()["items"]
    reminder_notif = next(n for n in unread if n["event_type"] == "reminder")
    assert reminder_notif["payload"]["rule_type"] == "node_due"

    # 标记已读
    mark = client.post(f"/api/v1/notifications/{reminder_notif['id']}/read", headers=ADMIN)
    assert mark.status_code == 200 and mark.json()["read_at"]
    unread2 = client.get("/api/v1/notifications", params={"unread": "true"}, headers=ADMIN).json()["items"]
    assert all(n["id"] != reminder_notif["id"] for n in unread2)

    # 规则列表 / 停用 / 删除
    rules = client.get("/api/v1/reminders", params={"scope_type": "project", "scope_id": project_id}).json()
    rule_row = next(r for r in rules if r["id"] == rule.json()["id"])
    patched = client.put(f"/api/v1/reminders/{rule_row['id']}", json={"enabled": False}, headers=ADMIN)
    assert patched.status_code == 200 and patched.json()["enabled"] is False
    assert client.delete(f"/api/v1/reminders/{rule_row['id']}", headers=ADMIN).status_code == 204