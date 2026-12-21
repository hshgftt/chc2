"""form_value / form_row 的读写小工具：逻辑域 × 键值的统一入口。

所有"表单类"内容（开发策划、整车参数、平台基本信息、仿真方案…）都走这里，
不按页面建表。值的编码约定：
- 文本 → value_text；
- 数字 → value_text(原样字符串) + num_value(Numeric(18,6))；
- 布尔 → value_text '1'/'0'；
- 列表/字典 → value_text JSON 字符串。
"""

from __future__ import annotations

import json
from decimal import Decimal, InvalidOperation
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import FormRow, FormValue, new_id


# ------------------------------------------------------------------ 编码 / 解码
def _encode(value: Any) -> tuple[str | None, Decimal | None]:
    if value is None:
        return None, None
    if isinstance(value, bool):
        return ("1" if value else "0"), None
    if isinstance(value, (list, dict)):
        return json.dumps(value, ensure_ascii=False), None
    if isinstance(value, (int, float, Decimal)):
        text = str(value)
        try:
            return text, Decimal(text)
        except InvalidOperation:
            return text, None
    return str(value), None


def decode_num(row: FormValue | None) -> float | None:
    if row is None:
        return None
    if row.num_value is not None:
        return float(row.num_value)
    if row.value_text in (None, ""):
        return None
    try:
        return float(row.value_text)
    except (TypeError, ValueError):
        return None


def decode_text(row: FormValue | None) -> str | None:
    return None if row is None else row.value_text


def decode_bool(row: FormValue | None) -> bool | None:
    if row is None or row.value_text in (None, ""):
        return None
    return row.value_text in ("1", "true", "True", "yes")


def decode_list(row: FormValue | None) -> list:
    if row is None or not row.value_text:
        return []
    try:
        value = json.loads(row.value_text)
    except ValueError:
        return []
    return value if isinstance(value, list) else []


# ------------------------------------------------------------------ form_value
def get_form_values(
    session: Session, revision_id: str, form_key: str, sub_key: str = ""
) -> dict[str, FormValue]:
    rows = session.execute(
        select(FormValue).where(
            FormValue.revision_id == revision_id,
            FormValue.form_key == form_key,
            FormValue.sub_key == (sub_key or ""),
        )
    ).scalars()
    return {row.field_key: row for row in rows}


def set_form_values(
    session: Session,
    revision_id: str,
    form_key: str,
    sub_key: str,
    values: dict[str, Any],
    actor_id: str | None = None,
) -> int:
    """按 key upsert；传 None 表示清空（保留行，version+1）。"""
    if not values:
        return 0
    existing = get_form_values(session, revision_id, form_key, sub_key or "")
    written = 0
    for field_key, value in values.items():
        row = existing.get(field_key)
        text, num = _encode(value)
        if row is None:
            row = FormValue(
                id=new_id(),
                revision_id=revision_id,
                form_key=form_key,
                sub_key=sub_key or "",
                field_key=field_key,
                value_text=text,
                num_value=num,
                updated_by=actor_id,
            )
            session.add(row)
        else:
            if row.value_text != text or row.num_value != num:
                row.version = (row.version or 1) + 1
            row.value_text = text
            row.num_value = num
            row.updated_by = actor_id
        written += 1
    session.flush()
    return written


# ------------------------------------------------------------------ form_row
def list_form_rows(
    session: Session, revision_id: str, form_key: str, sub_key: str | None = None
) -> list[FormRow]:
    stmt = select(FormRow).where(FormRow.revision_id == revision_id, FormRow.form_key == form_key)
    if sub_key is not None:
        stmt = stmt.where(FormRow.sub_key == sub_key)
    return list(session.execute(stmt.order_by(FormRow.sort_no, FormRow.id)).scalars())


def get_form_row(
    session: Session, revision_id: str, form_key: str, sub_key: str, row_key: str
) -> FormRow | None:
    return session.execute(
        select(FormRow).where(
            FormRow.revision_id == revision_id,
            FormRow.form_key == form_key,
            FormRow.sub_key == (sub_key or ""),
            FormRow.row_key == row_key,
        )
    ).scalar_one_or_none()


def next_sort_no(session: Session, revision_id: str, form_key: str, sub_key: str = "") -> int:
    value = session.execute(
        select(func.max(FormRow.sort_no)).where(
            FormRow.revision_id == revision_id,
            FormRow.form_key == form_key,
            FormRow.sub_key == (sub_key or ""),
        )
    ).scalar_one_or_none()
    return (value if value is not None else -1) + 1


def upsert_form_row(
    session: Session,
    revision_id: str,
    form_key: str,
    sub_key: str,
    row_key: str,
    data: dict,
    sort_no: int = 0,
    actor_id: str | None = None,
) -> FormRow:
    row = get_form_row(session, revision_id, form_key, sub_key, row_key)
    if row is None:
        row = FormRow(
            id=new_id(),
            revision_id=revision_id,
            form_key=form_key,
            sub_key=sub_key or "",
            row_key=row_key,
            sort_no=sort_no,
            data=data,
            updated_by=actor_id,
        )
        session.add(row)
    else:
        row.data = data
        row.sort_no = sort_no
        row.version = (row.version or 1) + 1
        row.updated_by = actor_id
    session.flush()
    return row