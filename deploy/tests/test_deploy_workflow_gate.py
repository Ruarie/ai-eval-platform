"""本地验证正式发布只认可源自本仓库主干推送的应用 CI。"""

import os
import re
import shutil
import subprocess
import tempfile
import textwrap
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]

# 依赖探针使用的固定版本：CI 中各后端作业必须与 api/lightrag/media-mcp 保持一致。
EXPECTED_PYTEST_VERSION = "pytest==8.4.2"
EXPECTED_RUFF_VERSION = "ruff==0.8.6"

# 共用已迁移隔离测试库的六个 PostgreSQL 夹具变量（三个 Loop + 评审 + 采纳 + 需求影响）。
CI_POSTGRES_TEST_URL_VARS = (
    "LOOP_TEST_DATABASE_URL",
    "LOOP_STORE_TEST_DATABASE_URL",
    "LOOP_TOOLS_TEST_DATABASE_URL",
    "CASE_REVIEW_TEST_DATABASE_URL",
    "CASE_ADOPTION_TEST_DATABASE_URL",
    "REQUIREMENTS_IMPACT_TEST_DATABASE_URL",
)


def _job_blocks(workflow_text: str) -> dict[str, str]:
    """按两空格缩进切出 workflow 的 jobs 段各作业原始文本（纯标准库）。"""
    jobs: dict[str, str] = {}
    in_jobs = False
    current: str | None = None
    buf: list[str] = []
    for line in workflow_text.splitlines():
        if not in_jobs:
            if line.rstrip() == "jobs:":
                in_jobs = True
            continue
        if line and not line.startswith(" "):
            if current is not None:
                jobs[current] = "\n".join(buf)
            break
        match = re.match(r"^  ([A-Za-z0-9_-]+):\s*$", line)
        if match:
            if current is not None:
                jobs[current] = "\n".join(buf)
            current = match.group(1)
            buf = [line]
        elif current is not None:
            buf.append(line)
    else:
        if current is not None:
            jobs[current] = "\n".join(buf)
    return jobs


def _url_database(url: str) -> str:
    """从 postgresql URL 中取出库名（路径部分去掉前导斜杠）。"""
    path = url.split("?", 1)[0].rsplit("/", 1)[-1]
    return path.strip()


class DeployWorkflowGateTest(unittest.TestCase):
    def test_missing_known_hosts_fails_preflight_before_deploy_step(self) -> None:
        workflow = (ROOT / ".github/workflows/deploy.yml").read_text(encoding="utf-8")
        step = workflow.split("      - name: Check deploy secrets\n", 1)[1].split(
            "      - name: Deploy verified target\n", 1
        )[0]
        script = textwrap.dedent(step.split("        run: |\n", 1)[1])
        bash = shutil.which("bash") or "C:/Program Files/Git/bin/bash.exe"
        if not Path(bash).exists():
            self.skipTest("需要 Bash")

        with tempfile.TemporaryDirectory(prefix="deploy-preflight-") as directory:
            output_file = Path(directory) / "github-output"
            result = subprocess.run(
                [bash, "-eo", "pipefail", "-c", script],
                env={
                    **os.environ,
                    "SSH_HOST": "deploy.example.invalid",
                    "SSH_KEY": "test-key",
                    "SSH_KNOWN_HOSTS": "",
                    "GITHUB_OUTPUT": output_file.as_posix(),
                },
                capture_output=True,
                encoding="utf-8",
                errors="replace",
                check=False,
            )
            output_exists = output_file.exists()

        self.assertNotEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("SSH_KNOWN_HOSTS", result.stdout + result.stderr)
        self.assertFalse(output_exists)

    def test_deploy_step_receives_known_hosts_for_strict_host_key_check(self) -> None:
        workflow = (ROOT / ".github/workflows/deploy.yml").read_text(encoding="utf-8")
        deploy_step = workflow.split("      - name: Deploy verified target\n", 1)[1].split(
            "        run: |\n", 1
        )[0]

        self.assertIn("SSH_KNOWN_HOSTS: ${{ secrets.SSH_KNOWN_HOSTS }}", deploy_step)

    def test_automatic_gate_checks_source_event_and_repository(self) -> None:
        workflow = (ROOT / ".github/workflows/deploy.yml").read_text(encoding="utf-8")
        plan = workflow.split("  plan:\n", 1)[1].split("    runs-on:", 1)[0]
        conditions = dict(re.findall(r"github\.event\.workflow_run\.([\w.]+) == ([^&|)\n]+)", plan))
        self.assertEqual({key: value.strip() for key, value in conditions.items()}, {
            "event": "'push'",
            "head_repository.full_name": "github.repository",
            "conclusion": "'success'",
            "head_branch": "'main'",
        })

    def test_deploy_workflow_changes_trigger_pr_checks(self) -> None:
        workflow = (ROOT / ".github/workflows/ci.yml").read_text(encoding="utf-8")
        pr_paths = workflow.split("  pull_request:\n", 1)[1].split("\njobs:", 1)[0]
        for expected in (
            "'.github/workflows/deploy.yml'",
            "'.github/workflows/agent-eval.yml'",
            "'.env.example'",
        ):
            self.assertIn(expected, pr_paths)

    def test_worker_and_runner_pr_conditions_use_classifier_outputs(self) -> None:
        """PR 修改 worker/runner 时必须按分类输出运行对应作业，而不是只在 push 执行。"""
        workflow = (ROOT / ".github/workflows/ci.yml").read_text(encoding="utf-8")
        jobs = _job_blocks(workflow)
        for name in ("worker", "runner"):
            block = jobs[name]
            self.assertIn("needs: changes", block, name)
            self.assertIn(
                f"if: always() && (github.event_name == 'push' || needs.changes.outputs.{name} == 'true')",
                block,
                name,
            )
        self.assertIn("worker: ${{ steps.classify.outputs.worker }}", jobs["changes"])
        self.assertIn("runner: ${{ steps.classify.outputs.runner }}", jobs["changes"])

    def test_manual_gate_checks_recent_successful_main_pushes_against_git(self) -> None:
        workflow = (ROOT / ".github/workflows/deploy.yml").read_text(encoding="utf-8")
        query = workflow.split("listWorkflowRuns({", 1)[1].split("})", 1)[0]
        for required in ("workflow_id: 'ci.yml'", "event: 'push'", "branch: 'main'", "status: 'success'"):
            self.assertIn(required, query)
        self.assertIn("deploy/manual_ci_gate.py", workflow)
        self.assertIn("context.sha", workflow)

    def test_force_choice_is_forwarded_to_both_planners_and_compose(self) -> None:
        workflow = (ROOT / ".github/workflows/deploy.yml").read_text(encoding="utf-8")
        deploy = (ROOT / "deploy/deploy.sh").read_text(encoding="utf-8")
        self.assertIn("force_redeploy:", workflow)
        self.assertGreaterEqual(workflow.count("FORCE_REDEPLOY"), 4)
        self.assertIn("export FORCE_REDEPLOY", deploy)
        self.assertIn("deploy/compose-update.sh", deploy)

    def test_forced_compose_actually_recreates_only_requested_services(self) -> None:
        import os
        import subprocess
        import tempfile
        with tempfile.TemporaryDirectory() as temp:
            docker = Path(temp) / "docker"
            docker.write_text('#!/usr/bin/env bash\nprintf "%s\\n" "$@" > "$ARG_CAPTURE"\n', encoding="utf-8")
            docker.chmod(0o755)
            args = Path(temp) / "args.txt"
            env = dict(os.environ, PATH=f"{temp}{os.pathsep}{os.environ['PATH']}", ARG_CAPTURE=args.as_posix(),
                       FORCE_REDEPLOY="1", IMAGE_PREFIX="ghcr.io/demo", BUILD_COUNT="2")
            subprocess.run(["bash", (ROOT / "deploy/compose-update.sh").as_posix(), "web", "api"],
                           env=env, check=True)
            lines = args.read_text(encoding="utf-8").splitlines()
            self.assertEqual(lines, ["compose", "up", "-d", "--no-build", "--remove-orphans",
                                     "--force-recreate", "--no-deps", "web", "api"])

    def test_compose_keeps_normal_and_local_build_behavior(self) -> None:
        import os
        import subprocess
        import tempfile
        with tempfile.TemporaryDirectory() as temp:
            docker = Path(temp) / "docker"
            docker.write_text('#!/usr/bin/env bash\nprintf "%s\\n" "$@" > "$ARG_CAPTURE"\n', encoding="utf-8")
            docker.chmod(0o755)
            capture = Path(temp) / "args.txt"
            env = dict(os.environ, PATH=f"{temp}{os.pathsep}{os.environ['PATH']}", ARG_CAPTURE=capture.as_posix(),
                       FORCE_REDEPLOY="0", IMAGE_PREFIX="ghcr.io/demo", BUILD_COUNT="1")
            cmd = ["bash", (ROOT / "deploy/compose-update.sh").as_posix(), "api"]
            subprocess.run(cmd, env=env, check=True)
            self.assertNotIn("--force-recreate", capture.read_text(encoding="utf-8"))
            env["IMAGE_PREFIX"] = ""
            subprocess.run(cmd, env=env, check=True)
            self.assertIn("--force-recreate", capture.read_text(encoding="utf-8"))

    def test_nginx_body_limit_covers_dataset_upload_contract(self) -> None:
        """Nginx 请求体上限必须大于数据集 50MB 上传契约，避免提前 413。"""
        nginx = (ROOT / "frontend/nginx.conf").read_text(encoding="utf-8")
        nginx_limit = re.search(r"client_max_body_size\s+(\d+)m;", nginx)
        datasets = (ROOT / "backend/api/app/routers/datasets.py").read_text(encoding="utf-8")
        upload_limit = re.search(r"_UPLOAD_MAX_BYTES\s*=\s*(\d+)\s*\*\s*1024\s*\*\s*1024", datasets)
        self.assertIsNotNone(nginx_limit)
        self.assertIsNotNone(upload_limit)
        self.assertGreater(int(nginx_limit.group(1)), int(upload_limit.group(1)))

    def test_nginx_root_static_misses_do_not_fallback_to_spa_html(self) -> None:
        """robots/favicon/well-known 缺失必须 404，不能以 200 index.html 冒充静态文件。"""
        nginx = (ROOT / "frontend/nginx.conf").read_text(encoding="utf-8")
        self.assertIn("location = /robots.txt { try_files $uri =404; }", nginx)
        self.assertIn("location = /favicon.ico { try_files $uri =404; }", nginx)
        self.assertIn("location ^~ /.well-known/ { try_files $uri =404; }", nginx)
        self.assertIn("Disallow: /", (ROOT / "frontend/public/robots.txt").read_text(encoding="utf-8"))

    def test_nginx_bind_config_change_forces_recreate_and_checks_syntax(self) -> None:
        """单文件 bind mount 被 git 替换 inode 后必须重建 https，并校验新配置。"""
        deploy = (ROOT / "deploy/deploy.sh").read_text(encoding="utf-8")
        self.assertIn("deploy/https/nginx.conf", deploy)
        self.assertIn("--force-recreate --no-deps https", deploy)
        self.assertIn("docker compose exec -T https nginx -t", deploy)

    def test_ghcr_cleanup_strips_tag_before_prefix_match(self) -> None:
        """GHCR 镜像引用包含 :tag 时必须先剥离 tag，否则历史镜像永不清理。"""
        deploy = (ROOT / "deploy/deploy.sh").read_text(encoding="utf-8")
        self.assertIn('api_repo="${api_image%%@*}"', deploy)
        self.assertIn('api_repo="${api_repo%:*}"', deploy)
        self.assertIn('case "$api_repo" in', deploy)

    def test_ci_isolation_database_and_six_pg_test_variables_align(self) -> None:
        """CI 后端作业的隔离库名须为 test_ 前缀，且六个 PG 夹具变量齐全并指向同一库。"""
        workflow = (ROOT / ".github/workflows/ci.yml").read_text(encoding="utf-8")
        backend = _job_blocks(workflow)["backend"]

        pg_db = re.search(r"POSTGRES_DB:\s*(\S+)", backend)
        self.assertIsNotNone(pg_db, "backend 作业缺少 POSTGRES_DB")
        database = pg_db.group(1)
        self.assertTrue(database.startswith("test_"), f"隔离库名须以 test_ 开头：{database}")
        self.assertIn(f'--health-cmd "pg_isready -U postgres -d {database}"', backend)

        migrate = backend.split("- name: Migrate isolated AgentLoop test database\n", 1)
        self.assertEqual(len(migrate), 2, "缺少迁移步骤")
        migrate_env = migrate[1].split("- name: Test (pytest)\n", 1)[0]
        migrate_url = re.search(r"DATABASE_URL:\s*(\S+)", migrate_env)
        self.assertIsNotNone(migrate_url, "迁移步骤缺少 DATABASE_URL")
        self.assertEqual(_url_database(migrate_url.group(1)), database)

        test_section = backend.split("- name: Test (pytest)\n", 1)[1]
        found = dict(
            re.findall(r"^\s+([A-Z0-9_]+_TEST_DATABASE_URL):\s*(\S+)\s*$", test_section, re.M)
        )
        for name in CI_POSTGRES_TEST_URL_VARS:
            self.assertIn(name, found, f"Test (pytest) 缺少 {name}，对应套件会被静默跳过")
            self.assertEqual(_url_database(found[name]), database, name)

    def test_frontend_e2e_is_sharded_and_pr_runs_cancel_superseded(self) -> None:
        """全量 E2E 分片并行，浏览器缓存复用；同 PR 新提交取消旧 CI，main 推送保持完整执行。"""
        workflow = (ROOT / ".github/workflows/ci.yml").read_text(encoding="utf-8")
        jobs = _job_blocks(workflow)
        self.assertNotIn("npm run test:e2e", jobs["frontend"])
        self.assertNotIn("playwright install", jobs["frontend"])
        e2e = jobs["frontend-e2e"]
        for expected in (
            "runs-on: ubuntu-24.04",
            "fail-fast: false",
            "shard: [1, 2, 3, 4]",
            "uses: actions/cache@v4",
            "path: ~/.cache/ms-playwright",
            "npx playwright install --with-deps chromium",
            "npx playwright test --shard=${{ matrix.shard }}/4",
        ):
            self.assertIn(expected, e2e)
        playwright_config = (ROOT / "frontend/playwright.config.ts").read_text(encoding="utf-8")
        self.assertIn("workers: 1", playwright_config)
        self.assertIn("fullyParallel: true", playwright_config)
        self.assertIn("concurrency:", workflow)
        self.assertIn("cancel-in-progress: ${{ github.event_name == 'pull_request' }}", workflow)

    def test_every_ci_and_deploy_job_declares_bounded_timeout_minutes(self) -> None:
        """全部 CI/Deploy 作业都必须声明 1–360 分钟的 timeout-minutes，避免挂起到 6 小时。"""
        expectations = {
            ".github/workflows/ci.yml": {
                "changes",
                "contract-fields",
                "migration-heads",
                "deploy-scripts",
                "backend",
                "runner",
                "worker",
                "frontend",
                "frontend-e2e",
                "lightrag",
                "media-mcp",
            },
            ".github/workflows/deploy.yml": {"plan", "build", "deploy"},
        }
        for relative, expected_jobs in expectations.items():
            workflow = (ROOT / relative).read_text(encoding="utf-8")
            jobs = _job_blocks(workflow)
            self.assertEqual(set(jobs), expected_jobs, relative)
            for name, block in jobs.items():
                match = re.search(r"^    timeout-minutes:\s*(\d+)\s*(?:#.*)?$", block, re.M)
                self.assertIsNotNone(match, f"{relative} 的 {name} 缺少 timeout-minutes")
                minutes = int(match.group(1))
                self.assertTrue(1 <= minutes <= 360, f"{relative} 的 {name} 超时数值异常：{minutes}")

    def test_ci_pins_pytest_and_runs_ruff_for_runner_and_worker(self) -> None:
        """runner/worker/lightrag/media-mcp 作业必须锁定 pytest 版本并在测试前跑 ruff。"""
        workflow = (ROOT / ".github/workflows/ci.yml").read_text(encoding="utf-8")
        jobs = _job_blocks(workflow)
        for name in ("runner", "worker", "lightrag"):
            block = jobs[name]
            self.assertIn(EXPECTED_PYTEST_VERSION, block, f"{name} 未锁定 pytest")
            self.assertIn(EXPECTED_RUFF_VERSION, block, f"{name} 未锁定 ruff")
            self.assertIn("ruff check .", block, f"{name} 缺少 ruff check 步骤")
        media = jobs["media-mcp"]
        self.assertIn("-r requirements-dev.txt", media)
        self.assertIn(EXPECTED_RUFF_VERSION, media)
        self.assertIn("ruff check .", media)
        media_dev = (ROOT / "backend/media_mcp/requirements-dev.txt").read_text(encoding="utf-8")
        self.assertIn(EXPECTED_PYTEST_VERSION, media_dev)
        # runner 不得再使用未锁版本的裸安装命令。
        runner_install = re.search(r"^\s*run:\s*pip install pytest\s*$", jobs["runner"], re.M)
        self.assertIsNone(runner_install, "runner 仍在使用未锁版本的 pip install pytest")

    def test_agent_eval_pins_requests_exact_version(self) -> None:
        """离线评测作业必须精确锁定 requests，不能使用范围约束导致上游漂移。"""
        workflow = (ROOT / ".github/workflows/agent-eval.yml").read_text(encoding="utf-8")
        self.assertRegex(workflow, r"requests==[0-9][^\s'\"]*")
        self.assertNotIn("requests>=2.32,<3", workflow)

    def test_ci_deploy_scripts_bash_syntax_covers_all_deploy_shell_scripts(self) -> None:
        """deploy-scripts 必须对 deploy/*.sh 全量做 bash -n，而不是遗漏手工列举。"""
        workflow = (ROOT / ".github/workflows/ci.yml").read_text(encoding="utf-8")
        deploy_job = _job_blocks(workflow)["deploy-scripts"]
        self.assertIn("for script in deploy/*.sh; do", deploy_job)
        self.assertIn('bash -n "$script"', deploy_job)
        self.assertIn("python3 -m unittest discover -s deploy/tests -v", deploy_job)
        scripts = sorted(p.name for p in (ROOT / "deploy").glob("*.sh"))
        self.assertGreaterEqual(len(scripts), 9, f"deploy/*.sh 数量异常：{scripts}")

    def test_nginx_websocket_and_forwarded_proto_contract_in_deploy_job(self) -> None:
        """Nginx WS 粘性路由与 X-Forwarded-Proto 契约须在 deploy-scripts 中可独立验证。"""
        nginx = (ROOT / "frontend/nginx.conf").read_text(encoding="utf-8")
        self.assertIn("map $arg_session_id $session_route_key", nginx)
        self.assertIn("hash $session_route_key consistent;", nginx)
        self.assertIn("server api:8000 resolve;", nginx)
        self.assertIn("proxy_pass http://api_ws;", nginx)
        self.assertIn("proxy_pass http://api_http;", nginx)
        self.assertIn("resolver 127.0.0.11 valid=10s ipv6=off;", nginx)
        self.assertIn("map $http_x_forwarded_proto $forwarded_proto", nginx)
        self.assertIn("proxy_set_header X-Forwarded-Proto $forwarded_proto;", nginx)
        self.assertNotIn("proxy_set_header X-Forwarded-Proto $scheme;", nginx)
        dockerfile = (ROOT / "frontend/Dockerfile").read_text(encoding="utf-8")
        self.assertIn("FROM nginx:1.27.3-alpine", dockerfile)
