from __future__ import annotations

from collections.abc import Iterator

from fastapi import Depends, Header, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import settings
from app.db import get_session
from app.models import UserAccount


def session_dep() -> Iterator[Session]:
    yield from get_session()


def get_actor(
    session: Session = Depends(session_dep),
    x_user_id: str | None = Header(default=None, alias="X-User-Id"),
) -> UserAccount:
    """假登录：请求头 X-User-Id 传工号，缺省用种子管理员。

    接 OA 单点只需把这里换成 JWT 解析，业务层签名不变。
    """
    employee_no = x_user_id or settings.default_user_employee_no
    user = session.execute(
        select(UserAccount).where(UserAccount.employee_no == employee_no)
    ).scalar_one_or_none()
    if user is None:
        raise HTTPException(status_code=401, detail="当前用户未注册")
    return user