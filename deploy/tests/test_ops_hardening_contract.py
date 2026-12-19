"""上线运维加固静态/脚本契约：配置注入、访问日志脱敏、自签 SAN、备份脚本。"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import tarfile
import tempfile
import textwrap
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
BASH = shutil.which("bash") or "C:/Program Files/Git/bin/bash.exe"


class OpsHardeningStaticTest(unittest.TestCase):
    """纯静态检查：不启动容器，不访问数据库。"""

    def test_compose_injects_documented_security_and_runtime_switches(self) -> None:
        """已写入 .env.example 的安全开关必须真正进入 API 容器环境白名单。"""
        compose = (ROOT / "docker-compose.yml").read_text(encoding="utf-8")
        example = (ROOT / ".env.example").read_text(encoding="utf-8")
        api_block = compose.split("\n  media-mcp:", 1)[0]
        for key in (
            "AGENT_REGISTRY_STRICT",
            "PROMPT_CACHE_ENABLED",
            "EXTERNAL_MCP_ENABLED",
            "MODEL_BLOCK_PRIVATE_ENDPOINTS",
            "MODEL_ALLOWED_PRIVATE_HOSTS",
        ):
            self.assertIn(f"{key}: ${{{key}:-", api_block, f"compose api 未注入 {key}")
            self.assertRegex(example, rf"(?m)^{key}=", f".env.example 缺少 {key}")
        self.assertIn("AGENT_NATIVE_TOOLS_ENABLED=", example)
        self.assertIn("AGENT_NATIVE_TOOLS_PROFILE_IDS=", example)

    def test_dead_config_comments_removed(self) -> None:
        """已无消费者的开关与过期的 Caddy/压测端口说明不再误导运维。"""
        example = (ROOT / ".env.example").read_text(encoding="utf-8")
        for stale in (
            "HYBRID_ROUTER_COT_ENABLED",
            "HYBRID_ROUTER_CONFIDENCE_THRESHOLD",
            "RUNNER_CGROUP_ROOT",
            "DASHSCOPE_API_KEY",
            "Caddy 自签",
            "LIGHTRAG_PORT=",
            "STRESS_PORT=",
        ):
            self.assertNotIn(stale, example)

    def test_nginx_and_uvicorn_access_logs_do_not_record_query_strings(self) -> None:
        """WS 短票/报告 share 等查询参数不得进入访问日志。"""
        for relative in ("frontend/nginx.conf", "deploy/https/nginx.conf"):
            text = (ROOT / relative).read_text(encoding="utf-8")
            self.assertIn("log_format main_safe", text, relative)
            self.assertIn('"$request_method $uri $server_protocol"', text, relative)
            self.assertIn("access_log /var/log/nginx/access.log main_safe;", text, relative)
            self.assertNotIn("$request_uri", text, relative)
        entrypoint = (ROOT / "backend/api/entrypoint.sh").read_text(encoding="utf-8")
        self.assertIn("--no-access-log", entrypoint)

    def test_backend_dockerignore_uses_build_context_root(self) -> None:
        """backend 为共享构建上下文，根 .dockerignore 必须排除缓存与测试。"""
        ignore = (ROOT / "backend/.dockerignore").read_text(encoding="utf-8")
        for pattern in ("**/__pycache__/", "**/tests/", "**/.pytest_cache/", "**/.venv/"):
            self.assertIn(pattern, ignore)

    def test_operational_scripts_use_current_repository(self) -> None:
        """部署与初始化脚本不再指向旧仓库账号 Rue1218。"""
        for relative in ("deploy/deploy.sh", "deploy/server-setup.sh"):
            text = (ROOT / relative).read_text(encoding="utf-8")
            self.assertIn("Ruarie/ai-eval-platform", text, relative)
            self.assertNotIn("Rue1218/ai-eval-platform", text, relative)
        runbook = (ROOT / "docs/AI测试与评估平台-上线运维手册.md").read_text(encoding="utf-8")
        self.assertIn("deploy/backup.sh", runbook)
        self.assertIn("c8f4a7e2b901", runbook)
        self.assertIn("禁止照搬旧版的 `downgrade 8b70d6c1a9f2`", runbook)
        self.assertNotIn("--entrypoint alembic api downgrade 8b70d6c1a9f2", runbook)
        auto_watch = (ROOT / "deploy/auto-deploy-watch.sh").read_text(encoding="utf-8")
        self.assertIn('printf \'%s\\n\' "$PREV_SHA" > "$SUCCESS_MARKER"', auto_watch)


@unittest.skipUnless(Path(BASH).exists(), "需要 Bash")
class OpsHardeningScriptTest(unittest.TestCase):
    """在临时目录用本地替身执行脚本，不接触 Docker/生产。"""

    def run_bash(self, args, *, env=None, cwd=None):
        """统一通过 Bash 执行并返回 CompletedProcess。"""
        return subprocess.run(
            [BASH, *args], cwd=cwd, capture_output=True, text=True, encoding="utf-8",
            env={**os.environ, **(env or {})}, timeout=30,
        )

    def test_self_signed_san_matches_ip_or_domain(self) -> None:
        """HTTPS_HOST 为域名时生成 DNS SAN，为 IP 时生成 IP SAN。"""
        for host, expected in (
            ("example.internal", "subjectAltName=DNS:example.internal,DNS:localhost"),
            ("10.0.0.5", "subjectAltName=IP:10.0.0.5,DNS:localhost"),
        ):
            with self.subTest(host=host), tempfile.TemporaryDirectory(prefix="https-test-") as directory:
                app = Path(directory)
                (app / "deploy").mkdir()
                shutil.copyfile(ROOT / "deploy/gen-selfsigned.sh", app / "deploy/gen-selfsigned.sh")
                (app / ".env").write_text(f"HTTPS_HOST={host}\n", encoding="utf-8")
                bin_dir = app / "bin"
                bin_dir.mkdir()
                args_file = app / "openssl.args"
                openssl = bin_dir / "openssl"
                openssl.write_text(textwrap.dedent(f"""\
                    #!/usr/bin/env bash
                    printf '%s\\n' "$@" > "{args_file.as_posix()}"
                    while [ "$#" -gt 0 ]; do
                      case "$1" in
                        -keyout) : > "$2"; shift 2 ;;
                        -out) : > "$2"; shift 2 ;;
                        *) shift ;;
                      esac
                    done
                    """), encoding="utf-8")
                openssl.chmod(0o755)
                env = {"PATH": f"{bin_dir.as_posix()}{os.pathsep}{os.environ['PATH']}", "HTTPS_HOST": ""}
                result = self.run_bash([(app / "deploy/gen-selfsigned.sh").as_posix()], env=env)
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                self.assertIn(expected, args_file.read_text(encoding="utf-8"))
                self.assertTrue((app / "data/https/server.crt").exists())

    def test_backup_requires_encryption_unless_explicitly_allowed(self) -> None:
        """未配置加密公钥时拒绝把数据库/密钥明文写入备份目录。"""
        with tempfile.TemporaryDirectory(prefix="backup-refuse-") as directory:
            root = Path(directory)
            (root / "app").mkdir()
            (root / "app/.env").write_text("SECRET=x\n", encoding="utf-8")
            result = self.run_bash(
                [(ROOT / "deploy/backup.sh").as_posix()],
                env={"APP_DIR": (root / "app").as_posix(), "BACKUP_ROOT": (root / "backups").as_posix()},
            )
            self.assertNotEqual(result.returncode, 0, result.stdout + result.stderr)
            self.assertIn("未配置加密公钥", result.stderr)

    def test_backup_archives_db_files_and_encrypts_with_age(self) -> None:
        """使用 age 替身验证数据库/文件/.env 归档、清单与加密产物。"""
        with tempfile.TemporaryDirectory(prefix="backup-run-") as directory:
            root = Path(directory)
            app = root / "app"
            (app / "data/workspaces").mkdir(parents=True)
            (app / "data/workspaces/note.txt").write_text("hello", encoding="utf-8")
            (app / ".env").write_text("SECRET=x\n", encoding="utf-8")
            bin_dir = root / "bin"
            bin_dir.mkdir()
            fake_docker = bin_dir / "docker"
            fake_docker.write_text(textwrap.dedent("""\
                #!/usr/bin/env bash
                case "$*" in
                  *pg_dumpall*) echo '-- fake dump'; exit 0 ;;
                  *alembic_version*) echo 'e596cd73d8ce'; exit 0 ;;
                  *) echo "unexpected docker: $*" >&2; exit 9 ;;
                esac
                """), encoding="utf-8")
            fake_flock = bin_dir / "flock"
            fake_flock.write_text("#!/usr/bin/env bash\nexit 0\n", encoding="utf-8")
            fake_age = bin_dir / "age"
            fake_age.write_text(textwrap.dedent("""\
                #!/usr/bin/env bash
                out=""
                while [ "$#" -gt 0 ]; do
                  case "$1" in
                    -o) out=$2; shift 2 ;;
                    -r) shift 2 ;;
                    *) in=$1; shift ;;
                  esac
                done
                cp -- "$in" "$out"
                """), encoding="utf-8")
            for path in (fake_docker, fake_flock, fake_age):
                path.chmod(0o755)
            env = {
                "PATH": f"{bin_dir.as_posix()}{os.pathsep}{os.environ['PATH']}",
                "APP_DIR": app.as_posix(),
                "BACKUP_ROOT": (root / "backups").as_posix(),
                "BACKUP_AGE_RECIPIENT": "age1testrecipient",
                "BACKUP_RETENTION_DAYS": "7",
            }
            result = self.run_bash([(ROOT / "deploy/backup.sh").as_posix()], env=env)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            stamp_dirs = [p for p in (root / "backups").iterdir() if p.is_dir() and re.fullmatch(r"\d{8}T\d{6}Z", p.name)]
            self.assertEqual(len(stamp_dirs), 1)
            final = stamp_dirs[0]
            self.assertTrue((final / "postgres.sql.gz.age").exists())
            self.assertTrue((final / "files.tar.gz.age").exists())
            self.assertFalse((final / "postgres.sql.gz").exists())
            self.assertIn("alembic_version=e596cd73d8ce", (final / "manifest.txt").read_text(encoding="utf-8"))
            # age 替身是原样复制，可直接检查归档包含 .env 与业务文件。
            with tarfile.open(final / "files.tar.gz.age", "r:gz") as archive:
                names = archive.getnames()
            self.assertIn("./.env", names)
            self.assertIn("./data/workspaces/note.txt", names)

    def test_backup_upload_failure_keeps_local_copy_and_fails(self) -> None:
        """异地同步失败必须返回非零以便告警，同时保留本地备份。"""
        with tempfile.TemporaryDirectory(prefix="backup-upload-") as directory:
            root = Path(directory)
            app = root / "app"
            (app / "data").mkdir(parents=True)
            (app / ".env").write_text("SECRET=x\n", encoding="utf-8")
            bin_dir = root / "bin"
            bin_dir.mkdir()
            (bin_dir / "docker").write_text(
                "#!/usr/bin/env bash\ncase \"$*\" in *pg_dumpall*) echo dump;; *alembic_version*) echo rev;; esac\n",
                encoding="utf-8",
            )
            (bin_dir / "flock").write_text("#!/usr/bin/env bash\nexit 0\n", encoding="utf-8")
            (bin_dir / "age").write_text(
                "#!/usr/bin/env bash\nout=\"\"\nwhile [ \"$#\" -gt 0 ]; do case \"$1\" in -o) out=$2; shift 2;; -r) shift 2;; *) in=$1; shift;; esac; done\ncp -- \"$in\" \"$out\"\n",
                encoding="utf-8",
            )
            (bin_dir / "age").chmod(0o755)
            (bin_dir / "docker").chmod(0o755)
            (bin_dir / "flock").chmod(0o755)
            env = {
                "PATH": f"{bin_dir.as_posix()}{os.pathsep}{os.environ['PATH']}",
                "APP_DIR": app.as_posix(),
                "BACKUP_ROOT": (root / "backups").as_posix(),
                "BACKUP_AGE_RECIPIENT": "age1testrecipient",
                "BACKUP_UPLOAD_CMD": "exit 1",
            }
            result = self.run_bash([(ROOT / "deploy/backup.sh").as_posix()], env=env)
            self.assertNotEqual(result.returncode, 0, result.stdout + result.stderr)
            self.assertIn("异地同步失败", result.stderr)
            stamps = [p for p in (root / "backups").iterdir() if p.is_dir() and re.fullmatch(r"\d{8}T\d{6}Z", p.name)]
            self.assertEqual(len(stamps), 1)
