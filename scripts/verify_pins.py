"""依赖精确 pin 可安装性核验（证据留存）

对 requirements.txt（及可选的 chromadb/tokenizers）逐个执行
`pip download --no-deps`，优先官方 PyPI；失败自动切清华镜像并记录实际源与错误尾部。
结果写入 docs/pins-verification.json。

用法：
    python scripts/verify_pins.py
    python scripts/verify_pins.py --skip-optional
"""

import argparse
import json
import re
import subprocess
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, List, Tuple

ROOT = Path(__file__).resolve().parents[1]
OFFICIAL = "https://pypi.org/simple"
MIRROR = "https://pypi.tuna.tsinghua.edu.cn/simple"
EVIDENCE_PATH = ROOT / "docs" / "pins-verification.json"

PACKAGE_RE = re.compile(r"^([A-Za-z0-9_.\-]+)(\[[^\]]+\])?==([^\s;#]+)")


def parse_pins(path: Path) -> List[Tuple[str, str, str]]:
    """返回 [(包名, 版本, 原始声明)]"""
    pins = []
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.split("#", 1)[0].strip()
        if not line or line.startswith("-"):
            continue
        match = PACKAGE_RE.match(line)
        if not match:
            continue
        name, _extra, version = match.groups()
        pins.append((name, version, line))
    return pins


def _download(pin: str, index: str, dest: Path) -> Tuple[bool, str]:
    result = subprocess.run(
        [
            sys.executable, "-m", "pip", "download", "--no-deps",
            "--disable-pip-version-check", "--retries", "1", "--timeout", "30",
            "--dest", str(dest), "-i", index, pin,
        ],
        capture_output=True,
        text=True,
        timeout=600,
    )
    if result.returncode == 0:
        return True, ""
    tail = (result.stderr or result.stdout).strip().splitlines()[-6:]
    return False, "\n".join(tail)


def check_pin(name: str, version: str, pin: str) -> Dict[str, object]:
    record: Dict[str, object] = {"package": name, "version": version, "requirement": pin}
    with tempfile.TemporaryDirectory(prefix="gaojiang_pin_") as tmp:
        dest = Path(tmp)
        ok, error = _download(pin, OFFICIAL, dest)
        if ok:
            record.update({"source": "pypi.org", "ok": True})
            return record
        record["official_error"] = error
        ok, error = _download(pin, MIRROR, dest)
        record.update({
            "source": "pypi.tuna.tsinghua.edu.cn" if ok else "none",
            "ok": ok,
        })
        if not ok:
            record["mirror_error"] = error
    return record


def main() -> int:
    parser = argparse.ArgumentParser(description="核验精确 pin 的可安装性")
    parser.add_argument("--skip-optional", action="store_true", help="跳过 chromadb/tokenizers")
    args = parser.parse_args()

    pins = parse_pins(ROOT / "requirements.txt")
    if not args.skip_optional:
        optional = parse_pins(ROOT / "requirements-optional.txt")
        pins += [(n, v, p) for n, v, p in optional if n in {"chromadb", "tokenizers"}]

    results = []
    for name, version, pin in pins:
        record = check_pin(name, version, pin)
        results.append(record)
        status = "OK" if record["ok"] else "FAIL"
        print(f"[{status}] {name}=={version} <- {record['source']}")

    payload = {
        "checked_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "python": sys.version.split()[0],
        "official_index": OFFICIAL,
        "mirror_index": MIRROR,
        "results": results,
        "failed": [f"{r['package']}=={r['version']}" for r in results if not r["ok"]],
    }
    EVIDENCE_PATH.parent.mkdir(parents=True, exist_ok=True)
    EVIDENCE_PATH.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"证据已写入: {EVIDENCE_PATH}")
    return 0 if not payload["failed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
