"""干净环境安装闸门（可发布性硬校验）

流程：
1. 用当前解释器创建全新 venv（不继承 site-packages / 不继承仓库 .venv）；
2. 从官方 PyPI 安装 requirements.txt；失败自动切清华镜像并记录实际使用的源；
3. 安装 pytest（同样官方优先、镜像回退）；
4. 校验 pip freeze 中 9 个运行时 pin 的版本完全一致；
5. 在干净 venv 中执行 pytest 全量；
6. 做一次最小启动冒烟（ASGI 应用创建 + /api/status）。

任何一步失败都以非零退出。

用法：
    python scripts/check_clean_install.py
    python scripts/check_clean_install.py --keep --json-out /tmp/clean.json
"""

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Dict, List, Tuple

ROOT = Path(__file__).resolve().parents[1]
OFFICIAL = "https://pypi.org/simple"
MIRROR = "https://pypi.tuna.tsinghua.edu.cn/simple"
PACKAGE_RE = re.compile(r"^([A-Za-z0-9_.\-]+)(\[[^\]]+\])?==([^\s;#]+)")


def parse_pins(path: Path) -> Dict[str, Tuple[str, str]]:
    pins: Dict[str, Tuple[str, str]] = {}
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.split("#", 1)[0].strip()
        if not line or line.startswith("-"):
            continue
        match = PACKAGE_RE.match(line)
        if match:
            name, _extra, version = match.groups()
            pins[name.lower()] = (name, version)
    return pins


def _run(cmd: List[str], cwd: Path = ROOT, env: Dict[str, str] = None, timeout: int = 1800):
    return subprocess.run(
        cmd, cwd=str(cwd), env=env, capture_output=True, text=True, timeout=timeout
    )


def _pip_install(python: Path, args: List[str], label: str) -> Dict[str, object]:
    attempts = []
    for source, index in (("pypi.org", OFFICIAL), ("pypi.tuna.tsinghua.edu.cn", MIRROR)):
        started = time.time()
        result = _run([
            str(python), "-m", "pip", "install", "--disable-pip-version-check",
            "--no-input", "-i", index, *args,
        ])
        attempts.append({
            "source": source,
            "ok": result.returncode == 0,
            "seconds": round(time.time() - started, 1),
            "error": "" if result.returncode == 0 else (result.stderr or result.stdout)[-1500:],
        })
        if result.returncode == 0:
            return {"ok": True, "source": source, "attempts": attempts}
    print(f"[失败] {label} 安装失败", file=sys.stderr)
    print(attempts[-1]["error"], file=sys.stderr)
    return {"ok": False, "source": "none", "attempts": attempts}


def _freeze(python: Path) -> Dict[str, str]:
    result = _run([str(python), "-m", "pip", "freeze"])
    installed = {}
    for line in result.stdout.splitlines():
        if "==" in line:
            name, version = line.strip().split("==", 1)
            installed[name.lower()] = version
    return installed


def main() -> int:
    parser = argparse.ArgumentParser(description="干净环境安装闸门")
    parser.add_argument("--keep", action="store_true", help="保留临时 venv 便于排查")
    parser.add_argument("--json-out", default="", help="把结果 JSON 写入指定文件")
    args = parser.parse_args()

    work = Path(tempfile.mkdtemp(prefix="gaojiang_clean_install_"))
    venv_dir = work / ".venv"
    home = work / "home"
    home.mkdir(parents=True, exist_ok=True)
    report: Dict[str, object] = {"workdir": str(work), "python": sys.version.split()[0]}
    started = time.time()

    print(f"[1/6] 创建干净 venv: {venv_dir}")
    created = _run([sys.executable, "-m", "venv", str(venv_dir)], cwd=work)
    if created.returncode != 0:
        print(created.stderr, file=sys.stderr)
        report["error"] = "venv 创建失败"
        _finish(report, args, work, started)
        return 1
    vpy = venv_dir / ("Scripts/python.exe" if os.name == "nt" else "bin/python")

    print("[2/6] 安装 requirements.txt（官方 PyPI 优先）")
    install_main = _pip_install(vpy, ["-r", str(ROOT / "requirements.txt")], "requirements.txt")
    report["requirements_install"] = install_main
    if not install_main["ok"]:
        _finish(report, args, work, started)
        return 1

    print("[3/6] 安装 pytest")
    install_test = _pip_install(vpy, ["pytest==9.2.0"], "pytest")
    report["pytest_install"] = install_test
    if not install_test["ok"]:
        _finish(report, args, work, started)
        return 1

    print("[4/6] 校验 9 个运行时 pin 的安装版本")
    expected = parse_pins(ROOT / "requirements.txt")
    installed = _freeze(vpy)
    mismatches = {
        name: {"expected": version, "installed": installed.get(name.lower())}
        for name, (_original, version) in expected.items()
        if installed.get(name.lower()) != version
    }
    report["pin_check"] = {"expected": len(expected), "mismatches": mismatches}
    if mismatches:
        print(f"[失败] 版本不一致: {mismatches}", file=sys.stderr)
        _finish(report, args, work, started)
        return 1

    print("[5/6] 干净 venv 中执行 pytest")
    env = os.environ.copy()
    env.update({
        "GAOJIANG_HOME": str(home),
        "GAOJIANG_MOCK": "1",
        "GAOJIANG_TEST_MODE": "1",
        "GAOJIANG_TRIAL_DIR": str(home / "trial"),
        "PYTHONPATH": str(ROOT),
    })
    pytest_started = time.time()
    pytest_result = _run([str(vpy), "-m", "pytest", "-q"], cwd=ROOT, env=env)
    report["pytest"] = {
        "ok": pytest_result.returncode == 0,
        "seconds": round(time.time() - pytest_started, 1),
        "tail": (pytest_result.stdout or "")[-500:],
        "error": "" if pytest_result.returncode == 0 else (pytest_result.stderr or "")[-800:],
    }
    if pytest_result.returncode != 0:
        print(report["pytest"]["tail"], file=sys.stderr)
        print(report["pytest"]["error"], file=sys.stderr)
        _finish(report, args, work, started)
        return 2

    print("[6/6] 最小启动冒烟")
    smoke_code = (
        "import json;"
        "from fastapi.testclient import TestClient;"
        "import web.app as w;"
        "c=TestClient(w.app, base_url='http://127.0.0.1:8000');"
        "c.headers.update({'X-Gaojiang-Client':'clean-install'});"
        "s=c.get('/api/status').json();"
        "assert s['ok'] is True;"
        "assert 'trial' in s and 'license' in s;"
        "print(json.dumps({'ok':True,'mode':s['mode'],'version':s['version']}))"
    )
    smoke = _run([str(vpy), "-c", smoke_code], cwd=ROOT, env=env, timeout=300)
    report["startup"] = {
        "ok": smoke.returncode == 0,
        "output": (smoke.stdout or "").strip(),
        "error": "" if smoke.returncode == 0 else (smoke.stderr or "")[-800:],
    }
    if smoke.returncode != 0:
        print(report["startup"]["error"], file=sys.stderr)
        _finish(report, args, work, started)
        return 3

    _finish(report, args, work, started)
    return 0


def _finish(report: Dict[str, object], args, work: Path, started: float) -> None:
    report["ok"] = all(
        bool(report.get(key, {}).get("ok", True))
        for key in ("requirements_install", "pytest_install", "pytest", "startup")
    ) and not report.get("pin_check", {}).get("mismatches")
    report["seconds"] = round(time.time() - started, 1)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    if args.json_out:
        Path(args.json_out).write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    if not args.keep:
        shutil.rmtree(work, ignore_errors=True)


if __name__ == "__main__":
    raise SystemExit(main())
