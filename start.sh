#!/usr/bin/env bash
# 稿匠 · 一键启动（Linux / macOS；Windows 请双击 start.bat）
set -e
cd "$(dirname "$0")"

PY="${PYTHON:-python3}"

if [ ! -x ".venv/bin/python" ]; then
  echo "[1/3] 创建虚拟环境 .venv ..."
  "$PY" -m venv .venv
  echo "[2/3] 安装依赖 ..."
  .venv/bin/python -m pip install --upgrade pip >/dev/null
  .venv/bin/python -m pip install -r requirements.txt || echo "[警告] 依赖安装有失败项，仍可离线启动"
else
  echo "[1/3] 虚拟环境已存在，[2/3] 跳过依赖安装"
fi

echo "[3/3] 启动服务 ..."
exec .venv/bin/python scripts/launch.py "$@"
