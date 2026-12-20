"""F16 验收：干净环境安装闸门

在全新 venv 中从官方 PyPI（失败切清华源）安装 requirements.txt，
然后跑 pytest 与最小启动；任何一步失败都判 FAIL。
"""

import json
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from harness import PYTHON, ROOT, assert_true, run


def main():
    out = Path(tempfile.mkdtemp(prefix="gaojiang_f16_")) / "clean-install.json"
    result = subprocess.run(
        [PYTHON, str(ROOT / "scripts" / "check_clean_install.py"), "--json-out", str(out)],
        cwd=str(ROOT),
        capture_output=True,
        text=True,
        timeout=2400,
    )
    assert_true(result.returncode == 0,
                f"干净安装闸门失败(exit={result.returncode}):\n{(result.stdout or '')[-1200:]}\n{(result.stderr or '')[-1200:]}")
    assert_true(out.exists(), "闸门未输出 JSON 结果")
    report = json.loads(out.read_text(encoding="utf-8"))
    assert_true(report["requirements_install"]["ok"] is True, "requirements 安装失败")
    assert_true(report["pytest"]["ok"] is True, "干净环境 pytest 失败")
    assert_true(report["startup"]["ok"] is True, "干净环境最小启动失败")
    assert_true(report["pin_check"]["mismatches"] == {}, "pin 版本不一致")
    print(f"requirements 源: {report['requirements_install']['source']}")
    print(f"pytest 源: {report['pytest_install']['source']}")
    print(f"启动冒烟: {report['startup']['output']}")


if __name__ == "__main__":
    raise SystemExit(run(main))
