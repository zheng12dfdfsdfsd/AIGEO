#!/usr/bin/env bash
# 部署前置校验：GEO_URL_SEAL_KEY 缺失时立即失败，避免 compose 三服务无限重启。
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"

key="${GEO_URL_SEAL_KEY:-}"
if [[ -z "$key" && -f "$ROOT/.env" ]]; then
  key="$(sed -n 's/^[[:space:]]*GEO_URL_SEAL_KEY[[:space:]]*=[[:space:]]*//p' "$ROOT/.env" | tail -n 1)"
  key="${key%$'\r'}"
  key="${key%\"}"
  key="${key#\"}"
  key="${key%\'}"
  key="${key#\'}"
fi

if [[ -z "$key" ]]; then
  cat >&2 <<'EOF'
错误：GEO_URL_SEAL_KEY 未设置。
带签名参数的 URL 必须加密后才能执行，API 与 Worker 也需要同一密钥。

生成命令：
  python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"

然后把结果写入 .env 或导出到当前 shell：
  export GEO_URL_SEAL_KEY="<生成的密钥>"
EOF
  exit 1
fi
