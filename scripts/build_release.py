"""打包工具：开发/发码包 与 用户发行包

用法：
    # 开发/发码包（给机主，保留 keygen / issue / build_release）
    python scripts/build_release.py --dest /path/gaojiang-mvp-v2.zip

    # 用户发行包（物理剔除签名能力，必须内置非空公钥）
    python scripts/build_release.py --dest /path/gaojiang-dist.zip --distribution --public-key <64位hex>

排除项（两种包都排除）：
- .venv / __pycache__ / .git / .pytest_cache / dist / build / *.egg-info
- keys/（私钥）、config.yaml（本机配置）、data/ output/ logs/（运行数据）
- *.pyc / *.log / *.bak / *.zip

发行包额外剔除（物理移除发码/自签能力）：
- license/keygen.py、license/issue.py、license/__main__.py
- scripts/build_release.py、scripts/acceptance/、scripts/run_acceptance.py、tests/
并在打包时把公钥注入 config.example.yaml 与内建默认配置 core/config.py。
"""

import argparse
import hashlib
import json
import re
import sys
import zipfile
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Tuple

ROOT = Path(__file__).resolve().parents[1]

EXCLUDE_DIRS = {
    ".venv",
    "__pycache__",
    ".git",
    ".pytest_cache",
    ".idea",
    ".vscode",
    "dist",
    "build",
    "node_modules",
    "keys",
    "data",
    "output",
    "logs",
}
EXCLUDE_FILES = {"config.yaml", ".DS_Store", "Thumbs.db"}
EXCLUDE_SUFFIXES = {".pyc", ".pyo", ".log", ".bak", ".zip"}

DIST_EXCLUDE_PATHS = {
    "license/keygen.py",
    "license/issue.py",
    "license/__main__.py",
    "scripts/build_release.py",
    "scripts/run_acceptance.py",
}
DIST_EXCLUDE_DIRS = {"tests", "scripts/acceptance"}

PUBLIC_KEY_RE = re.compile(r"^[0-9a-fA-F]{64}$")


def _iter_files(distribution: bool) -> Iterable[Tuple[Path, Path]]:
    for path in sorted(ROOT.rglob("*")):
        if not path.is_file():
            continue
        relative = path.relative_to(ROOT)
        parts = set(relative.parts)
        if parts & EXCLUDE_DIRS:
            continue
        if relative.name in EXCLUDE_FILES or path.suffix in EXCLUDE_SUFFIXES:
            continue
        if "private" in relative.name.lower() and path.suffix == ".key":
            continue
        if distribution:
            if relative.as_posix() in DIST_EXCLUDE_PATHS:
                continue
            if parts & DIST_EXCLUDE_DIRS:
                continue
        yield path, relative


def _read_public_key_from_example() -> str:
    example = ROOT / "config.example.yaml"
    if not example.exists():
        return ""
    text = example.read_text(encoding="utf-8")
    in_license = False
    for line in text.splitlines():
        code = line.split("#", 1)[0].rstrip()
        if re.match(r"^license:\s*$", code):
            in_license = True
            continue
        if in_license:
            if code and not code.startswith((" ", "\t")):
                in_license = False
                continue
            match = re.match(r'^\s*public_key:\s*"([^"]*)"', line)
            if match:
                return match.group(1).strip()
    return ""


def _inject_yaml_public_key(text: str, public_key: str) -> str:
    in_license = False
    lines = text.splitlines(keepends=True)
    for index, line in enumerate(lines):
        code = line.split("#", 1)[0].rstrip()
        if re.match(r"^license:\s*$", code):
            in_license = True
            continue
        if in_license:
            if code and not code.startswith((" ", "\t")):
                in_license = False
                continue
            match = re.match(r"^(\s*public_key:\s*)(.*)$", line)
            if match:
                newline = "\n" if line.endswith("\n") else ""
                lines[index] = f'{match.group(1)}"{public_key}"{newline}'
                return "".join(lines)
    if text and not text.endswith("\n"):
        text += "\n"
    return text + f'license:\n  public_key: "{public_key}"\n'


def _inject_python_public_key(text: str, public_key: str) -> str:
    pattern = re.compile(r'("license":\s*\{[^}]*?"public_key":\s*")([0-9a-fA-F]*)(")')
    replaced, count = pattern.subn(lambda m: m.group(1) + public_key + m.group(3), text, count=1)
    if count != 1:
        raise RuntimeError("无法在内建默认配置中定位 license.public_key 字段")
    return replaced


def _validate_key(public_key: str, distribution: bool) -> str:
    if not distribution:
        return public_key
    if not public_key:
        raise ValueError("发行包必须内置非空 license.public_key：请用 --public-key 指定或先运行 license.keygen")
    if not PUBLIC_KEY_RE.match(public_key):
        raise ValueError("license.public_key 必须是 64 位十六进制（Ed25519 公钥）")
    return public_key


def build(dest: Path, distribution: bool = False, public_key: str = "") -> Dict[str, object]:
    dest = Path(dest).expanduser()
    dest.parent.mkdir(parents=True, exist_ok=True)

    if distribution and not public_key:
        public_key = _read_public_key_from_example()
    public_key = _validate_key(public_key, distribution)

    files = list(_iter_files(distribution))
    with zipfile.ZipFile(dest, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for path, relative in files:
            name = relative.as_posix()
            if distribution and name in ("config.example.yaml", "core/config.py"):
                text = path.read_text(encoding="utf-8")
                if name == "config.example.yaml":
                    text = _inject_yaml_public_key(text, public_key)
                else:
                    text = _inject_python_public_key(text, public_key)
                archive.writestr(name, text)
            else:
                archive.write(path, name)

    with zipfile.ZipFile(dest) as archive:
        names = archive.namelist()
        leaked = [
            name
            for name in names
            if name.startswith("keys/")
            or name == "config.yaml"
            or name.startswith(("data/", "output/", "logs/"))
        ]
        if distribution:
            forbidden = [name for name in names if name in DIST_EXCLUDE_PATHS]
            if forbidden:
                leaked.extend(forbidden)
            example = archive.read("config.example.yaml").decode("utf-8")
            builtin = archive.read("core/config.py").decode("utf-8")
            if public_key not in example or public_key not in builtin:
                raise RuntimeError("发行包公钥注入失败")

    data = dest.read_bytes()
    return {
        "path": str(dest.resolve()),
        "mode": "distribution" if distribution else "dev",
        "size_bytes": len(data),
        "size_mb": round(len(data) / 1024 / 1024, 2),
        "md5": hashlib.md5(data).hexdigest(),
        "file_count": len(files),
        "public_key": public_key,
        "leaked_sensitive": leaked,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="稿匠 · 交付压缩包构建")
    parser.add_argument("--dest", required=True, help="输出 zip 路径")
    parser.add_argument("--distribution", action="store_true", help="构建用户发行包（剔除发码能力）")
    parser.add_argument("--public-key", default="", help="发行包内置的 Ed25519 公钥（64 位 hex）")
    args = parser.parse_args()

    try:
        result = build(Path(args.dest), args.distribution, args.public_key)
    except (ValueError, RuntimeError) as exc:
        print(f"构建失败: {exc}", file=sys.stderr)
        return 2

    if result["leaked_sensitive"]:
        print("【错误】压缩包包含敏感/发码文件: " + ", ".join(result["leaked_sensitive"]))
        return 1
    print(json.dumps(result, ensure_ascii=False, indent=2))
    print(
        f"打包完成（{result['mode']}）: {result['path']} | {result['size_mb']} MB | "
        f"{result['file_count']} 个文件 | md5 {result['md5']}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
