"""编排一致性守卫：删服务时要连引用一起删。

`docker compose` 遇到悬空的 `depends_on` 会直接判定整个项目非法
（``service "worker" depends on undefined service "stress"``），
而这种错误只有在部署机执行 `docker compose config` 时才暴露。
本测试在 CI 阶段就把这类引用问题拦下来。

PyYAML 不可用时跳过，不阻塞流水线。
"""

from __future__ import annotations

import re
import unittest
from pathlib import Path

try:
    import yaml
except ImportError:  # pragma: no cover - 仅缺少可选依赖时走到
    yaml = None  # type: ignore[assignment]

ROOT = Path(__file__).resolve().parents[2]
COMPOSE = ROOT / "docker-compose.yml"
ENV_EXAMPLE = ROOT / ".env.example"

# 当前编排中的全部服务；新增/删除服务时同步更新本清单与日志上限契约。
EXPECTED_SERVICES = frozenset(
    {"postgres", "redis", "api", "media-mcp", "runner", "worker", "web", "https", "lightrag"}
)


def _extract_service_blocks(text: str) -> dict[str, str]:
    """按两空格缩进切出 services 下各服务的原始文本块（纯标准库，不依赖 PyYAML）。"""
    blocks: dict[str, str] = {}
    in_services = False
    current: str | None = None
    buf: list[str] = []
    for line in text.splitlines():
        if not in_services:
            if line.rstrip() == "services:":
                in_services = True
            continue
        # 顶格出现新的顶层键（如 volumes:/networks:）即 services 段结束。
        if line and not line.startswith(" "):
            if current is not None:
                blocks[current] = "\n".join(buf)
            break
        match = re.match(r"^  ([A-Za-z0-9_-]+):\s*$", line)
        if match:
            if current is not None:
                blocks[current] = "\n".join(buf)
            current = match.group(1)
            buf = [line]
        elif current is not None:
            buf.append(line)
    else:
        if current is not None:
            blocks[current] = "\n".join(buf)
    return blocks


def _service_field(block: str, key: str) -> str:
    """读取服务块中 4 空格缩进的顶层字段值（去掉行尾注释）。"""
    match = re.search(rf"^    {re.escape(key)}:\s*(.+?)\s*(?:#.*)?$", block, re.M)
    if not match:
        raise AssertionError(f"服务缺少字段 {key}")
    return match.group(1).strip()


def _resolve_compose_default(value: str) -> str:
    """展开 Compose 的 `${VAR:-default}` 写法，返回默认值；其它写法原样返回。"""
    match = re.fullmatch(r"\$\{[A-Z0-9_]+:-([^}]*)\}", value)
    return match.group(1) if match else value


def _parse_go_duration(value: str) -> int:
    """解析 Compose 使用的 Go duration（如 45s / 1m / 1m30s），拒绝裸整数。"""
    text = value.strip()
    if not text or text.isdigit():
        raise ValueError(f"必须是带单位的时长，不能是裸整数：{value!r}")
    match = re.fullmatch(r"(?:(?P<h>\d+)h)?(?:(?P<m>\d+)m)?(?:(?P<s>\d+)s)?", text)
    if not match or not any(match.groupdict().values()):
        raise ValueError(f"无法解析 Go duration：{value!r}")
    hours = int(match.group("h") or 0)
    minutes = int(match.group("m") or 0)
    seconds = int(match.group("s") or 0)
    return hours * 3600 + minutes * 60 + seconds


@unittest.skipIf(yaml is None, "PyYAML 未安装，跳过编排一致性检查")
class ComposeConsistencyTest(unittest.TestCase):
    """只做静态引用检查，不启动任何容器。"""

    def setUp(self) -> None:
        self.config = yaml.safe_load(COMPOSE.read_text(encoding="utf-8"))
        self.services = self.config.get("services", {})

    def test_depends_on_targets_exist(self) -> None:
        """每个 depends_on 目标都必须是已定义的服务。"""
        dangling: list[str] = []
        for name, spec in self.services.items():
            depends = spec.get("depends_on") or {}
            targets = depends if isinstance(depends, dict) else {item: {} for item in depends}
            for target in targets:
                if target not in self.services:
                    dangling.append(f"{name} -> {target}")
        self.assertEqual(dangling, [], f"存在悬空依赖：{dangling}")

    def test_no_duplicate_mapping_keys(self) -> None:
        """同一映射内不得出现重复键：`docker compose config` 会直接拒绝，部署到服务器才暴露。"""
        duplicates: list[str] = []

        class _StrictLoader(yaml.SafeLoader):
            pass

        def _construct_mapping(loader, node, deep=False):
            seen: dict[object, int] = {}
            for key_node, _ in node.value:
                key = loader.construct_object(key_node, deep=deep)
                line = key_node.start_mark.line + 1
                if key in seen:
                    duplicates.append(f"{key}（第 {seen[key]} 行与第 {line} 行）")
                else:
                    seen[key] = line
            return loader.construct_mapping(node, deep=deep)

        _StrictLoader.add_constructor(
            yaml.resolver.BaseResolver.DEFAULT_MAPPING_TAG, _construct_mapping
        )
        yaml.load(COMPOSE.read_text(encoding="utf-8"), Loader=_StrictLoader)
        self.assertEqual(duplicates, [], f"docker-compose.yml 存在重复键：{duplicates}")

    def test_retired_stress_service_not_referenced(self) -> None:
        """压测引擎已下线：服务、依赖与镜像跟踪都不应再指向它。"""
        self.assertNotIn("stress", self.services, "stress 服务应保持下线")
        for name, spec in self.services.items():
            depends = spec.get("depends_on") or {}
            targets = depends if isinstance(depends, dict) else dict.fromkeys(depends)
            self.assertNotIn("stress", targets, f"{name} 仍依赖已下线的 stress")

        deploy_sh = (ROOT / "deploy/deploy.sh").read_text(encoding="utf-8")
        tracked = next(
            (line for line in deploy_sh.splitlines() if line.startswith("TRACKED_IMAGE_SERVICES=")),
            "",
        )
        self.assertNotIn(" stress", tracked, "deploy.sh 的镜像跟踪列表仍包含 stress")

    def test_all_services_have_bounded_logging(self) -> None:
        """全部服务必须使用有上限的 json-file 日志，防止容器日志写满宿主机根盘。"""
        self.assertEqual(set(self.services), set(EXPECTED_SERVICES))
        for name, spec in self.services.items():
            logging = spec.get("logging")
            self.assertIsInstance(logging, dict, f"{name} 缺少 logging 配置")
            self.assertEqual(logging.get("driver"), "json-file", name)
            options = logging.get("options") or {}
            max_size = options.get("max-size")
            max_file = options.get("max-file")
            self.assertIsInstance(max_size, str, f"{name} 的 max-size 必须是字符串")
            self.assertRegex(max_size, r"^[1-9]\d*[kmg]$", name)
            self.assertIsInstance(max_file, str, f"{name} 的 max-file 必须是字符串")
            self.assertTrue(1 <= int(max_file) <= 10, f"{name} 的 max-file 超出合理范围")


class ComposeLoggingContractTest(unittest.TestCase):
    """纯标准库校验日志轮转配置；不依赖 PyYAML，确保 deploy-scripts 作业真实执行而非跳过。"""

    @classmethod
    def setUpClass(cls) -> None:
        cls.text = COMPOSE.read_text(encoding="utf-8")
        cls.blocks = _extract_service_blocks(cls.text)

    def test_every_service_references_bounded_logging_anchor(self) -> None:
        self.assertEqual(set(self.blocks), set(EXPECTED_SERVICES))
        anchor = re.search(
            r"^x-logging:\s*&default-logging\s*\n((?:  [^\n]*\n?)+)",
            self.text,
            re.M,
        )
        self.assertIsNotNone(anchor, "缺少 x-logging 日志锚点")
        anchor_body = anchor.group(1)
        self.assertIn("driver: json-file", anchor_body)
        max_size = re.search(r'max-size:\s*"([^"]+)"', anchor_body)
        max_file = re.search(r'max-file:\s*"([^"]+)"', anchor_body)
        self.assertIsNotNone(max_size, "max-size 必须以字符串声明")
        self.assertIsNotNone(max_file, "max-file 必须以字符串声明")
        self.assertRegex(max_size.group(1), r"^[1-9]\d*[kmg]$")
        self.assertTrue(1 <= int(max_file.group(1)) <= 10)
        for name, block in self.blocks.items():
            self.assertIn("    logging: *default-logging", block, f"{name} 未引用默认日志上限")

    def test_api_receives_deploy_commit_for_reused_image_observability(self) -> None:
        """API 复用旧镜像时仍须通过运行环境报告本次部署目标提交。"""
        self.assertRegex(
            self.blocks["api"],
            r"(?m)^\s+DEPLOY_COMMIT:\s*\$\{DEPLOY_COMMIT:-[^}]*\}\s*$",
        )
        deploy = (ROOT / "deploy/deploy.sh").read_text(encoding="utf-8")
        self.assertIn("补充重启以刷新 DEPLOY_COMMIT", deploy)


class LightragStopGraceTest(unittest.TestCase):
    """LightRAG 停机宽限契约（纯标准库）：容器宽限必须覆盖引擎收尾 30s 并留出余量。"""

    def test_stop_grace_period_exceeds_engine_shutdown_grace(self) -> None:
        compose = COMPOSE.read_text(encoding="utf-8")
        lightrag = _extract_service_blocks(compose)["lightrag"]
        raw_stop = _resolve_compose_default(_service_field(lightrag, "stop_grace_period"))
        stop_seconds = _parse_go_duration(raw_stop)

        env_match = re.search(
            r"^\s+LIGHTRAG_SHUTDOWN_GRACE_SECONDS:\s*(\S+)\s*(?:#.*)?$", lightrag, re.M
        )
        self.assertIsNotNone(env_match, "lightrag 缺少 LIGHTRAG_SHUTDOWN_GRACE_SECONDS")
        shutdown_grace = int(_resolve_compose_default(env_match.group(1)))
        self.assertGreaterEqual(
            stop_seconds,
            shutdown_grace + 10,
            f"stop_grace_period={raw_stop} 必须至少比引擎宽限 {shutdown_grace}s 多 10s",
        )

    def test_duration_parser_rejects_bare_integer(self) -> None:
        """Compose 不接受裸整数时长，解析器必须拒绝而不是静默当作秒。"""
        for invalid in ("45", "", "1.5s", "abc"):
            with self.assertRaises(ValueError, msg=invalid):
                _parse_go_duration(invalid)
        self.assertEqual(_parse_go_duration("45s"), 45)
        self.assertEqual(_parse_go_duration("1m"), 60)
        self.assertEqual(_parse_go_duration("1m30s"), 90)

    def test_env_example_keeps_stop_grace_above_shutdown_grace(self) -> None:
        """.env.example 必须定义两个键，且示例值满足容器宽限覆盖引擎宽限。"""
        self.assertTrue(ENV_EXAMPLE.exists(), ".env.example 缺失")
        text = ENV_EXAMPLE.read_text(encoding="utf-8")
        shutdown = re.search(r"^LIGHTRAG_SHUTDOWN_GRACE_SECONDS=(\d+)\s*$", text, re.M)
        stop = re.search(r"^LIGHTRAG_STOP_GRACE_PERIOD=(\S+)\s*$", text, re.M)
        self.assertIsNotNone(shutdown, ".env.example 缺少 LIGHTRAG_SHUTDOWN_GRACE_SECONDS")
        self.assertIsNotNone(stop, ".env.example 缺少 LIGHTRAG_STOP_GRACE_PERIOD")
        self.assertGreaterEqual(
            _parse_go_duration(stop.group(1)), int(shutdown.group(1)) + 10
        )


if __name__ == "__main__":  # pragma: no cover
    unittest.main()
