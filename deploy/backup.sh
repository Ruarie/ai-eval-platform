#!/usr/bin/env bash
# ============================================================
# 平台业务数据备份脚本（宿主机执行；建议由 root crontab/定时任务每日低峰调用）
#
# 备份内容：
#   - PostgreSQL 全库导出（pg_dumpall，经运行中的 postgres 容器）
#   - 业务文件与配置：./data（排除 data/backups 自身）、./secrets（若存在）、.env
#   - 清单：UTC 时间、Git 提交、Alembic 版本、文件校验和
#
# 安全要求：默认必须配置加密公钥之一，拒绝把明文数据库/密钥归档留在磁盘：
#   BACKUP_AGE_RECIPIENT=age1...   （使用 age）
#   BACKUP_GPG_RECIPIENT=keyid     （使用 gpg）
# 仅本地演练时显式设置 BACKUP_ALLOW_UNENCRYPTED=1，生产禁止。
#
# 可选环境变量：
#   APP_DIR=/opt/ai-eval-platform
#   BACKUP_ROOT=/var/backups/ai-eval-platform   （不要在 ./data 内）
#   BACKUP_RETENTION_DAYS=7
#   BACKUP_UPLOAD_CMD='rclone copy "$1" remote:ai-eval-backup/'  （成功后执行，$1=备份目录）
# ============================================================
set -euo pipefail

APP_DIR=${APP_DIR:-/opt/ai-eval-platform}
BACKUP_ROOT=${BACKUP_ROOT:-/var/backups/ai-eval-platform}
RETENTION_DAYS=${BACKUP_RETENTION_DAYS:-7}
AGE_RECIPIENT=${BACKUP_AGE_RECIPIENT:-}
GPG_RECIPIENT=${BACKUP_GPG_RECIPIENT:-}
ALLOW_PLAINTEXT=${BACKUP_ALLOW_UNENCRYPTED:-0}
UPLOAD_CMD=${BACKUP_UPLOAD_CMD:-}

if ! [[ "$RETENTION_DAYS" =~ ^[1-9][0-9]*$ ]]; then
    echo "错误：BACKUP_RETENTION_DAYS 必须为正整数" >&2
    exit 1
fi
if [ -z "$AGE_RECIPIENT" ] && [ -z "$GPG_RECIPIENT" ] && [ "$ALLOW_PLAINTEXT" != "1" ]; then
    echo "错误：未配置加密公钥（BACKUP_AGE_RECIPIENT 或 BACKUP_GPG_RECIPIENT）；" >&2
    echo "      拒绝输出明文数据库/密钥归档。仅本地演练可显式设 BACKUP_ALLOW_UNENCRYPTED=1。" >&2
    exit 1
fi
if [ -n "$AGE_RECIPIENT" ] && ! command -v age >/dev/null 2>&1; then
    echo "错误：已配置 BACKUP_AGE_RECIPIENT 但未安装 age" >&2
    exit 1
fi
if [ -n "$GPG_RECIPIENT" ] && ! command -v gpg >/dev/null 2>&1; then
    echo "错误：已配置 BACKUP_GPG_RECIPIENT 但未安装 gpg" >&2
    exit 1
fi
if [ ! -f "$APP_DIR/.env" ]; then
    echo "错误：未找到 $APP_DIR/.env" >&2
    exit 1
fi

mkdir -p "$BACKUP_ROOT" 2>/dev/null || true
chmod 700 "$BACKUP_ROOT" 2>/dev/null || true
if [ ! -d "$BACKUP_ROOT" ]; then
    echo "错误：无法创建备份目录 $BACKUP_ROOT" >&2
    exit 1
fi
exec 9>"$BACKUP_ROOT/.backup.lock"
if ! flock -n 9; then
    echo "错误：已有备份进程在运行" >&2
    exit 1
fi

cd "$APP_DIR"
STAMP=$(date -u +'%Y%m%dT%H%M%SZ')
WORK_DIR=$(mktemp -d "$BACKUP_ROOT/.tmp-${STAMP}-XXXXXX")
FINAL_DIR="$BACKUP_ROOT/$STAMP"
cleanup() {
    rm -rf -- "$WORK_DIR"
}
trap cleanup EXIT

echo "==> [1/4] 导出 PostgreSQL（pg_dumpall）"
if ! timeout 600 docker compose exec -T postgres sh -c 'pg_dumpall -U "$POSTGRES_USER"' \
    | gzip -c > "$WORK_DIR/postgres.sql.gz"; then
    echo "错误：PostgreSQL 导出失败，已中止备份" >&2
    exit 1
fi
gzip -t "$WORK_DIR/postgres.sql.gz"
echo "==> [2/4] 归档业务文件与配置"
TAR_ARGS=(-C "$APP_DIR" -czf "$WORK_DIR/files.tar.gz"
    --exclude=./data/backups --exclude=./backups
    ./data ./.env)
if [ -d "$APP_DIR/secrets" ]; then
    TAR_ARGS+=(./secrets)
fi
if tar "${TAR_ARGS[@]}"; then
    TAR_STATUS=0
else
    TAR_STATUS=$?
fi
if [ "$TAR_STATUS" -gt 1 ]; then
    echo "错误：业务文件归档失败（tar 退出码 ${TAR_STATUS}），已中止备份" >&2
    exit 1
fi
if [ "$TAR_STATUS" -eq 1 ]; then
    # GNU tar 退出码 1：归档期间部分文件被并发修改；归档仍有效但可能不是同一时刻快照。
    echo "警告：归档期间部分业务文件发生变化，备份可用但一致性取决于写入时间窗" >&2
fi
gzip -t "$WORK_DIR/files.tar.gz"

COMMIT=$(git -C "$APP_DIR" rev-parse HEAD 2>/dev/null || echo unknown)
ALEMBIC_VERSION=$(docker compose exec -T postgres sh -c \
    'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -Atq -v ON_ERROR_STOP=1 -c "SELECT version_num FROM alembic_version"' \
    2>/dev/null | tr -d '[:space:]' || true)
enc_mode="plaintext"
if [ -n "$AGE_RECIPIENT" ]; then
    enc_mode="age"
elif [ -n "$GPG_RECIPIENT" ]; then
    enc_mode="gpg"
fi
{
    echo "created_at_utc=$STAMP"
    echo "git_commit=$COMMIT"
    echo "alembic_version=${ALEMBIC_VERSION:-unknown}"
    echo "encryption=$enc_mode"
    (cd "$WORK_DIR" && sha256sum postgres.sql.gz files.tar.gz)
} > "$WORK_DIR/manifest.txt"

echo "==> [3/4] 加密归档"
encrypt_file() {
    local src=$1
    if [ -n "$AGE_RECIPIENT" ]; then
        age -r "$AGE_RECIPIENT" -o "${src}.age" "$src"
        rm -f -- "$src"
    elif [ -n "$GPG_RECIPIENT" ]; then
        gpg --batch --yes --quiet --encrypt --recipient "$GPG_RECIPIENT" \
            --output "${src}.gpg" "$src"
        rm -f -- "$src"
    elif [ "$ALLOW_PLAINTEXT" = "1" ]; then
        chmod 600 "$src"
        echo "警告：BACKUP_ALLOW_UNENCRYPTED=1，正在输出未加密备份" >&2
    else
        echo "错误：未配置加密方式" >&2
        exit 1
    fi
}
encrypt_file "$WORK_DIR/postgres.sql.gz"
encrypt_file "$WORK_DIR/files.tar.gz"
chmod 700 "$WORK_DIR"
chmod 600 "$WORK_DIR"/*

echo "==> [4/4] 发布备份目录并清理过期副本"
mv -- "$WORK_DIR" "$FINAL_DIR"
trap - EXIT
if [ -n "$UPLOAD_CMD" ]; then
    if ! bash -c "$UPLOAD_CMD" _ "$FINAL_DIR"; then
        echo "错误：备份已落地 $FINAL_DIR，但异地同步失败（请立即告警并补传）" >&2
        exit 1
    fi
fi
find "$BACKUP_ROOT" -mindepth 1 -maxdepth 1 -type d -regextype posix-extended \
    -regex '.*/[0-9]{8}T[0-9]{6}Z' -mtime "+$RETENTION_DAYS" -exec rm -rf -- {} +
# 清理异常中断遗留超过 1 天的临时目录（正常 trap 会即时清理）。
find "$BACKUP_ROOT" -mindepth 1 -maxdepth 1 -type d -name '.tmp-*' \
    -mtime +1 -exec rm -rf -- {} +
echo "备份完成：$FINAL_DIR（保留 ${RETENTION_DAYS} 天；请按 runbook 定期做恢复演练）"
