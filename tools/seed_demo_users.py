"""创建演示用普通成员账号，并把引导账号提升为管理端。

仅在受控环境手工执行：

    docker exec -i ai-eval-platform-api-1 python - < tools/seed_demo_users.py

说明：
- 账号 user001…user010 默认使用随机生成口令（`DEMO_USER_PASSWORD` 可覆盖），
  执行后只打印一次；不再使用固定 ``123456``。
- 脚本幂等：已存在的用户名跳过；admin 已存在时只校正角色为 admin。
- 生产环境（`APP_ENV=production`）默认拒绝执行，需显式设置
  `ALLOW_DEMO_SEED=1`。
"""

from __future__ import annotations

import os
import secrets
import sys

from app.config import settings
from app.db import SessionLocal
from app.models import User
from app.security import hash_password

DEFAULT_COUNT = int(os.environ.get("DEMO_USER_COUNT", "10"))


def main() -> int:
    # 生产环境默认拒绝演示账号；显式设置 ALLOW_DEMO_SEED=1 才放行。
    if os.environ.get("APP_ENV", "").lower() == "production" and os.environ.get("ALLOW_DEMO_SEED") != "1":
        print("错误：生产环境默认拒绝创建演示账号；如确需执行，设置 ALLOW_DEMO_SEED=1", file=sys.stderr)
        return 1
    # 未显式提供密码时生成随机口令，不再使用固定弱口令；执行后只打印一次。
    password = os.environ.get("DEMO_USER_PASSWORD") or secrets.token_urlsafe(12)
    generated_password = not os.environ.get("DEMO_USER_PASSWORD")
    created: list[str] = []
    skipped: list[str] = []
    db = SessionLocal()
    try:
        admin = db.query(User).filter(User.username == settings.bootstrap_admin_username).first()
        if admin is not None and admin.role != "admin":
            admin.role = "admin"
            db.commit()
            print(f"promoted bootstrap account: {admin.username} -> admin")

        for index in range(1, DEFAULT_COUNT + 1):
            username = f"user{index:03d}"
            if db.query(User).filter(User.username == username).first():
                skipped.append(username)
                continue
            db.add(
                User(
                    username=username,
                    display_name=username,
                    password_hash=hash_password(password),
                    role="member",
                    must_change_password=False,
                )
            )
            created.append(username)
        db.commit()
    finally:
        db.close()

    print(f"created={len(created)} skipped={len(skipped)}")
    if created and generated_password:
        print(f"generated password: {password}")
    if created:
        print("new accounts:", ", ".join(created))
    if skipped:
        print("existing accounts:", ", ".join(skipped))
    return 0


if __name__ == "__main__":
    sys.exit(main())
