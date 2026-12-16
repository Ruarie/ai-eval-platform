#!/usr/bin/env bash
set -euo pipefail

# ============================================================
# 服务器一次性初始化脚本（在服务器上以 root 运行一次）
# 适用：Ubuntu/Debian（apt）、CentOS/Rocky/Alma/阿里云 Linux（dnf/yum）
#
# 做什么：
#   1. 安装 Docker + Compose 插件
#   2. 创建 deploy 用户并加入 docker 组
#   3. 生成 SSH key（同一把 key 同时用于：GitHub Actions -> 服务器 和 服务器 -> GitHub 拉取）
#   4. 初始化应用目录并生成 .env
#
# 运行后需要手动完成（脚本末尾会提示）：
#   A. 把公钥加到 GitHub 仓库 Settings -> Deploy keys（只读）
#   B. 在 GitHub 仓库 Settings -> Secrets -> Actions 里配置 SSH_* 变量
# ============================================================

APP_DIR=/opt/ai-eval-platform
DEPLOY_USER=deploy
GIT_REPO=git@github.com:Rue1218/ai-eval-platform.git

if [ "$(id -u)" -ne 0 ]; then
    echo "请以 root 运行：sudo bash server-setup.sh"
    exit 1
fi

echo "==> [1/6] 安装 Docker 与基础环境"
# 若云服务器无 Swap 分区且内存较小，配置 2GB Swap 避免 Docker 构建时 OOM 夯死
if [ "$(free -m | awk '/Swap:/ {print $2}')" -eq 0 ]; then
    echo "未检测到 Swap，创建 2GB 虚拟内存..."
    fallocate -l 2G /swapfile 2>/dev/null || dd if=/dev/zero of=/swapfile bs=1M count=2048
    chmod 600 /swapfile
    mkswap /swapfile
    swapon /swapfile
    if ! grep -q '/swapfile' /etc/fstab; then
        echo '/swapfile none swap sw 0 0' >> /etc/fstab
    fi
fi

if ! command -v docker >/dev/null 2>&1; then
    curl -fsSL https://get.docker.com | sh
else
    echo "Docker 已安装，跳过"
fi
systemctl enable --now docker

echo "==> [2/6] 创建 deploy 用户"
if ! id "$DEPLOY_USER" >/dev/null 2>&1; then
    useradd -m -s /bin/bash "$DEPLOY_USER"
fi
usermod -aG docker "$DEPLOY_USER"

echo "==> [3/6] 生成 deploy 用户 SSH key"
if [ ! -f "/home/$DEPLOY_USER/.ssh/id_ed25519" ]; then
    sudo -u "$DEPLOY_USER" mkdir -p "/home/$DEPLOY_USER/.ssh"
    sudo -u "$DEPLOY_USER" ssh-keygen -t ed25519 -N "" -f "/home/$DEPLOY_USER/.ssh/id_ed25519" -C "$DEPLOY_USER@deploy"
fi
# 公钥加入 authorized_keys（允许 GitHub Actions 以 deploy 身份 SSH 进来）
PUBKEY=$(cat "/home/$DEPLOY_USER/.ssh/id_ed25519.pub")
if ! grep -qF "$PUBKEY" "/home/$DEPLOY_USER/.ssh/authorized_keys" 2>/dev/null; then
    echo "$PUBKEY" >> "/home/$DEPLOY_USER/.ssh/authorized_keys"
fi
chown -R "$DEPLOY_USER:$DEPLOY_USER" "/home/$DEPLOY_USER/.ssh"
chmod 700 "/home/$DEPLOY_USER/.ssh"
chmod 600 "/home/$DEPLOY_USER/.ssh/authorized_keys"

# SSH over 443：国内访问 github.com 22/443 常被重置，走 ssh.github.com:443 更稳
if [ ! -f "/home/$DEPLOY_USER/.ssh/config" ]; then
    cat > "/home/$DEPLOY_USER/.ssh/config" <<EOF
Host github.com
  HostName ssh.github.com
  Port 443
  User git
  IdentityFile ~/.ssh/id_ed25519
  IdentitiesOnly yes
EOF
    chown "$DEPLOY_USER:$DEPLOY_USER" "/home/$DEPLOY_USER/.ssh/config"
    chmod 600 "/home/$DEPLOY_USER/.ssh/config"
fi
# 信任 github.com 主机（走 443）
sudo -u "$DEPLOY_USER" ssh-keyscan ssh.github.com >> "/home/$DEPLOY_USER/.ssh/known_hosts" 2>/dev/null || true

echo "==> [4/6] 初始化应用目录"
mkdir -p "$APP_DIR"
chown "$DEPLOY_USER:$DEPLOY_USER" "$APP_DIR"

echo "==> [5/6] 生成 .env"
if [ ! -f "$APP_DIR/.env" ]; then
    SECRET_KEY=$(openssl rand -hex 32)
    POSTGRES_PASSWORD=$(openssl rand -base64 18 | tr -d '/+=' | head -c 20)
    # LightRAG 适配服务的内部口令：业务接口在口令为空时拒绝，生产必须是随机值。
    LIGHTRAG_API_KEY=$(openssl rand -hex 16)
    # API ↔ Runner 共用的内部令牌：Runner 所有可执行端点都要求它，
    # 留空即 fail-closed（bash 沙箱不可用），首次部署必须生成随机值。
    RUNNER_INTERNAL_TOKEN=$(openssl rand -hex 24)
    # 引导管理员口令随机生成：生产启动守卫会拒绝用 admin123 等公开口令创建管理员。
    BOOTSTRAP_ADMIN_PASSWORD="Ae$(openssl rand -hex 8)9"
    KEY_ENCRYPTION_KEY=""
    if command -v python3 >/dev/null 2>&1; then
        KEY_ENCRYPTION_KEY=$(python3 -c "import base64,os;print(base64.urlsafe_b64encode(os.urandom(32)).decode())")
    elif command -v openssl >/dev/null 2>&1; then
        # 无 python3 的最小系统用 openssl 生成 Fernet 兼容密钥（urlsafe base64，保留 = 填充）。
        KEY_ENCRYPTION_KEY=$(openssl rand -base64 32 | tr '+/' '-_' | tr -d '\n')
    else
        echo "错误：缺少 python3 与 openssl，无法生成 KEY_ENCRYPTION_KEY；请先安装其一" >&2
        exit 1
    fi
    cat > "$APP_DIR/.env" <<EOF
# 生产环境：启动安全守卫对默认签名密钥、弱引导口令 fail-fast。
APP_ENV=production
POSTGRES_USER=aieval
POSTGRES_PASSWORD=$POSTGRES_PASSWORD
POSTGRES_DB=aieval
SECRET_KEY=$SECRET_KEY
BOOTSTRAP_ADMIN_USERNAME=admin
BOOTSTRAP_ADMIN_PASSWORD=$BOOTSTRAP_ADMIN_PASSWORD
KEY_ENCRYPTION_KEY=$KEY_ENCRYPTION_KEY
# 仅全站 HTTPS 时置 true；同时保留 HTTP(80) 入口时保持 false，否则 HTTP 下无法登录。
COOKIE_SECURE=false
# Runner 内部令牌：缺失时 bash 沙箱端点一律 503（fail-closed）。
RUNNER_INTERNAL_TOKEN=$RUNNER_INTERNAL_TOKEN
ACCESS_TOKEN_EXPIRE_MINUTES=720
WS_TICKET_EXPIRE_MINUTES=5
WEB_PORT=80
API_PORT=8000
# API 默认只绑定宿主回环，公网统一走 web 反代；确需外部直连时人工评估后改为 0.0.0.0。
API_BIND_HOST=127.0.0.1
# 生产默认关闭 Swagger/OpenAPI（/docs、/redoc、/openapi.json）。
API_DOCS_ENABLED=false
LIGHTRAG_PORT=9621
# 平台 ↔ LightRAG 适配服务内部口令；未填 LLM/Embedding 时引擎保持未就绪。
LIGHTRAG_API_KEY=$LIGHTRAG_API_KEY
STRESS_PORT=19090
EOF
    chown "$DEPLOY_USER:$DEPLOY_USER" "$APP_DIR/.env"
    chmod 600 "$APP_DIR/.env"
    echo "已生成 $APP_DIR/.env"
    echo "引导管理员 admin 的初始口令已随机生成，见 $APP_DIR/.env 中的 BOOTSTRAP_ADMIN_PASSWORD；首次登录后请立即修改"
else
    echo ".env 已存在，跳过生成"
    # 存量部署补齐 LightRAG 内部口令：空口令时索引、删除和检索会被适配层拒绝。
    # 仅在缺省或为空时补写，不覆盖已有值。
    if ! grep -q '^LIGHTRAG_API_KEY=.\+' "$APP_DIR/.env"; then
        LIGHTRAG_API_KEY=$(openssl rand -hex 16)
        if grep -q '^LIGHTRAG_API_KEY=' "$APP_DIR/.env"; then
            sed -i "s|^LIGHTRAG_API_KEY=.*|LIGHTRAG_API_KEY=$LIGHTRAG_API_KEY|" "$APP_DIR/.env"
        else
            printf '\n# LightRAG 适配服务内部口令（升级补写）\nLIGHTRAG_API_KEY=%s\n' \
                "$LIGHTRAG_API_KEY" >> "$APP_DIR/.env"
        fi
        chown "$DEPLOY_USER:$DEPLOY_USER" "$APP_DIR/.env"
        chmod 600 "$APP_DIR/.env"
        echo "已为存量 .env 补写 LIGHTRAG_API_KEY（重新 up -d 后生效）"
    fi
    # 存量部署未显式配置 API_BIND_HOST 时补写回环绑定；已有值（包括 0.0.0.0）不擅自覆盖，
    # 但给出告警提醒运维核对外部暴露面。
    if ! grep -q '^API_BIND_HOST=' "$APP_DIR/.env"; then
        printf '\n# API 宿主机监听地址（升级补写，默认仅回环）\nAPI_BIND_HOST=127.0.0.1\n' >> "$APP_DIR/.env"
        chown "$DEPLOY_USER:$DEPLOY_USER" "$APP_DIR/.env"
        chmod 600 "$APP_DIR/.env"
        echo "已为存量 .env 补写 API_BIND_HOST=127.0.0.1（重建 api 后生效）"
    elif ! grep -qE '^API_BIND_HOST=(127\.0\.0\.1|::1|localhost)[[:space:]]*$' "$APP_DIR/.env"; then
        echo "警告：存量 .env 的 API_BIND_HOST 不是回环地址，请核对公网是否可直接访问 8000 端口" >&2
    fi
    # 存量部署补齐 Runner 内部令牌：缺失时 api 执行 bash 会被 runner 503 拒绝。
    if ! grep -q '^RUNNER_INTERNAL_TOKEN=.\+' "$APP_DIR/.env"; then
        RUNNER_INTERNAL_TOKEN=$(openssl rand -hex 24)
        if grep -q '^RUNNER_INTERNAL_TOKEN=' "$APP_DIR/.env"; then
            sed -i "s|^RUNNER_INTERNAL_TOKEN=.*|RUNNER_INTERNAL_TOKEN=$RUNNER_INTERNAL_TOKEN|" "$APP_DIR/.env"
        else
            printf '\n# API ↔ Runner 内部令牌（升级补写）\nRUNNER_INTERNAL_TOKEN=%s\n' \
                "$RUNNER_INTERNAL_TOKEN" >> "$APP_DIR/.env"
        fi
        chown "$DEPLOY_USER:$DEPLOY_USER" "$APP_DIR/.env"
        chmod 600 "$APP_DIR/.env"
        echo "已为存量 .env 补写 RUNNER_INTERNAL_TOKEN（重新 up -d 后生效）"
    fi
fi

echo "==> [6/6] 完成"

PUBKEY=$(cat "/home/$DEPLOY_USER/.ssh/id_ed25519.pub")
PRIVKEY="/home/$DEPLOY_USER/.ssh/id_ed25519"

cat <<MSG

============================================================
初始化完成！请手动完成以下两步：

A. 添加 GitHub Deploy Key（只读）：
   打开 https://github.com/Rue1218/ai-eval-platform/settings/keys
   点 "Add deploy key"，粘贴下面公钥，勾选 Allow write access 可不勾（只读即可）：

   $PUBKEY

B. 配置 GitHub Actions Secrets：
   打开 https://github.com/Rue1218/ai-eval-platform/settings/secrets/actions
   新增 5 个 Secret：

   SSH_HOST        服务器公网 IP
   SSH_USER        $DEPLOY_USER
   SSH_PORT        22
   SSH_PRIVATE_KEY 服务器上 $PRIVKEY 的完整内容（整段粘贴）
   SSH_KNOWN_HOSTS 经管理通道核验的目标主机 OpenSSH known_hosts 行（不是部署时即时扫描）

C. 首次部署（二选一）：
   - 在服务器执行：sudo -u $DEPLOY_USER bash $APP_DIR/deploy/deploy.sh
   - 或往仓库 main 分支推一次代码触发 GitHub Actions

   注意：SSH_PRIVATE_KEY 与服务器上 $PRIVKEY 是同一把私钥，
   公钥同时用于 Actions 登录服务器和服务器拉取仓库。
============================================================
MSG
