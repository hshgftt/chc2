from __future__ import annotations

import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent


class Settings:
    """最小可用的配置对象。生产换 pydantic-settings 只需改这里。"""

    app_name: str = "VD 性能开发管理系统"
    api_prefix: str = "/api/v1"

    # SQLite 放在仓库目录，方便测试；切 PG 只改这一个环境变量
    # 例：postgresql+psycopg://vd:vd@127.0.0.1:5432/vd
    db_url: str = os.getenv(
        "VD_DB_URL",
        f"sqlite:///{(BASE_DIR / 'vd.db').as_posix()}",
    )

    # 开发态自动建表；生产一律走 alembic
    auto_create: bool = os.getenv("VD_AUTO_CREATE", "1") == "1"
    seed_demo: bool = os.getenv("VD_SEED_DEMO", "1") == "1"

    # 假登录：本轮不做 OA 单点，用请求头 X-User-Id 模拟当前用户
    default_user_employee_no: str = "10000"

    cors_origins: list[str] = ["http://localhost:5173", "http://127.0.0.1:5173"]


settings = Settings()