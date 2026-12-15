#!/usr/bin/env bash
# 本地一键启动：API + Worker + 前端开发服务器。
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
VENV="$ROOT/.venv"
PY="$VENV/bin/python"

# 显式加载 .env：按 KEY=VALUE 逐行读取，保留值中的空格、分号等字符，
# 且不覆盖已经导出的环境变量。
if [[ -f "$ROOT/.env" ]]; then
  while IFS= read -r line || [[ -n "$line" ]]; do
    line="${line%$'\r'}"
    [[ "$line" =~ ^[[:space:]]*# ]] && continue
    [[ "$line" =~ ^[[:space:]]*$ ]] && continue
    if [[ "$line" =~ ^[[:space:]]*([A-Za-z_][A-Za-z0-9_]*)[[:space:]]*=(.*)$ ]]; then
      key="${BASH_REMATCH[1]}"
      value="${BASH_REMATCH[2]}"
      if [[ "$value" =~ ^\"(.*)\"$ ]]; then
        value="${BASH_REMATCH[1]}"
      elif [[ "$value" =~ ^\'(.*)\'$ ]]; then
        value="${BASH_REMATCH[1]}"
      fi
      if [[ -z "${!key+x}" ]]; then
        export "$key=$value"
      fi
    fi
  done < "$ROOT/.env"
  echo "已加载 $ROOT/.env"
fi

if [[ ! -x "$PY" ]]; then
  echo "未检测到 .venv，正在安装后端依赖…"
  python3 -m venv "$VENV"
  "$VENV/bin/pip" install -U pip
  "$VENV/bin/pip" install -e "$ROOT/packages/backend[dev]"
fi

if [[ ! -d "$ROOT/packages/frontend/node_modules" ]]; then
  echo "未检测到前端依赖，正在安装…"
  npm --prefix "$ROOT/packages/frontend" install
fi

export DATABASE_URL="${DATABASE_URL:-sqlite:///$ROOT/data/geo.db}"
export CRAWLER_ALLOW_PRIVATE_HOSTS="${CRAWLER_ALLOW_PRIVATE_HOSTS:-false}"
export LOG_LEVEL="${LOG_LEVEL:-INFO}"

pids=()
cleanup() {
  for pid in "${pids[@]:-}"; do
    kill "$pid" 2>/dev/null || true
  done
}
trap cleanup EXIT INT TERM

echo "初始化数据库：$DATABASE_URL"
(cd "$ROOT/packages/backend" && "$PY" -m app.db.init)

echo "启动 API：http://localhost:8000"
(cd "$ROOT/packages/backend" && "$PY" -m uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload) &
pids+=($!)

echo "启动 Worker"
(cd "$ROOT/packages/backend" && "$PY" -m app.worker) &
pids+=($!)

echo "启动前端：http://localhost:5173"
npm --prefix "$ROOT/packages/frontend" run dev -- --host 0.0.0.0 &
pids+=($!)

echo "全部服务已启动，Ctrl+C 退出。"
wait
