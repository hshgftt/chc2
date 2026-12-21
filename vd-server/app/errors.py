"""业务错误基类：路由层不写 try/except，统一在 main.py 转 JSON。

带 code 的错误给前端判断用（STALE_VERSION / FORBIDDEN / UPSTREAM_NOT_PUBLISHED ...）。
"""

from __future__ import annotations


class AppError(Exception):
    status_code = 400
    code = "BAD_REQUEST"
    default_detail = "请求不合法"

    def __init__(self, detail: str | None = None, *, code: str | None = None, extra: dict | None = None):
        super().__init__(detail or self.default_detail)
        self.detail = detail or self.default_detail
        if code:
            self.code = code
        self.extra = extra or {}

    def to_payload(self) -> dict:
        return {"detail": self.detail, "code": self.code, **self.extra}


class BadRequestError(AppError):
    status_code = 400
    code = "BAD_REQUEST"
    default_detail = "请求不合法"


class UnauthorizedError(AppError):
    status_code = 401
    code = "UNAUTHORIZED"
    default_detail = "未登录或用户不存在"


class ForbiddenError(AppError):
    status_code = 403
    code = "FORBIDDEN"
    default_detail = "没有操作权限"


class NotFoundError(AppError):
    status_code = 404
    code = "NOT_FOUND"
    default_detail = "资源不存在"


class ConflictError(AppError):
    status_code = 409
    code = "CONFLICT"
    default_detail = "当前状态不允许该操作"


class StaleVersionError(ConflictError):
    """乐观锁冲突：整批回滚，返回每个冲突格的期望版本/当前版本。"""

    code = "STALE_VERSION"
    default_detail = "数据已被其他人修改，请刷新后重试"

    def __init__(self, detail: str | None = None, conflicts: list[dict] | None = None):
        super().__init__(detail or self.default_detail, extra={"conflicts": conflicts or []})