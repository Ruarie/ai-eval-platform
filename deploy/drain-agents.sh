#!/usr/bin/env bash
# 由 deploy.sh 在同一 shell source；描述符 8 的排他锁持续到部署进程退出。
# 不删除锁文件、不强行取消回合；任一检查失败都阻止容器更新。

stop_idle_legacy_api() {
    # 旧 API 不认识文件锁：在其容器内持有 PG 表锁，封闭“检查空闲后又收到输入”的竞态。
    local api_container=$1 timeout_seconds=$2 started=$SECONDS active code pid input output barrier
    barrier=$(cat "${BASH_SOURCE[0]%/*}/legacy_agent_barrier.py") || return 1
    while true; do
        coproc LEGACY_BARRIER { docker exec -i "$api_container" python -u -c "$barrier"; }
        pid=$LEGACY_BARRIER_PID
        input=${LEGACY_BARRIER[1]}
        output=${LEGACY_BARRIER[0]}
        code=1
        if IFS= read -r -t 15 active <&"$output" && [[ "$active" =~ ^[0-9]+$ ]]; then
            if [ "$active" -eq 0 ]; then
                echo "==> 旧 API 已在数据库屏障内确认空闲，执行首次升级停机"
                # 即使 stop 超时也登记恢复责任，退出时只恢复本次主动停止的原容器。
                LEGACY_API_STOPPED=$api_container
                timeout 35 docker stop --time 20 "$api_container" >/dev/null && code=0
            else
                code=2
            fi
        fi
        # 关闭输入发送 EOF：放弃本次尝试时释放事务，停机成功时避免向已退出进程写管道。
        exec {input}>&-
        exec {output}<&-
        wait "$pid" 2>/dev/null || true
        if [ "$code" -eq 0 ]; then
            return 0
        fi
        if [ "$code" -ne 2 ]; then
            echo "错误：旧 API 首次升级检查或停机失败，未继续更新容器" >&2
            return 1
        fi
        if (( SECONDS - started >= timeout_seconds )); then
            echo "错误：旧 API 仍有 $active 个活动回合或专家运行，本次不停止服务" >&2
            return 1
        fi
        echo "==> 等待旧 API 的 $active 个活动回合或专家运行结束"
        sleep 2
    done
}

restore_legacy_api() {
    # 后续更新失败且旧容器尚未被替换时恢复服务；手动停止的服务没有此标记。
    local running
    [ -n "${LEGACY_API_STOPPED:-}" ] || return 0
    running=$(docker inspect --format '{{.State.Running}}' "$LEGACY_API_STOPPED" 2>/dev/null) || return 0
    if [ "$running" = "false" ]; then
        echo "==> 恢复本次首次升级停止的旧 API"
        docker start "$LEGACY_API_STOPPED" >/dev/null || echo "错误：旧 API 自动恢复失败，需要检查容器状态" >&2
    fi
}

verify_bootstrap_api() {
    # 首次升级必须等新 API 加载准入保护并恢复健康，才能写入成功部署基准。
    local attempt
    [ -n "${LEGACY_API_STOPPED:-}" ] || return 0
    for attempt in $(seq 1 30); do
        # 按文件检查独立准入模块，避免 app.agent.__init__ 冷启动整个 LangGraph/供应商依赖。
        if timeout 15 docker compose exec -T api python -c 'import json, os, runpy, urllib.request; assert callable(runpy.run_path("app/agent/deploy_guard.py")["turn_admission"]); result = json.load(urllib.request.urlopen("http://127.0.0.1:8000/api/health", timeout=3)); assert result["status"] == "ok" and result["commit"] == os.environ["BUILD_VERSION"]' >/dev/null 2>&1; then
            echo "==> 首次升级后的 API 已加载部署保护并恢复健康"
            return 0
        fi
        sleep 2
    done
    echo "错误：首次升级后的 API 未通过健康与部署保护检查，不推进成功基准" >&2
    return 1
}

target_image_id() {
    # 从 Compose 插值结果读取，包含环境文件设定的本地镜像名。
    local target
    target=$(docker compose config --format json | python3 -c \
        'import json, sys; print(json.load(sys.stdin)["services"][sys.argv[1]]["image"])' "$1") || return 1
    docker image inspect --format '{{.Id}}' "$target"
}

container_paused_or_status() {
    # 输出 "是否暂停|健康状态或容器状态"；保持兼容只返回健康文案的测试替身。
    docker inspect --format '{{.State.Paused}}|{{if .State.Health}}{{.State.Health.Status}}{{else}}{{.State.Status}}{{end}}' "$1" 2>/dev/null || true
}

verify_deployed_api_health() {
    # 正常滚动更新也要等 API 容器健康检查通过再写成功基准。旧流程只在
    # “首次升级停机”场景检查；docker compose up -d 在容器创建后即返回，
    # 迁移失败或配置错误导致的崩溃循环会被误记为成功，并成为下次增量基准。
    local attempt containers container all_healthy unhealthy expected_image image
    local api_deployed=0 all_containers state_info paused status inspected
    if [[ " ${DEPLOY_SERVICES[*]:-} " == *" api "* ]]; then
        api_deployed=1
        expected_image=$(target_image_id api) || return 1
    fi
    for attempt in $(seq 1 210); do
        if ! containers=$(docker compose ps -q api 2>/dev/null); then
            echo "错误：无法查询 API 容器状态，不推进成功基准" >&2
            return 1
        fi
        if [ -z "$containers" ]; then
            if [ "$api_deployed" != "1" ]; then
                # API 未纳入本轮部署且没有运行实例：尊重用户主动停止/暂停状态。
                echo "==> API 未纳入本次部署且未运行，跳过健康检查"
                return 0
            fi
            # 本轮创建但已退出/崩溃的容器快速失败，不等满 420 秒。
            if ! all_containers=$(docker compose ps --all -q api 2>/dev/null); then
                echo "错误：无法查询 API 历史容器状态，不推进成功基准" >&2
                return 1
            fi
            for container in $all_containers; do
                state_info=$(container_paused_or_status "$container")
                paused="${state_info%%|*}"
                status="${state_info#*|}"
                if [ "$paused" = "true" ] || [ "$status" = "unhealthy" ] || [ "$status" = "exited" ] || [ "$status" = "dead" ]; then
                    echo "错误：API 容器启动后异常退出或暂停，不推进成功基准" >&2
                    docker compose logs --tail=80 api >&2 || true
                    return 1
                fi
            done
            sleep 2
            continue
        fi
        all_healthy=1
        unhealthy=0
        inspected=0
        for container in $containers; do
            state_info=$(container_paused_or_status "$container")
            paused="${state_info%%|*}"
            status="${state_info#*|}"
            if [ "$paused" = "true" ]; then
                if [ "$api_deployed" = "1" ]; then
                    echo "错误：本轮部署的 API 容器处于暂停状态，不推进成功基准" >&2
                    return 1
                fi
                # 未纳入本轮部署的暂停容器属于用户保留状态，不参与健康检查。
                continue
            fi
            inspected=1
            image=$(docker inspect --format '{{.Image}}' "$container" 2>/dev/null || true)
            if [ "$status" != "healthy" ] \
                || { [ -n "${expected_image:-}" ] && [ "$image" != "$expected_image" ]; } \
                || ! timeout 12 docker exec "$container" python -c \
                'import urllib.request; urllib.request.urlopen("http://127.0.0.1:8000/api/ready", timeout=4).close()' >/dev/null 2>&1; then
                all_healthy=0
            fi
            if [ "$status" = "unhealthy" ] || [ "$status" = "exited" ] || [ "$status" = "dead" ]; then
                unhealthy=1
            fi
        done
        if [ "$inspected" = "0" ] && [ "$api_deployed" != "1" ]; then
            echo "==> API 未纳入本次部署且仅保留暂停容器，跳过健康检查"
            return 0
        fi
        if [ "$all_healthy" = "1" ]; then
            echo "==> API 容器健康检查通过"
            return 0
        fi
        if [ "$unhealthy" = "1" ]; then
            echo "错误：存在不健康的 API 容器，不推进成功基准" >&2
            docker compose logs --tail=80 api >&2 || true
            return 1
        fi
        sleep 2
    done
    echo "错误：API 未在 420 秒内通过健康检查，不推进成功基准" >&2
    docker compose logs --tail=80 api >&2 || true
    return 1
}

verify_deployed_worker_health() {
    # Docker 健康状态可能缓存上一个探测结果；部署再对每个运行实例现场检查。
    local attempt containers container all_ready image expected_image worker_deployed=0 all_containers
    local state_info paused status inspected
    if [[ " ${DEPLOY_SERVICES[*]:-} " == *" worker "* ]]; then
        worker_deployed=1
        expected_image=$(target_image_id worker) || return 1
    fi
    for attempt in $(seq 1 45); do
        # ps -q 会包含暂停容器；未部署的暂停实例由循环内按保留状态跳过。
        if ! containers=$(docker compose ps -q worker 2>/dev/null); then
            echo "错误：无法查询 Worker 容器状态，不推进成功基准" >&2
            return 1
        fi
        if [ -z "$containers" ]; then
            if [ "$worker_deployed" != "1" ]; then
                echo "==> Worker 未纳入本次部署且未运行，跳过心跳检查"
                return 0
            fi
            if ! all_containers=$(docker compose ps --all -q worker 2>/dev/null); then
                echo "错误：无法查询 Worker 历史容器状态，不推进成功基准" >&2
                return 1
            fi
            for container in $all_containers; do
                state_info=$(container_paused_or_status "$container")
                paused="${state_info%%|*}"
                status="${state_info#*|}"
                if [ "$paused" = "true" ] || [ "$status" = "unhealthy" ] || [ "$status" = "exited" ] || [ "$status" = "dead" ]; then
                    echo "错误：Worker 容器启动后异常退出或暂停，不推进成功基准" >&2
                    docker compose logs --tail=80 worker >&2 || true
                    return 1
                fi
            done
            sleep 2
            continue
        fi
        all_ready=1
        inspected=0
        for container in $containers; do
            state_info=$(container_paused_or_status "$container")
            paused="${state_info%%|*}"
            status="${state_info#*|}"
            if [ "$paused" = "true" ]; then
                if [ "$worker_deployed" = "1" ]; then
                    echo "错误：本轮部署的 Worker 容器处于暂停状态，不推进成功基准" >&2
                    return 1
                fi
                continue
            fi
            inspected=1
            image=$(docker inspect --format '{{.Image}}' "$container" 2>/dev/null || true)
            if { [ -n "${expected_image:-}" ] && [ "$image" != "$expected_image" ]; } \
                || [ "$status" = "unhealthy" ] || [ "$status" = "exited" ] || [ "$status" = "dead" ] \
                || ! timeout 10 docker exec "$container" python -m app.health >/dev/null 2>&1; then
                all_ready=0
            fi
        done
        if [ "$inspected" = "0" ] && [ "$worker_deployed" != "1" ]; then
            echo "==> Worker 未纳入本次部署且仅保留暂停容器，跳过心跳检查"
            return 0
        fi
        if [ "$all_ready" = "1" ]; then
            echo "==> Worker 目标容器轮询与心跳验证通过"
            return 0
        fi
        sleep 2
    done
    echo "错误：Worker 镜像、轮询或心跳未通过检查，不推进成功基准" >&2
    docker compose logs --tail=80 worker >&2 || true
    return 1
}

verify_entry_health() {
    # 端到端冒烟：经 web Nginx 反向代理访问 /api/health 与首页，校验返回 commit。
    # 容器内 /api/ready 通过不代表浏览器入口链路可用；此处覆盖 web→api 代理与静态入口。
    local attempt web_containers web_container state_info paused status health commit
    local api_containers api_container api_state api_deployed=0 api_available=0
    local web_deployed=0 commit_target=""
    if [[ " ${DEPLOY_SERVICES[*]:-} " == *" web "* ]]; then
        web_deployed=1
    fi
    # 只有本轮重建了 API 时才要求 commit 等于目标提交；仅更新 Web/Worker 时
    # API 容器仍运行上一成功镜像，其 commit 保持旧值属于预期行为。
    if [[ " ${DEPLOY_SERVICES[*]:-} " == *" api "* ]]; then
        api_deployed=1
        commit_target="$DEPLOY_COMMIT"
    fi
    if ! web_containers=$(docker compose ps -q web 2>/dev/null); then
        echo "错误：无法查询 Web 容器状态，不推进成功基准" >&2
        return 1
    fi
    if [ -z "$web_containers" ]; then
        if [ "$web_deployed" = "1" ]; then
            echo "错误：本轮部署了 Web 但未找到运行中的容器，不推进成功基准" >&2
            return 1
        fi
        echo "==> Web 未运行且未纳入本次部署，跳过入口冒烟"
        return 0
    fi
    web_container=${web_containers%%$'\n'*}
    state_info=$(container_paused_or_status "$web_container")
    paused="${state_info%%|*}"
    status="${state_info#*|}"
    if [ "$paused" = "true" ] || [ "$status" = "exited" ] || [ "$status" = "dead" ] || [ "$status" = "unhealthy" ]; then
        if [ "$web_deployed" = "1" ]; then
            echo "错误：本轮部署的 Web 容器状态异常（${status}），不推进成功基准" >&2
            return 1
        fi
        echo "==> Web 未纳入本次部署且处于保留状态，跳过入口冒烟"
        return 0
    fi
    # API 被人工停止/暂停且未纳入本轮部署时，Nginx 反代 502 属保留状态；
    # 此时只校验首页，避免让仅更新 Web/Worker 的部署被误判失败。
    if [ "$api_deployed" = "1" ]; then
        api_available=1
    else
        if ! api_containers=$(docker compose ps -q api 2>/dev/null); then
            echo "错误：无法查询 API 容器状态，不推进成功基准" >&2
            return 1
        fi
        if [ -n "$api_containers" ]; then
            api_container=${api_containers%%$'\n'*}
            api_state=$(container_paused_or_status "$api_container")
            if [ "${api_state%%|*}" != "true" ] \
                && [ "${api_state#*|}" != "exited" ] \
                && [ "${api_state#*|}" != "dead" ] \
                && [ "${api_state#*|}" != "unhealthy" ]; then
                api_available=1
            fi
        fi
    fi
    for attempt in $(seq 1 15); do
        if [ "$api_available" = "1" ]; then
            if health=$(timeout 10 docker compose exec -T web wget -qO- http://127.0.0.1/api/health 2>/dev/null) \
                && timeout 10 docker compose exec -T web wget -q -O /dev/null http://127.0.0.1/ 2>/dev/null; then
                commit=""
                if commit=$(printf '%s' "$health" | python3 -c '
import json
import sys

try:
    data = json.load(sys.stdin)
except ValueError:
    raise SystemExit(1)
if not isinstance(data, dict) or data.get("status") != "ok":
    raise SystemExit(1)
commit = str(data.get("commit") or "")
target = sys.argv[1]
if target:
    if not commit or commit == "unknown":
        raise SystemExit(1)
    if min(len(commit), len(target)) < 7:
        raise SystemExit(1)
    if not (target == commit or target.startswith(commit) or commit.startswith(target)):
        raise SystemExit(1)
print(commit or "unknown")
' "$commit_target"); then
                    echo "==> 入口冒烟通过：web→api 代理与首页正常（commit=${commit}）"
                    return 0
                fi
            fi
        elif timeout 10 docker compose exec -T web wget -q -O /dev/null http://127.0.0.1/ 2>/dev/null; then
            echo "==> 入口冒烟通过：首页正常（API 未运行且未纳入本轮部署，跳过 /api/health）"
            return 0
        fi
        sleep 2
    done
    echo "错误：经 Web 入口的首页或 /api/health 未通过冒烟（目标 ${DEPLOY_COMMIT}），不推进成功基准" >&2
    docker compose logs --tail=40 web >&2 || true
    return 1
}


drain_agent_turns() {
    local api_container data_root timeout_seconds started active running guard_status=0
    timeout_seconds=${DEPLOY_AGENT_DRAIN_TIMEOUT:-600}
    if ! [[ "$timeout_seconds" =~ ^[1-9][0-9]*$ ]]; then
        echo "错误：DEPLOY_AGENT_DRAIN_TIMEOUT 必须为正整数" >&2
        return 1
    fi
    api_container=$(docker compose ps -q api) || return 1
    # 首次部署或用户已停止 API 时，没有可接收新回合的服务。
    [ -n "$api_container" ] || return 0
    if [[ "$api_container" == *$'\n'* ]]; then
        echo "错误：首次升级与部署准入仅支持单 API 容器" >&2
        return 1
    fi
    running=$(docker inspect --format '{{.State.Running}}' "$api_container") || return 1
    if [ "$running" = "false" ]; then
        return 0
    fi
    [ "$running" = "true" ] || return 1
    # 仅模块明确缺失时进入首次升级；导入故障或 Docker 失败不能当成旧版本放行。
    #
    # 容器刚重建时 python 首次导入 app.*（配置 + 连库）可能超过 15s，单次探测会把
    # 「正在启动」误判成「没有准入能力」，历史上导致部署在这里反复失败。改为
    # 有上限地重试：容器仍在起时多等几轮，真正缺模块（exit 3）立即放行。
    local guard_status=0 attempt
    for attempt in 1 2 3 4 5 6; do
        guard_status=0
        timeout 20 docker exec "$api_container" python -c 'import pathlib, runpy, sys; path = pathlib.Path("app/agent/deploy_guard.py"); namespace = runpy.run_path(str(path)) if path.is_file() else sys.exit(3); assert callable(namespace["turn_admission"])' >/dev/null 2>&1 || guard_status=$?
        if [ "$guard_status" = 0 ] || [ "$guard_status" = 3 ]; then
            break
        fi
        if [ "$attempt" -lt 6 ]; then
            echo "==> API 准入检查未就绪（第 $attempt 次，状态 $guard_status），5 秒后重试"
            sleep 5
        fi
    done
    if [ "$guard_status" != 0 ] && [ "$guard_status" != 3 ]; then
        echo "错误：无法确认 API 部署准入能力，未更新容器" >&2
        return 1
    fi
    # 锁路径必须与运行中 API 配置一致，不能仅根据默认挂载猜测（同样容忍启动期）。
    local data_dir_ok=1
    for attempt in 1 2 3 4 5 6; do
        if docker exec "$api_container" python -c 'from app.config import settings; assert settings.data_dir == "/data"' >/dev/null 2>&1; then
            data_dir_ok=0
            break
        fi
        [ "$attempt" -lt 6 ] && sleep 5
    done
    if [ "$data_dir_ok" != 0 ]; then
        echo "错误：API 数据目录不符合 /data 部署契约，无法协调回合准入" >&2
        return 1
    fi
    data_root=$(docker inspect --format '{{range .Mounts}}{{if eq .Destination "/data"}}{{.Source}}{{end}}{{end}}' "$api_container") || return 1
    if [ -z "$data_root" ] || [ ! -d "$data_root" ]; then
        echo "错误：无法确认 API 的共享数据目录，拒绝更新容器" >&2
        return 1
    fi
    exec 8>"$data_root/.agent-deploy.lock" || return 1
    if ! flock -w "$timeout_seconds" 8; then
        echo "错误：等待新回合提交事务退出超时，未更新容器" >&2
        return 1
    fi
    # 标记部署准入锁已持有：后续可安全回收空闲 Worker/Runner，而不影响在途回合。
    export DEPLOY_ADMISSION_LOCKED=1
    if [ "$guard_status" = 3 ]; then
        stop_idle_legacy_api "$api_container" "$timeout_seconds"
        return $?
    fi
    started=$SECONDS
    echo "==> 已暂停新回合准入，等待现有 Agent 回合结束（最多 ${timeout_seconds}s）"
    while true; do
        # 数据库偶发 load 高时 psql 会被 cancel，单次失败不代表读不到：重试几次再判定。
        active=""
        read_ok=0
        for attempt in 1 2 3 4 5; do
            if active=$(timeout 20 docker compose exec -T postgres sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -Atq -v ON_ERROR_STOP=1 -c "SELECT count(*) FROM agent_runtime_state WHERE active_turn IS NOT NULL"' 2>/dev/null); then
                active=${active//$'\r'/}
                if [[ "$active" =~ ^[0-9]+$ ]]; then
                    read_ok=1
                    break
                fi
            fi
            [ "$attempt" -lt 5 ] && sleep 3
        done
        if [ "$read_ok" != 1 ]; then
            echo "错误：连续 5 次无法读取活动回合（数据库繁忙或连接中断），未更新容器" >&2
            return 1
        fi
        if ! [[ "$active" =~ ^[0-9]+$ ]]; then
            echo "错误：活动回合计数无效，未更新容器" >&2
            return 1
        fi
        if [ "$active" -eq 0 ]; then
            echo "==> Agent 回合已清空，开始服务更新"
            return 0
        fi
        if (( SECONDS - started >= timeout_seconds )); then
            echo "错误：仍有 $active 个活动回合，已取消本次部署；不会中断会话" >&2
            return 1
        fi
        echo "==> 等待 $active 个活动回合结束"
        sleep 2
    done
}


drain_worker_tasks() {
    # 更新 Worker 前等待 testcase / 页面 AI / 数据集导入在途任务结束。
    # Worker 在领取前尝试 .agent-deploy.lock 共享锁，部署排空期间不会领新任务；
    # 因此此处计数清空后再重建 Worker 容器，不会丢失正在执行的任务。
    local timeout_seconds=${DEPLOY_WORKER_DRAIN_TIMEOUT:-600}
    local started active read_ok attempt worker_container worker_state worker_data_root
    if ! [[ "$timeout_seconds" =~ ^[1-9][0-9]*$ ]]; then
        echo "错误：DEPLOY_WORKER_DRAIN_TIMEOUT 必须为正整数" >&2
        return 1
    fi
    if ! worker_container=$(docker compose ps -q worker); then
        echo "错误：无法查询 Worker 容器状态，不更新容器" >&2
        return 1
    fi
    if [ -z "$worker_container" ]; then
        return 0
    fi
    worker_container=${worker_container%%$'\n'*}
    worker_state=$(container_paused_or_status "$worker_container")
    if [ -z "$worker_state" ]; then
        echo "错误：无法确认 Worker 容器状态，未更新容器" >&2
        return 1
    fi
    if [ "${worker_state%%|*}" = "true" ]; then
        # 暂停容器由 deploy.sh 保留原状态、不会重建，无需也不应等待其任务。
        echo "==> Worker 处于保留的暂停状态，跳过在途任务排空"
        return 0
    fi
    if [ "${worker_state#*|}" = "exited" ] || [ "${worker_state#*|}" = "dead" ] \
        || [ "${worker_state#*|}" = "unhealthy" ]; then
        echo "错误：Worker 容器状态异常（${worker_state#*|}），未更新容器" >&2
        return 1
    fi
    # 正常路径下 drain_agent_turns 已持有部署准入锁；API 容器缺失或被人工停止时
    # 它可能提前返回，此时从 Worker 的 /data 挂载补取排他锁，阻塞新领取。
    if [ "${DEPLOY_ADMISSION_LOCKED:-0}" != "1" ]; then
        if ! worker_data_root=$(docker inspect --format \
            '{{range .Mounts}}{{if eq .Destination "/data"}}{{.Source}}{{end}}{{end}}' \
            "$worker_container"); then
            echo "错误：无法确认 Worker 数据目录，未更新容器" >&2
            return 1
        fi
        if [ -z "$worker_data_root" ] || [ ! -d "$worker_data_root" ]; then
            echo "错误：Worker 数据目录不可用，拒绝更新容器" >&2
            return 1
        fi
        exec 8>"$worker_data_root/.agent-deploy.lock" || return 1
        if ! flock -w "$timeout_seconds" 8; then
            echo "错误：等待 Worker 部署准入锁超时，未更新容器" >&2
            return 1
        fi
        export DEPLOY_ADMISSION_LOCKED=1
    fi
    started=$SECONDS
    echo "==> 等待 Worker 在途任务结束（最多 ${timeout_seconds}s）"
    while true; do
        active=""
        read_ok=0
        for attempt in 1 2 3 4 5; do
            if active=$(timeout 20 docker compose exec -T postgres sh -c \
                'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -Atq -v ON_ERROR_STOP=1' <<'SQL' 2>/dev/null
SELECT (SELECT count(*) FROM tasks WHERE status = 'running')
     + (SELECT count(*) FROM case_ai_jobs WHERE status = 'running')
     + (SELECT count(*) FROM dataset_imports WHERE status IN ('downloading', 'validating', 'parsing'));
SQL
            ); then
                active=${active//$'\r'/}
                active=$(printf '%s' "$active" | tr -d '[:space:]')
                if [[ "$active" =~ ^[0-9]+$ ]]; then
                    read_ok=1
                    break
                fi
            fi
            [ "$attempt" -lt 5 ] && sleep 3
        done
        if [ "$read_ok" != 1 ]; then
            echo "错误：连续 5 次无法读取 Worker 在途任务（数据库繁忙或连接中断），未更新容器" >&2
            return 1
        fi
        if [ "$active" -eq 0 ]; then
            echo "==> Worker 无在途任务，开始服务更新"
            return 0
        fi
        if (( SECONDS - started >= timeout_seconds )); then
            echo "错误：仍有 $active 个 Worker 在途任务，已取消本次部署；不会中断任务" >&2
            return 1
        fi
        echo "==> 等待 $active 个 Worker 在途任务结束"
        sleep 2
    done
}


recycle_idle_runner() {
    # 仅持有部署准入锁且本轮不重建 Runner 时调用：清空已结束收据并轮换代次，
    # 防止寿命较长的 Runner 累计到 MAX_EXECUTION_RECORDS 后新执行永久 BUSY。
    # 回收失败（例如仍有运行中执行）只告警，不阻断部署。
    local runner_container output
    runner_container=$(docker compose ps -q runner 2>/dev/null || true)
    [ -n "$runner_container" ] || return 0
    if output=$(timeout 15 docker compose exec -T runner python -m runner.recycle 2>&1); then
        echo "==> Runner 执行收据已回收：${output}"
    else
        echo "警告：Runner 执行收据未回收（可能仍有运行中执行），不阻塞部署：${output}" >&2
    fi
    return 0
}
