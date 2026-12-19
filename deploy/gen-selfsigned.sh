#!/usr/bin/env bash
# 生成 HTTPS 自签证书（宿主机执行；容器以只读方式挂载，不依赖自定义镜像）。
#
# 生产入口是内网 IP，无法申请公有证书；证书落在 ./data/https，重建容器不换，
# 客户端首次访问会提示不受信任，导入 server.crt 到"受信任的根证书颁发机构"即可消除。
set -euo pipefail

APP_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
CERT_DIR="$APP_DIR/data/https"

read_env() {
  local key="$1" fallback="$2" value
  value="$(awk -F= -v k="$key" '$0 ~ "^"k"=" {print substr($0, index($0,"=")+1)}' "$APP_DIR/.env" 2>/dev/null | tail -1)"
  printf '%s' "${value:-$fallback}"
}

HOST="${HTTPS_HOST:-$(read_env HTTPS_HOST 127.0.0.1)}"
mkdir -p "$CERT_DIR"

if [ -f "$CERT_DIR/server.crt" ] && [ -f "$CERT_DIR/server.key" ]; then
  echo "自签证书已存在，跳过：$CERT_DIR/server.crt"
  exit 0
fi

# SAN 必须与 HTTPS_HOST 类型一致：IP 用 IP:，域名用 DNS:，否则浏览器/客户端
# 即使信任该证书也会因名称不匹配拒绝。localhost 始终保留，便于宿主机自检。
if [[ "$HOST" =~ ^[0-9]+\.[0-9]+\.[0-9]+\.[0-9]+$ ]] || [[ "$HOST" == *:* ]]; then
  SAN="IP:$HOST,DNS:localhost"
else
  SAN="DNS:$HOST,DNS:localhost"
fi

openssl req -x509 -nodes -newkey rsa:2048 -days 3650 \
  -keyout "$CERT_DIR/server.key" -out "$CERT_DIR/server.crt" \
  -subj "/CN=$HOST" -addext "subjectAltName=$SAN"
chmod 600 "$CERT_DIR/server.key"
echo "已生成自签证书 CN=$HOST（SAN: $SAN）"
