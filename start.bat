@echo off
chcp 65001 >nul
setlocal
cd /d "%~dp0"

echo ============================================================
echo  稿匠 · AI 小说创作工作台（本地授权版）一键启动
echo ============================================================

where python >nul 2>nul
if errorlevel 1 (
    echo [错误] 未找到 Python，请先安装 Python 3.10+ 并勾选 "Add Python to PATH"
    pause
    exit /b 1
)

if not exist ".venv\Scripts\python.exe" (
    echo [1/3] 首次运行：创建虚拟环境 .venv ...
    python -m venv .venv
    if errorlevel 1 (
        echo [错误] 虚拟环境创建失败
        pause
        exit /b 1
    )
    echo [2/3] 安装依赖（默认源优先，失败自动切清华镜像；chromadb 为可选）...
    ".venv\Scripts\python.exe" -m pip install --upgrade pip >nul 2>nul
    ".venv\Scripts\python.exe" -m pip install -r requirements.txt
    if errorlevel 1 (
        echo [提示] 默认源安装失败，切换清华镜像重试 ...
        ".venv\Scripts\python.exe" -m pip install -i https://pypi.tuna.tsinghua.edu.cn/simple -r requirements.txt
    )
    if errorlevel 1 (
        echo [警告] 依赖安装仍有失败项，服务可能仍可启动（离线 mock 模式）
    )
) else (
    echo [1/3] 虚拟环境已存在
    echo [2/3] 跳过依赖安装
)

echo [3/3] 启动服务（浏览器将自动打开 127.0.0.1:8000）...
".venv\Scripts\python.exe" scripts\launch.py %*

echo.
echo 服务已停止。已生成章节保存在 data\ 与 output\，可再次启动断点续跑。
pause
