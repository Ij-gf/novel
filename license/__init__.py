"""离线授权包（发码端 CLI）

用法：
    python -m license.issue --init-key                  # 首次：生成 Ed25519 密钥对（私钥仅存本机 keys/）
    python -m license.issue --machine A1B2-C3D4-E5F6-7890 --buyer 张三 --amount 149
    python -m license.issue --local                     # 给本机发码
    python -m license.issue --verify <授权码>
    python -m license.issue --list                      # 查看发码台账

注意：本模块是「发码人」工具，不随客户端分发；客户端只需要公钥。
"""

from core.license import (
    EDITIONS,
    LicenseManager,
    Reason,
    build_payload,
    machine_code,
    sign_payload,
    verify_token,
)
from core.ledger import LicenseLedger

__all__ = [
    "EDITIONS",
    "LicenseManager",
    "Reason",
    "build_payload",
    "machine_code",
    "sign_payload",
    "verify_token",
    "LicenseLedger",
]
