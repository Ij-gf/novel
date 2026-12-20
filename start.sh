#!/usr/bin/env bash
# 稿匠 · 一键启动（Linux / macOS；Windows 请双击 start.bat）
set -e
cd "$(dirname "$0")"

PY="${PYTHON:-python3}"

if [ ! -x ".venv/bin/python" ]; then
  echo "[1/3] 创建虚拟环境 .venv ..."
  "$PY" -m venv .venv
  echo "[2/3] 安装依赖（默认源优先，失败自动切清华镜像）..."
  .venv/bin/python -m pip install --upgrade pip >/dev/null 2>&1 || true
  if ! .venv/bin/python -m pip install -r requirements.txt; then
    echo "[提示] 默认源安装失败，切换清华镜像重试 ..."
    .venv/bin/python -m pip install -i https://pypi.tuna.tsinghua.edu.cn/simple -r requirements.txt \
      || echo "[警告] 依赖安装仍有失败项，仍可离线启动（mock 模式）"
  fi
else
  echo "[1/3] 虚拟环境已存在，[2/3] 跳过依赖安装"
fi

echo "[3/3] 启动服务 ..."
exec .venv/bin/python scripts/launch.py "$@"
