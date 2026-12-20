"""生产密钥流程（仅发码人本机执行）

    python -m license.keygen

作用：
1. 生成 Ed25519 密钥对：私钥写 <运行目录>/keys/license_private.key（600，已 gitignore），
   公钥写 keys/license_public.key；
2. 把公钥自动写入运行目录的 config.yaml 与仓库的 config.example.yaml 的 license.public_key；
3. 已存在密钥时默认复用（不会覆盖）；确需轮换用 --force（会先备份旧私钥）。

⚠ 私钥只留本机：不要提交 Git、不要打进交付压缩包、不要发给买家。
⚠ 丢失私钥将无法再为「同一把公钥」的客户端补发授权；泄露则授权体系等于失效。
"""

import argparse
import os
import re
import shutil
import sys
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

ROOT_DIR = Path(__file__).parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from core.config import Config
from core.license import LicenseManager  # noqa: E402
from license.devtools import generate_keypair  # noqa: E402

_PUBLIC_KEY_LINE = re.compile(r"^(\s*public_key:\s*)(.*)$")


def default_home() -> Path:
    env_home = os.getenv("GAOJIANG_HOME")
    return Path(env_home).expanduser() if env_home else ROOT_DIR


def update_yaml_public_key(path: Path, public_key: str) -> bool:
    """在 YAML 文本里就地替换 license.public_key，保留注释与排版"""
    path = Path(path)
    if not path.exists():
        return False
    lines = path.read_text(encoding="utf-8").splitlines(keepends=True)

    in_license = False
    for index, line in enumerate(lines):
        code = line.split("#", 1)[0].rstrip()
        if re.match(r"^license:\s*$", code):
            in_license = True
            continue
        if in_license:
            if code and not code.startswith((" ", "\t")):
                in_license = False
                continue
            match = _PUBLIC_KEY_LINE.match(line)
            if match:
                newline = "\n" if line.endswith("\n") else ""
                lines[index] = f'{match.group(1)}"{public_key}"{newline}'
                path.write_text("".join(lines), encoding="utf-8")
                return True

    # 没有 license 段 / 没有 public_key 行时追加
    text = "".join(lines)
    if text and not text.endswith("\n"):
        text += "\n"
    text += f'license:\n  public_key: "{public_key}"\n'
    path.write_text(text, encoding="utf-8")
    return True


def write_config_public_key(home: Path, public_key: str) -> Path:
    """写运行目录的 config.yaml（含默认值，权限 600）"""
    config = Config(str(home / "config.yaml"))
    config.update({"license": {"public_key": public_key}})
    return config.save()


def keygen(
    home: Optional[Path] = None,
    example_path: Optional[Path] = None,
    force: bool = False,
) -> Dict[str, Any]:
    """生成/复用密钥对并写入配置，返回结果摘要（可单测）"""
    home = Path(home) if home else default_home()
    home.mkdir(parents=True, exist_ok=True)
    manager = LicenseManager(home)
    manager.keys_dir.mkdir(parents=True, exist_ok=True)

    reused = manager.private_key_path.exists() and manager.public_key_path.exists()
    backups: List[str] = []

    if reused and force:
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        for path in (manager.private_key_path, manager.public_key_path):
            backup = path.with_name(f"{path.name}.{stamp}.bak")
            shutil.copy2(path, backup)
            backups.append(str(backup))
        private_hex, public_hex = generate_keypair()
        manager.private_key_path.write_text(private_hex, encoding="utf-8")
        manager.public_key_path.write_text(public_hex, encoding="utf-8")
        _chmod_600(manager.private_key_path)
        status = "rotated"
    elif reused:
        private_hex = manager.private_key_path.read_text(encoding="utf-8").strip()
        public_hex = manager.public_key_path.read_text(encoding="utf-8").strip()
        status = "reused"
    else:
        private_hex, public_hex = generate_keypair()
        manager.private_key_path.write_text(private_hex, encoding="utf-8")
        manager.public_key_path.write_text(public_hex, encoding="utf-8")
        _chmod_600(manager.private_key_path)
        status = "created"

    written: List[str] = [str(write_config_public_key(home, public_hex))]

    if example_path is not None and Path(example_path).exists():
        if update_yaml_public_key(Path(example_path), public_hex):
            written.append(str(Path(example_path)))

    return {
        "status": status,
        "private_key": str(manager.private_key_path),
        "public_key_file": str(manager.public_key_path),
        "public_key": public_hex,
        "written": written,
        "backups": backups,
    }


def _chmod_600(path: Path) -> None:
    try:
        os.chmod(path, 0o600)
    except OSError:
        pass


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="稿匠 · 生产密钥生成（Ed25519）")
    parser.add_argument("--home", default="", help="运行目录（默认 GAOJIANG_HOME 或仓库根）")
    parser.add_argument("--example", default=str(ROOT_DIR / "config.example.yaml"),
                        help="配置模板路径（公钥会写入其中）")
    parser.add_argument("--no-example", action="store_true", help="不更新配置模板")
    parser.add_argument("--force", action="store_true", help="强制轮换密钥（会先备份旧私钥）")
    args = parser.parse_args(argv)

    home = Path(args.home).expanduser() if args.home else default_home()
    example = None if args.no_example else Path(args.example).expanduser()

    result = keygen(home=home, example_path=example, force=args.force)

    labels = {"created": "已生成新密钥对", "reused": "已存在密钥对（复用）", "rotated": "已轮换密钥对"}
    print(labels.get(result["status"], result["status"]))
    print(f"私钥（仅本机，勿提交/勿打包/勿外发）: {result['private_key']}")
    print(f"公钥文件: {result['public_key_file']}")
    print(f"公钥内容: {result['public_key']}")
    for path in result["written"]:
        print(f"已写入配置: {path}")
    for path in result["backups"]:
        print(f"旧私钥备份: {path}")
    print("")
    print("【发布前必做】立即把 keys/ 目录备份到本机安全位置（离线盘/密码管理器）。")
    print("私钥丢失 = 无法再为同一把公钥的客户端补发授权；私钥泄露 = 授权体系失效。")
    print("交付压缩包与仓库中严禁包含 keys/ 与 config.yaml。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
