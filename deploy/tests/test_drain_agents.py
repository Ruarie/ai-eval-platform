"""执行真实部署等待脚本，Docker 与时间用本地替身避免接触生产。"""

import os
from pathlib import Path
import shlex
import shutil
import subprocess
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[2]
BASH = shutil.which("bash") or "C:/Program Files/Git/bin/bash.exe"


@unittest.skipUnless(Path(BASH).exists(), "需要 Bash")
class DrainAgentsTest(unittest.TestCase):
    """覆盖清空、超时、查询失败与旧 API 的失败关闭行为。"""

    def run_drain(self, scenario):
        """独立目录记录检查顺序，source 生产脚本后记录是否进入部署。"""
        with tempfile.TemporaryDirectory(prefix="drain-test-") as directory:
            root = Path(directory)
            script = r'''
set -euo pipefail
export PATH=/usr/bin:$PATH
docker() {
    case "$*" in
        'compose ps -q api')
            if [ "$SCENARIO" != absent ]; then echo unit-api; fi
            if [ "$SCENARIO" = multiple ]; then echo second-api; fi ;;
        *'.State.Running'*)
            [ "$SCENARIO" != inspect_fail ] || return 1
            if [ -f "$TEST_ROOT/stopped" ] || [ "$SCENARIO" = stopped ]; then echo false; else echo true; fi ;;
        inspect*) echo "$TEST_ROOT" ;;
        *settings.data_dir*) [ "$SCENARIO" != wrong_data_dir ] ;;
        'exec -i'*)
            touch "$TEST_ROOT/barrier"
            case "$SCENARIO" in
                old_query_fail) return 1 ;;
                old_malformed) echo invalid ;;
                old_active) echo 1 ;;
                old_wait)
                    if [ -f "$TEST_ROOT/polled" ]; then echo 0; else touch "$TEST_ROOT/polled"; echo 1; fi ;;
                *) echo 0 ;;
            esac
            read -r release || true
            rm "$TEST_ROOT/barrier" ;;
        exec*) case "$SCENARIO" in old*) return 3 ;; probe_fail) return 1 ;; esac ;;
        'stop --time 20 unit-api')
            [ -f "$TEST_ROOT/barrier" ] || return 8
            echo stopped >> "$TEST_ROOT/actions"
            touch "$TEST_ROOT/stopped"
            if [ "$SCENARIO" = old_killed ]; then kill "$LEGACY_BARRIER_PID"; fi
            [ "$SCENARIO" != old_stop_fail ] ;;
        'start unit-api') echo restored >> "$TEST_ROOT/actions" ;;
        'compose exec -T api'*) [ "$SCENARIO" != old_unhealthy ] ;;
        'compose exec -T postgres'*)
            [ "$SCENARIO" != query_fail ] || return 1
            [ "$SCENARIO" != malformed ] || { echo invalid; return; }
            if [ "$SCENARIO" = idle ] || { [ "$SCENARIO" = wait ] && [ -f "$TEST_ROOT/polled" ]; }; then
                echo 0
            else
                touch "$TEST_ROOT/polled"
                echo 1
            fi ;;
        *) return 9 ;;
    esac
}
flock() { [ "$SCENARIO" != lock_busy ] || return 1; echo locked >> "$TEST_ROOT/actions"; }
timeout() { [ "$SCENARIO" != query_hung ] || return 124; shift; "$@"; }
sleep() { SECONDS=$((SECONDS + 2)); }
source SCRIPT_PATH
trap restore_legacy_api EXIT
DEPLOY_AGENT_DRAIN_TIMEOUT=2
drain_agent_turns
if [[ "$SCENARIO" == old* ]]; then
    [ "${LEGACY_API_STOPPED:-}" = unit-api ] || exit 8
    [ "$SCENARIO" != old_deploy_fail ] || exit 1
    # 模拟新容器替换后已启动；退出清理不能再恢复旧容器。
    rm "$TEST_ROOT/stopped"
fi
verify_bootstrap_api
echo deployed >> "$TEST_ROOT/actions"
'''.replace("SCRIPT_PATH", shlex.quote((ROOT / "deploy/drain-agents.sh").as_posix()))
            result = subprocess.run([BASH, "-c", script], capture_output=True, text=True, encoding="utf-8",
                                    env={**os.environ, "TEST_ROOT": root.as_posix(), "SCENARIO": scenario}, timeout=15)
            actions = (root / "actions").read_text() if (root / "actions").exists() else ""
            return result.returncode, actions, result.stdout + result.stderr

    def test_wait_and_idle_can_deploy(self):
        """现有回合清空后才允许容器更新；首次部署可直接创建。"""
        for scenario in ("idle", "wait", "absent", "stopped", "old_idle", "old_wait", "old_killed"):
            with self.subTest(scenario=scenario):
                code, actions, output = self.run_drain(scenario)
                self.assertEqual(code, 0, output)
                self.assertIn("deployed", actions)

    def test_uncertain_or_active_never_deploy(self):
        """查询/屏障失败或仍有活动回合时保留服务，不继续部署。"""
        for scenario in ("timeout", "query_fail", "query_hung", "malformed", "probe_fail", "inspect_fail", "wrong_data_dir", "lock_busy", "multiple", "old_active", "old_query_fail", "old_malformed", "old_stop_fail"):
            with self.subTest(scenario=scenario):
                code, actions, output = self.run_drain(scenario)
                self.assertNotEqual(code, 0, output)
                self.assertNotIn("deployed", actions)
                if scenario != "old_stop_fail":
                    self.assertNotIn("stopped", actions)

    def test_legacy_stop_keeps_database_barrier(self):
        """旧 API 只能在数据库屏障仍持有时停止，并登记自动重启责任。"""
        code, actions, output = self.run_drain("old_idle")
        self.assertEqual(code, 0, output)
        self.assertLess(actions.index("stopped"), actions.index("deployed"))
        self.assertNotIn("restored", actions)

    def test_failed_bootstrap_restores_original_container(self):
        """停机失败及停机后的部署失败都恢复本次停止的原容器。"""
        for scenario in ("old_stop_fail", "old_deploy_fail"):
            code, actions, output = self.run_drain(scenario)
            self.assertNotEqual(code, 0, output)
            self.assertIn("restored", actions)

    def test_unhealthy_new_api_does_not_mark_success(self):
        """新 API 未恢复健康或缺少部署保护时不能把首次升级标记为成功。"""
        code, actions, output = self.run_drain("old_unhealthy")
        self.assertNotEqual(code, 0, output)
        self.assertNotIn("deployed", actions)

    def test_drain_precedes_first_container_update(self):
        """所有部署路径共用的等待入口必须位于第一次容器变更之前。"""
        script = (ROOT / "deploy/deploy.sh").read_text(encoding="utf-8")
        self.assertLess(script.index("\ndrain_agent_turns\n"), script.index("docker compose up"))
        self.assertLess(script.index("\ndrain_agent_turns\n"), script.index("docker compose stop"))
        self.assertLess(script.index("\nverify_bootstrap_api\n"), script.index('mv -f "$MARKER_NEXT"'))

    def test_deployed_api_health_precedes_success_marker(self):
        """普通滚动更新也要在 API 健康后写成功基准，崩溃循环不能冒充成功。"""
        script = (ROOT / "deploy/deploy.sh").read_text(encoding="utf-8")
        self.assertIn("\nverify_deployed_api_health\n", script)
        self.assertLess(
            script.index("\nverify_deployed_api_health\n"),
            script.index('mv -f "$MARKER_NEXT"'),
        )
        drain = (ROOT / "deploy/drain-agents.sh").read_text(encoding="utf-8")
        self.assertIn("verify_deployed_api_health()", drain)

    def test_worker_only_release_checks_database_and_live_worker(self):
        """即使未重建 API，数据库未就绪、Worker 未轮询或镜像错误都拒绝写基准。"""
        script = r'''
set -euo pipefail
source SCRIPT_PATH
DEPLOY_SERVICES=(worker)
target_image_id() { echo sha:worker; }
seq() { echo 1; }
sleep() { :; }
timeout() { shift; "$@"; }
docker() {
    case "$*" in
        'compose ps -q api') echo api1 ;;
        'compose ps -q worker') echo worker1 ;;
        'compose ps --all -q worker') echo worker1 ;;
        *'.State.Health'*) echo healthy ;;
        'inspect --format {{.Image}} api1') echo sha:api ;;
        'inspect --format {{.Image}} worker1')
            if [ "$SCENARIO" = old_image ]; then echo sha:old; else echo sha:worker; fi ;;
        'exec api1 python -c'*) [ "$SCENARIO" != db_down ] ;;
        'exec worker1 python -m app.health') [ "$SCENARIO" != worker_dead ] ;;
        *) return 1 ;;
    esac
}
verify_deployed_api_health
verify_deployed_worker_health
echo publish-marker
'''.replace("SCRIPT_PATH", shlex.quote((ROOT / "deploy/drain-agents.sh").as_posix()))
        for scenario in ("ready", "db_down", "worker_dead", "old_image"):
            with self.subTest(scenario=scenario):
                result = subprocess.run([BASH, "-c", script], capture_output=True, text=True,
                                        encoding="utf-8", env={**os.environ, "SCENARIO": scenario},
                                        timeout=15)
                self.assertEqual(result.returncode == 0, scenario == "ready", result.stderr)
                self.assertEqual("publish-marker" in result.stdout, scenario == "ready")

    def test_compose_query_failure_is_fail_closed(self):
        """docker compose ps 查询失败不能当成服务未运行而跳过健康检查。"""
        script = r'''
set -euo pipefail
source SCRIPT_PATH
DEPLOY_SERVICES=(web)
docker() {
    case "$*" in
        'compose ps -q api'|'compose ps -q worker') return 1 ;;
        *) return 1 ;;
    esac
}
verify_deployed_api_health
verify_deployed_worker_health
echo published
'''.replace("SCRIPT_PATH", shlex.quote((ROOT / "deploy/drain-agents.sh").as_posix()))
        result = subprocess.run([BASH, "-c", script], capture_output=True, text=True,
                                encoding="utf-8", timeout=15)
        self.assertNotEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertNotIn("published", result.stdout)

    def test_paused_api_and_worker_skipped_when_not_deployed(self):
        """未纳入本轮部署的暂停容器属于保留状态，不能因 docker exec 失败阻塞部署。"""
        script = r'''
set -euo pipefail
source SCRIPT_PATH
DEPLOY_SERVICES=(web)
docker() {
    case "$*" in
        'compose ps -q api') echo paused-api ;;
        'compose ps -q worker') echo paused-worker ;;
        inspect*'State.Paused'*) echo 'true|healthy' ;;
        *) return 1 ;;
    esac
}
verify_deployed_api_health
verify_deployed_worker_health
echo paused-skipped
'''.replace("SCRIPT_PATH", shlex.quote((ROOT / "deploy/drain-agents.sh").as_posix()))
        result = subprocess.run([BASH, "-c", script], capture_output=True, text=True,
                                encoding="utf-8", timeout=15)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("paused-skipped", result.stdout)

    def test_paused_new_container_fails_deployment(self):
        """本轮部署的服务若处于暂停状态必须失败，不能写成功基准。"""
        for service in ("api", "worker"):
            with self.subTest(service=service):
                script = r'''
set -euo pipefail
source SCRIPT_PATH
DEPLOY_SERVICES=(__SERVICE__)
target_image_id() { echo sha:target; }
seq() { echo 1; }
docker() {
    case "$*" in
        'compose ps -q __SERVICE__') echo paused-new ;;
        inspect*'State.Paused'*) echo 'true|healthy' ;;
        *) return 1 ;;
    esac
}
verify_deployed___VERIFY__
echo published
'''.replace("SCRIPT_PATH", shlex.quote((ROOT / "deploy/drain-agents.sh").as_posix()))
                script = script.replace("__SERVICE__", service).replace(
                    "__VERIFY__", "api_health" if service == "api" else "worker_health",
                )
                result = subprocess.run([BASH, "-c", script], capture_output=True, text=True,
                                        encoding="utf-8", timeout=15)
                self.assertNotEqual(result.returncode, 0, result.stdout + result.stderr)
                self.assertNotIn("published", result.stdout)

    def test_stopped_api_and_worker_keeps_state_and_skips_checks(self):
        """服务未纳入本轮部署且已停止时，不把保留的停止状态判成部署失败。"""
        script = r'''
set -euo pipefail
source SCRIPT_PATH
DEPLOY_SERVICES=(web)
sleep() { :; }
timeout() { shift; "$@"; }
docker() {
    case "$*" in
        'compose ps -q api') return 0 ;;
        'compose ps -q worker') return 0 ;;
        'compose ps --all -q api') echo stopped-api ;;
        'compose ps --all -q worker') echo stopped-worker ;;
        *) return 1 ;;
    esac
}
verify_deployed_api_health
verify_deployed_worker_health
echo stopped-preserved
'''.replace("SCRIPT_PATH", shlex.quote((ROOT / "deploy/drain-agents.sh").as_posix()))
        result = subprocess.run([BASH, "-c", script], capture_output=True, text=True,
                                encoding="utf-8", timeout=15)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("stopped-preserved", result.stdout)


@unittest.skipUnless(Path(BASH).exists(), "需要 Bash")
class WorkerDrainAndEntrySmokeTest(unittest.TestCase):
    """Worker 在途任务排空、Runner 收据回收与入口冒烟部署闸门。"""

    def run_script(self, body, scenario):
        """在独立临时目录执行 source 后的脚本片段，返回退出码与输出。"""
        with tempfile.TemporaryDirectory(prefix="deploy-gate-") as directory:
            script = body.replace("SCRIPT_PATH", shlex.quote((ROOT / "deploy/drain-agents.sh").as_posix()))
            return subprocess.run(
                [BASH, "-c", script], capture_output=True, text=True, encoding="utf-8",
                env={
                    **os.environ, "SCENARIO": scenario, "TEST_ROOT": Path(directory).as_posix(),
                }, timeout=20,
            )

    def test_drain_worker_tasks_blocks_until_idle_or_fails_closed(self):
        """无 Worker 直接通过；空闲/等待清空通过；超时、查询失败或脏计数拒绝部署。"""
        body = r'''
set -euo pipefail
mkdir -p "$TEST_ROOT/data"
docker() {
    case "$*" in
        'compose ps -q worker') [ "$SCENARIO" = absent ] || echo worker1 ;;
        'inspect --format {{range .Mounts}}'*) echo "$TEST_ROOT/data" ;;
        inspect*'State.Paused'*)
            if [ "$SCENARIO" = paused ]; then echo 'true|running'; else echo 'false|running'; fi ;;
        'compose exec -T postgres'*)
            [ "$SCENARIO" != query_fail ] || return 1
            [ "$SCENARIO" != malformed ] || { echo invalid; return; }
            if [ "$SCENARIO" = idle ] || { [ "$SCENARIO" = wait ] && [ -f "$TEST_ROOT/polled" ]; }; then
                echo 0
            else
                touch "$TEST_ROOT/polled"
                echo 1
            fi ;;
        *) return 1 ;;
    esac
}
flock() { [ "$SCENARIO" != lock_busy ]; }
timeout() { shift; "$@"; }
sleep() { SECONDS=$((SECONDS + 2)); }
source SCRIPT_PATH
DEPLOY_WORKER_DRAIN_TIMEOUT=2
drain_worker_tasks
echo worker-drained
'''
        for scenario in ("absent", "idle", "wait", "paused"):
            with self.subTest(scenario=scenario):
                result = self.run_script(body, scenario)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertIn("worker-drained", result.stdout)
        for scenario in ("timeout", "query_fail", "malformed", "lock_busy"):
            with self.subTest(scenario=scenario):
                result = self.run_script(body, scenario)
                self.assertNotEqual(result.returncode, 0, result.stdout + result.stderr)
                self.assertNotIn("worker-drained", result.stdout)

    def test_entry_smoke_requires_proxy_health_and_commit_match(self):
        """经 web 入口校验首页与 /api/health commit；未运行/保留状态按部署与否区分。"""
        body = r'''
set -euo pipefail
docker() {
    case "$*" in
        'compose ps -q web') [ "$SCENARIO" = absent ] || echo web1 ;;
        'compose ps -q api') [ "$SCENARIO" = api_stopped ] || echo api1 ;;
        inspect*'State.Paused'*)
            if [ "$SCENARIO" = paused ]; then echo 'true|running'; else echo 'false|running'; fi ;;
        'compose exec -T web wget -qO- http://127.0.0.1/api/health')
            case "$SCENARIO" in
                health_fail) return 1 ;;
                wrong_commit) echo '{"status":"ok","commit":"0000000"}' ;;
                *) echo '{"status":"ok","commit":"abcdef1"}' ;;
            esac ;;
        'compose exec -T web wget -q -O /dev/null http://127.0.0.1/') [ "$SCENARIO" != root_fail ] ;;
        'compose logs --tail=40 web') : ;;
        *) return 1 ;;
    esac
}
seq() { echo 1; }
sleep() { :; }
timeout() { shift; "$@"; }
source SCRIPT_PATH
DEPLOY_COMMIT=abcdef1234567890abcdef1234567890abcdef12
DEPLOY_SERVICES=(${SERVICES:-web api})
verify_entry_health
echo entry-ok
'''
        result = self.run_script(body, "healthy")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("entry-ok", result.stdout)
        for scenario in ("health_fail", "wrong_commit", "root_fail"):
            with self.subTest(scenario=scenario):
                result = self.run_script(body, scenario)
                self.assertNotEqual(result.returncode, 0, result.stdout + result.stderr)
                self.assertNotIn("entry-ok", result.stdout)
        # 仅更新 Web/Worker（不重建 API）：commit_target 为空，不要求 commit 匹配目标提交。
        absent_ok = body.replace("DEPLOY_SERVICES=(${SERVICES:-web api})", "DEPLOY_SERVICES=(worker)")
        result = self.run_script(absent_ok, "absent")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("entry-ok", result.stdout)
        paused_ok = self.run_script(absent_ok, "paused")
        self.assertEqual(paused_ok.returncode, 0, paused_ok.stderr)
        result = self.run_script(body, "absent")
        self.assertNotEqual(result.returncode, 0, result.stdout + result.stderr)
        result = self.run_script(body, "paused")
        self.assertNotEqual(result.returncode, 0, result.stdout + result.stderr)
        result = self.run_script(absent_ok, "wrong_commit")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("entry-ok", result.stdout)
        # API 被人工停止且未纳入部署：只校验首页，不因 /api/health 502 误失败。
        result = self.run_script(absent_ok, "api_stopped")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("entry-ok", result.stdout)

    def test_recycle_runner_only_warns_when_busy(self):
        """Runner 回收成功输出结果；运行中/失败只告警，不阻断部署。"""
        body = r'''
set -euo pipefail
docker() {
    case "$*" in
        'compose ps -q runner') [ "$SCENARIO" = absent ] || echo runner1 ;;
        'compose exec -T runner python -m runner.recycle')
            if [ "$SCENARIO" = busy ]; then echo '{"error":{"code":"BUSY"}}'; return 3; fi
            echo '{"recycled":true,"execution_records":0}' ;;
        *) return 1 ;;
    esac
}
timeout() { shift; "$@"; }
source SCRIPT_PATH
recycle_idle_runner
echo recycle-continued
'''
        for scenario in ("absent", "ok", "busy"):
            with self.subTest(scenario=scenario):
                result = self.run_script(body, scenario)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertIn("recycle-continued", result.stdout)

    def test_deploy_script_wires_gates_before_marker_and_unset_local_tags(self):
        """入口冒烟在成功标记之前；本地构建前清除继承的 GHCR 标签。"""
        deploy = (ROOT / "deploy/deploy.sh").read_text(encoding="utf-8")
        self.assertIn("\nverify_entry_health\n", deploy)
        self.assertLess(deploy.index("\nverify_entry_health\n"), deploy.index('mv -f "$MARKER_NEXT"'))
        self.assertIn("\n    drain_worker_tasks\n", deploy)
        self.assertIn("${RECONCILED_SERVICES[*]:-} \" == *\" worker \"", deploy)
        self.assertIn("recycle_idle_runner", deploy)
        local_build = deploy.split("else\n    echo \"==> 本次构建服务", 1)[1].split("docker compose build", 1)[0]
        self.assertIn('unset "$image_variable"', local_build)
