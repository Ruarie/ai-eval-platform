import os
from pathlib import Path
import shlex
import shutil
import subprocess
import unittest


ROOT = Path(__file__).resolve().parents[2]
BASH = shutil.which("bash") or "C:/Program Files/Git/bin/bash.exe"


@unittest.skipUnless(Path(BASH).exists(), "需要 Bash")
class PostgresBackupGuardTest(unittest.TestCase):
    def run_guard(self, scenario: str, backup_required: bool) -> subprocess.CompletedProcess[str]:
        script = r'''
set -euo pipefail
docker() {
    case "$*" in
        'compose ps -q postgres')
            [ "$SCENARIO" != active ] || echo running-pg ;;
        'compose ps -aq postgres')
            case "$SCENARIO" in active) echo running-pg ;; stopped_container) echo stopped-pg ;; esac ;;
        'compose config --format json')
            if [ "$SCENARIO" = custom_project_volume_only ]; then
                echo '{"name":"custom-platform"}'
            else
                echo '{"name":"ai-eval-platform"}'
            fi ;;
        'volume ls -q --filter label=com.docker.compose.project=ai-eval-platform --filter label=com.docker.compose.volume=pgdata')
            case "$SCENARIO" in volume_only) echo ai-eval-platform_pgdata ;; volume_query_fail) return 1 ;; esac ;;
        'volume ls -q --filter label=com.docker.compose.project=custom-platform --filter label=com.docker.compose.volume=pgdata')
            [ "$SCENARIO" != custom_project_volume_only ] || echo custom-platform_pgdata ;;
        *) return 9 ;;
    esac
}
python3() { cat | sed -n 's/.*"name"[[:space:]]*:[[:space:]]*"\([^"]*\)".*/\1/p'; }
source GUARD_PATH
load_postgres_backup_state
if [ "$BACKUP_REQUIRED" = 1 ]; then
    require_postgres_backup_source 1
else
    require_postgres_backup_source 0
fi
'''.replace("GUARD_PATH", shlex.quote((ROOT / "deploy/postgres-backup-guard.sh").as_posix()))
        return subprocess.run(
            [BASH, "-c", script],
            capture_output=True,
            text=True,
            encoding="utf-8",
            env={**os.environ, "SCENARIO": scenario, "BACKUP_REQUIRED": "1" if backup_required else "0"},
            timeout=10,
        )

    def test_running_database_is_a_backup_source(self) -> None:
        result = self.run_guard("active", backup_required=True)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_stopped_container_blocks_migration_backup(self) -> None:
        result = self.run_guard("stopped_container", backup_required=True)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("数据库未运行", result.stderr)

    def test_persistent_volume_without_container_blocks_migration_backup(self) -> None:
        result = self.run_guard("volume_only", backup_required=True)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("持久卷", result.stderr)

    def test_resolved_custom_compose_project_volume_blocks_migration_backup(self) -> None:
        result = self.run_guard("custom_project_volume_only", backup_required=True)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("持久卷", result.stderr)

    def test_empty_install_can_create_database_without_backup(self) -> None:
        result = self.run_guard("empty", backup_required=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("新建数据库无需备份", result.stdout)

    def test_stopped_database_does_not_block_deployment_without_backup_requirement(self) -> None:
        result = self.run_guard("stopped_container", backup_required=False)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_volume_query_failure_blocks_backup_decision(self) -> None:
        result = self.run_guard("volume_query_fail", backup_required=True)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("无法核验 PostgreSQL 持久卷状态", result.stderr)


if __name__ == "__main__":
    unittest.main()
