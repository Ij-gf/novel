"""打包工具：开发/发码包 与 用户发行包

用法：
    # 开发/发码包（给机主，保留 devtools / keygen / issue / build_release / 验收）
    python scripts/build_release.py --dest /path/gaojiang-mvp-v3.zip

    # 用户发行包（物理剔除签名能力，必须内置非空公钥）
    python scripts/build_release.py --dest /path/gaojiang-dist.zip --distribution --public-key <64位hex>

两种包都排除：.venv / __pycache__ / .git / .pytest_cache / keys / config.yaml /
data / output / logs / *.pyc / *.log / *.bak / *.zip

发行包额外物理剔除（路径段判断，避免斜杠规则失效）：
- 任意路径段为 tests
- 以 scripts/acceptance/ 开头的全部文件
- scripts/run_acceptance.py
- license/keygen.py、license/issue.py、license/devtools.py、license/__main__.py
- scripts/build_release.py
并把公钥写入 core/build_info.py（DISTRIBUTION=True + FROZEN_PUBLIC_KEY）与 config.example.yaml。
"""

import argparse
import hashlib
import json
import re
import sys
import zipfile
from pathlib import Path
from typing import Dict, Iterable, Tuple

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

DIST_EXCLUDE_FILES = {
    "license/keygen.py",
    "license/issue.py",
    "license/devtools.py",
    "license/__main__.py",
    "scripts/build_release.py",
    "scripts/run_acceptance.py",
    "scripts/check_clean_install.py",
    "scripts/verify_pins.py",
    "docs/README-DIST.md",
    "docs/03-机主发版清单.md",
}

PUBLIC_KEY_RE = re.compile(r"^[0-9a-fA-F]{64}$")
FIXED_ZIP_DATE = (2020, 1, 1, 0, 0, 0)


def _write_entry(archive: zipfile.ZipFile, name: str, data: bytes, executable: bool = False) -> None:
    """固定时间戳 + 固定权限，保证同一内容多次构建字节级一致（可复现）"""
    info = zipfile.ZipInfo(name, date_time=FIXED_ZIP_DATE)
    info.compress_type = zipfile.ZIP_DEFLATED
    info.external_attr = (0o755 if executable else 0o644) << 16
    archive.writestr(info, data)


def _is_distribution_excluded(relative: Path) -> bool:
    parts = relative.parts
    if "tests" in parts:
        return True
    if parts and parts[0] == "docs":
        return True
    if len(parts) >= 2 and parts[0] == "scripts" and parts[1] == "acceptance":
        return True
    return relative.as_posix() in DIST_EXCLUDE_FILES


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
        if distribution and _is_distribution_excluded(relative):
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


def _inject_build_info(text: str, public_key: str) -> str:
    text, dist_count = re.subn(r"^DISTRIBUTION\s*=\s*False\s*$", "DISTRIBUTION = True", text, count=1, flags=re.M)
    if dist_count != 1:
        raise RuntimeError("无法在 core/build_info.py 中定位 DISTRIBUTION = False")
    text, key_count = re.subn(
        r'^FROZEN_PUBLIC_KEY\s*=\s*"[^"]*"\s*$',
        f'FROZEN_PUBLIC_KEY = "{public_key}"',
        text,
        count=1,
        flags=re.M,
    )
    if key_count != 1:
        raise RuntimeError("无法在 core/build_info.py 中定位 FROZEN_PUBLIC_KEY")
    text, build_count = re.subn(r'^BUILD_ID\s*=\s*"[^"]*"\s*$', 'BUILD_ID = "distribution"', text, count=1, flags=re.M)
    if build_count != 1:
        raise RuntimeError("无法在 core/build_info.py 中定位 BUILD_ID")
    return text


def _validate_key(public_key: str, distribution: bool) -> str:
    if not distribution:
        return public_key
    if not public_key:
        raise ValueError("发行包必须内置非空 license.public_key：请用 --public-key 指定或先运行 license.keygen")
    if not PUBLIC_KEY_RE.match(public_key):
        raise ValueError("license.public_key 必须是 64 位十六进制（Ed25519 公钥）")
    return public_key


def _read_dist_readme() -> bytes:
    path = ROOT / "docs" / "README-DIST.md"
    if not path.exists():
        raise RuntimeError("缺少买家版 README 模板: docs/README-DIST.md")
    return path.read_bytes()


def _assert_distribution_contents(archive: zipfile.ZipFile, public_key: str) -> None:
    names = archive.namelist()
    bad = []
    for name in names:
        parts_norm = name.rstrip("/")
        if parts_norm in DIST_EXCLUDE_FILES:
            bad.append(name)
        elif "tests" in parts_norm.split("/"):
            bad.append(name)
        elif parts_norm.startswith("scripts/acceptance/"):
            bad.append(name)
        elif parts_norm.startswith("docs/"):
            bad.append(name)
    if bad:
        raise RuntimeError("发行包仍包含禁止分发的路径: " + ", ".join(sorted(bad)[:10]))

    build_info = archive.read("core/build_info.py").decode("utf-8")
    if "DISTRIBUTION = True" not in build_info or public_key not in build_info:
        raise RuntimeError("发行包 build_info 注入失败")
    example = archive.read("config.example.yaml").decode("utf-8")
    if public_key not in example:
        raise RuntimeError("发行包 config.example.yaml 未写入公钥")

    readme = archive.read("README.md").decode("utf-8")
    for banned in ("license.keygen", "license.issue", "license/devtools", "python -m license"):
        if banned in readme:
            raise RuntimeError(f"买家版 README 不得出现发码命令: {banned}")
    for required in ("DeepSeek", "机器码", "授权串", "常见问题", "售后"):
        if required not in readme:
            raise RuntimeError(f"买家版 README 缺少必要章节: {required}")


def build(dest: Path, distribution: bool = False, public_key: str = "") -> Dict[str, object]:
    dest = Path(dest).expanduser()
    dest.parent.mkdir(parents=True, exist_ok=True)

    if distribution and not public_key:
        public_key = _read_public_key_from_example()
    public_key = _validate_key(public_key, distribution)

    files = list(_iter_files(distribution))
    payloads: Dict[str, bytes] = {}
    for path, relative in files:
        name = relative.as_posix()
        if distribution and name in ("config.example.yaml", "core/config.py", "core/build_info.py"):
            text = path.read_text(encoding="utf-8")
            if name == "config.example.yaml":
                text = _inject_yaml_public_key(text, public_key)
            elif name == "core/config.py":
                text = _inject_python_public_key(text, public_key)
            else:
                text = _inject_build_info(text, public_key)
            payloads[name] = text.encode("utf-8")
        else:
            payloads[name] = path.read_bytes()

    if distribution:
        # 发行包用买家版 README 覆盖开发 README（不含任何发码命令）
        payloads["README.md"] = _read_dist_readme()

    with zipfile.ZipFile(dest, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for name, data in payloads.items():
            _write_entry(archive, name, data, executable=name.endswith(".sh"))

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
            _assert_distribution_contents(archive, public_key)

    if leaked:
        raise RuntimeError("压缩包包含敏感文件: " + ", ".join(leaked))

    data = dest.read_bytes()
    return {
        "path": str(dest.resolve()),
        "mode": "distribution" if distribution else "dev",
        "size_bytes": len(data),
        "size_mb": round(len(data) / 1024 / 1024, 2),
        "md5": hashlib.md5(data).hexdigest(),
        "file_count": len(payloads),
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

    print(json.dumps(result, ensure_ascii=False, indent=2))
    print(
        f"打包完成（{result['mode']}）: {result['path']} | {result['size_mb']} MB | "
        f"{result['file_count']} 个文件 | md5 {result['md5']}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
