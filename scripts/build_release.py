"""打包可交付压缩包（不含虚拟环境、缓存、私钥与运行数据）

用法：
    python scripts/build_release.py --dest /path/to/gaojiang-mvp.zip

排除项：
- .venv / __pycache__ / .git / .pytest_cache / dist / build / *.egg-info
- keys/（私钥所在目录）、任何 *private*.key
- config.yaml（本机配置，可能含 Key）
- data/ output/ logs/（运行数据）、*.pyc / *.log / *.bak
"""

import argparse
import hashlib
import json
import zipfile
from pathlib import Path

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


def iter_files():
    for path in sorted(ROOT.rglob("*")):
        if not path.is_file():
            continue
        relative = path.relative_to(ROOT)
        if set(relative.parts) & EXCLUDE_DIRS:
            continue
        if relative.name in EXCLUDE_FILES:
            continue
        if path.suffix in EXCLUDE_SUFFIXES:
            continue
        if "private" in relative.name.lower() and path.suffix == ".key":
            continue
        yield path, relative


def build(dest: Path) -> dict:
    dest = Path(dest).expanduser()
    dest.parent.mkdir(parents=True, exist_ok=True)

    files = list(iter_files())
    with zipfile.ZipFile(dest, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for path, relative in files:
            archive.write(path, relative.as_posix())

    data = dest.read_bytes()
    names = [relative.as_posix() for _path, relative in files]
    leaked = [name for name in names if name.startswith("keys/") or name == "config.yaml"]
    return {
        "path": str(dest.resolve()),
        "size_bytes": len(data),
        "size_mb": round(len(data) / 1024 / 1024, 2),
        "md5": hashlib.md5(data).hexdigest(),
        "file_count": len(files),
        "leaked_sensitive": leaked,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="稿匠 · 交付压缩包构建")
    parser.add_argument("--dest", required=True, help="输出 zip 路径")
    args = parser.parse_args()

    result = build(Path(args.dest))
    if result["leaked_sensitive"]:
        print("【错误】压缩包包含敏感文件: " + ", ".join(result["leaked_sensitive"]))
        return 1
    print(json.dumps(result, ensure_ascii=False, indent=2))
    print(
        f"打包完成: {result['path']} | {result['size_mb']} MB | "
        f"{result['file_count']} 个文件 | md5 {result['md5']}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
