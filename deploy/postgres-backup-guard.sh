# Read PostgreSQL state before a deployment that may replace its image or migrate.
# A stopped container cannot be backed up with `docker compose exec`; a volume
# without a container is still persistent data and must not be treated as a new DB.
load_postgres_backup_state() {
    local compose_project

    if ! POSTGRES_CONTAINER=$(docker compose ps -q postgres); then
        echo "错误：无法查询运行中的 PostgreSQL 容器" >&2
        return 1
    fi
    if ! POSTGRES_EXISTING_CONTAINERS=$(docker compose ps -aq postgres); then
        echo "错误：无法查询现存的 PostgreSQL 容器" >&2
        return 1
    fi
    if ! compose_project=$(docker compose config --format json | python3 -c \
        'import json, sys; print(json.load(sys.stdin).get("name", ""))'); then
        echo "错误：无法读取 Compose 实际项目名" >&2
        return 1
    fi
    if [ -z "$compose_project" ]; then
        echo "错误：Compose 配置没有有效项目名，无法核验 PostgreSQL 持久卷" >&2
        return 1
    fi
    if ! POSTGRES_DATA_VOLUMES=$(docker volume ls -q \
        --filter "label=com.docker.compose.project=$compose_project" \
        --filter "label=com.docker.compose.volume=pgdata"); then
        echo "错误：无法核验 PostgreSQL 持久卷状态" >&2
        return 1
    fi
}

require_postgres_backup_source() {
    local backup_required=$1
    if [ "$backup_required" != "1" ] || [ -n "$POSTGRES_CONTAINER" ]; then
        return 0
    fi

    if [ -n "$POSTGRES_EXISTING_CONTAINERS" ] || [ -n "$POSTGRES_DATA_VOLUMES" ]; then
        echo "错误：发现既有 PostgreSQL 容器或持久卷，但数据库未运行，无法完成迁移前备份；请先启动并确认数据库健康后重试" >&2
        return 1
    fi

    echo "==> 未发现既有 PostgreSQL 容器或持久卷，新建数据库无需备份"
}
