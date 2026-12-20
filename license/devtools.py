"""开发签名工具（仅发码人/开发环境，发行包物理剔除）

提供：
- generate_keypair：生成 Ed25519 密钥对
- sign_payload：签发授权串
- ensure_dev_keypair：确保本机存在密钥对

发行包不包含本模块，因此买家无法自签。
"""

import base64
import os
from pathlib import Path
from typing import Tuple

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from loguru import logger

from core.license import TOKEN_PREFIX, canonical_payload


def _b64e(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")


def generate_keypair() -> Tuple[str, str]:
    """生成 (私钥 hex, 公钥 hex)"""
    private_key = Ed25519PrivateKey.generate()
    private_hex = private_key.private_bytes(
        encoding=serialization.Encoding.Raw,
        format=serialization.PrivateFormat.Raw,
        encryption_algorithm=serialization.NoEncryption(),
    ).hex()
    public_hex = private_key.public_key().public_bytes(
        encoding=serialization.Encoding.Raw,
        format=serialization.PublicFormat.Raw,
    ).hex()
    return private_hex, public_hex


def sign_payload(payload: dict, private_key_hex: str) -> str:
    """对 payload 签名，返回授权串 GJ1.<payload>.<signature>"""
    private_key = Ed25519PrivateKey.from_private_bytes(bytes.fromhex(private_key_hex))
    message = canonical_payload(payload)
    signature = private_key.sign(message)
    return f"{TOKEN_PREFIX}.{_b64e(message)}.{_b64e(signature)}"


def ensure_dev_keypair(manager) -> Tuple[str, str]:
    """发码人本机：确保存在 Ed25519 密钥对（私钥不入库、不出本机）"""
    keys_dir: Path = manager.keys_dir
    private_path: Path = manager.private_key_path
    public_path: Path = manager.public_key_path
    keys_dir.mkdir(parents=True, exist_ok=True)
    if private_path.exists() and public_path.exists():
        return (
            private_path.read_text(encoding="utf-8").strip(),
            public_path.read_text(encoding="utf-8").strip(),
        )
    private_hex, public_hex = generate_keypair()
    private_path.write_text(private_hex, encoding="utf-8")
    public_path.write_text(public_hex, encoding="utf-8")
    try:
        os.chmod(private_path, 0o600)
    except OSError:
        pass
    logger.warning("已生成新的授权密钥对：公钥可内置/分发，私钥仅限本机保管")
    return private_hex, public_hex
