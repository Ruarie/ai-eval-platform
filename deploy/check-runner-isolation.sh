#!/usr/bin/env bash
# 用同一 Runner 镜像测试真实命名空间；容器无网络、无宿主挂载、无密钥。
set -euo pipefail
cd "$(dirname "$0")/.."
docker build -t aieval-runner-namespace-base --file backend/runner/Dockerfile backend
docker build -t aieval-runner-namespace-test - <<'DOCKERFILE'
FROM aieval-runner-namespace-base
RUN pip install pytest==8.4.2
DOCKERFILE
docker run --rm --network none --read-only --tmpfs /tmp:rw,size=64m --tmpfs /run:rw,size=8m \
    --cap-add SYS_ADMIN --security-opt seccomp=unconfined --security-opt no-new-privileges:true \
    --env RUNNER_TEST_UNSHARE=1 --entrypoint sh aieval-runner-namespace-test -ec '
        unshare --net --pid --fork --mount-proc true
        unshare --user --map-root-user true
        cd /app/runner
        python -m pytest -p no:cacheprovider -q \
            tests/test_kernel_cancellation.py::test_linux_cancel_kills_setsid_descendants \
            tests/test_kernel_cancellation.py::test_linux_child_userns_blocks_umount_and_sibling_access \
            tests/test_kernel_cancellation.py::test_linux_probe_sandbox_reports_ready
    '
