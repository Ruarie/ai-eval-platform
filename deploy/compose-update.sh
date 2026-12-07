#!/usr/bin/env bash
set -euo pipefail

# 显式恢复时只重建已选业务服务，不因 Compose 依赖而重建数据库或 Redis。
args=(--no-build --remove-orphans)
if [ "${FORCE_REDEPLOY:-0}" = "1" ]; then
    args+=(--force-recreate --no-deps)
elif [ -z "${IMAGE_PREFIX:-}" ] && [ "${BUILD_COUNT:-0}" -gt 0 ]; then
    # 本机构建可能复用镜像标签，必须强制替换容器以加载新镜像。
    args+=(--force-recreate)
fi
docker compose up -d "${args[@]}" "$@"
