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
        self.assertIn("'.github/workflows/deploy.yml'", pr_paths)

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
