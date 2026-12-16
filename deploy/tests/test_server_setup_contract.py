"""server-setup.sh 静态契约：不执行脚本、不触碰 Docker/systemd，只核对关键文本。

服务器初始化脚本此前没有任何测试（也不在 CI 的 bash -n 覆盖范围），生产安全默认值
（随机凭据、回环绑定、关闭文档）或存量补写逻辑回归只能在真实初始化时暴露。
本测试仅用标准库读取脚本文本，Windows 环境也可运行。
"""

from __future__ import annotations

import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SERVER_SETUP = ROOT / "deploy/server-setup.sh"


class ServerSetupStaticContractTest(unittest.TestCase):
    """只做静态文本断言，不执行 server-setup.sh。"""

    @classmethod
    def setUpClass(cls) -> None:
        cls.text = SERVER_SETUP.read_text(encoding="utf-8")

    def test_production_security_defaults(self) -> None:
        """新生成的 .env 必须默认生产模式、仅回环绑定、关闭 API 文档与非 HTTPS Cookie。"""
        for expected in (
            "APP_ENV=production",
            "API_BIND_HOST=127.0.0.1",
            "API_DOCS_ENABLED=false",
            "COOKIE_SECURE=false",
        ):
            self.assertIn(expected, self.text)

    def test_secrets_come_from_random_sources(self) -> None:
        """所有密钥/口令必须现场随机生成，禁止硬编码默认值。"""
        for expected in (
            "SECRET_KEY=$(openssl rand -hex 32)",
            "POSTGRES_PASSWORD=$(openssl rand -base64 18 | tr -d '/+=' | head -c 20)",
            "LIGHTRAG_API_KEY=$(openssl rand -hex 16)",
            "RUNNER_INTERNAL_TOKEN=$(openssl rand -hex 24)",
            'BOOTSTRAP_ADMIN_PASSWORD="Ae$(openssl rand -hex 8)9"',
            "os.urandom(32)",
            "openssl rand -base64 32 | tr '+/' '-_' | tr -d '\\n'",
            "缺少 python3 与 openssl，无法生成 KEY_ENCRYPTION_KEY",
        ):
            self.assertIn(expected, self.text, f"缺少随机凭据生成：{expected}")

    def test_env_file_references_generated_variables(self) -> None:
        """.env 写入模板必须引用变量而不是再次写入明文值。"""
        for name in (
            "SECRET_KEY",
            "POSTGRES_PASSWORD",
            "BOOTSTRAP_ADMIN_PASSWORD",
            "KEY_ENCRYPTION_KEY",
            "RUNNER_INTERNAL_TOKEN",
            "LIGHTRAG_API_KEY",
        ):
            self.assertIn(f"{name}=${name}", self.text, f".env 未引用变量 {name}")

    def test_env_file_permissions_restricted(self) -> None:
        """.env 含明文凭据，创建或补写后必须 chmod 600 且归属部署用户。"""
        self.assertIn('chmod 600 "$APP_DIR/.env"', self.text)
        self.assertIn('chown "$DEPLOY_USER:$DEPLOY_USER" "$APP_DIR/.env"', self.text)

    def test_existing_bind_host_only_backfilled_when_missing(self) -> None:
        """存量 .env 缺 API_BIND_HOST 才补写回环；已有值不得覆盖，非回环须告警。"""
        self.assertIn(
            "if ! grep -q '^API_BIND_HOST=' \"$APP_DIR/.env\"; then", self.text
        )
        self.assertIn(
            "elif ! grep -qE '^API_BIND_HOST=(127\\.0\\.0\\.1|::1|localhost)[[:space:]]*$'",
            self.text,
        )
        self.assertIn("警告：存量 .env 的 API_BIND_HOST 不是回环地址", self.text)
        # 不得用 sed 直接改写已有 API_BIND_HOST（那会擅自覆盖运维显式配置）。
        self.assertNotIn('sed -i "s|^API_BIND_HOST=', self.text)

    def test_existing_lightrag_key_preserved_unless_empty(self) -> None:
        """存量 LightRAG 内部口令仅在缺失或为空时补写，非空强值保留。"""
        self.assertIn(
            "if ! grep -q '^LIGHTRAG_API_KEY=.\\+' \"$APP_DIR/.env\"; then", self.text
        )


if __name__ == "__main__":  # pragma: no cover
    unittest.main()
