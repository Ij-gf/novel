"""离线授权模块（F3）

- 许可证是 Ed25519 签名的自包含字符串：GJ1.<base64url(payload)>.<base64url(signature)>
- 客户端只持有公钥，无法伪造新授权；私钥仅保存在发码人本机（keys/，已 gitignore）
- 许可证内绑定机器码，换机校验返回 MACHINE_MISMATCH
- 全程不依赖任何在线服务，可纯离线单测
"""

import base64
import hashlib
import json
import os
import platform
import subprocess
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Optional, Tuple

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey
from loguru import logger

TOKEN_PREFIX = "GJ1"

# 授权版本 -> 权益上限（None 表示不限）
EDITIONS: Dict[str, Dict[str, Any]] = {
    "standard": {"name": "标准版", "max_chapters": None, "max_words": None, "max_devices": 1},
    "studio": {"name": "工作室版", "max_chapters": None, "max_words": None, "max_devices": 3},
}

TRIAL_EDITION = "trial"
TRIAL_LIMITS: Dict[str, Any] = {"max_chapters": 3, "max_words": 10000, "max_devices": 1}


class Reason:
    """校验结果码（机器可判定）"""

    OK = "OK"
    MALFORMED = "MALFORMED"
    BAD_SIGNATURE = "BAD_SIGNATURE"
    MACHINE_MISMATCH = "MACHINE_MISMATCH"
    UNKNOWN_EDITION = "UNKNOWN_EDITION"
    EXPIRED = "EXPIRED"
    NO_PUBLIC_KEY = "NO_PUBLIC_KEY"


REASON_MESSAGES = {
    Reason.OK: "授权有效",
    Reason.MALFORMED: "授权码格式不正确，请检查是否完整复制",
    Reason.BAD_SIGNATURE: "授权码签名校验失败（可能被篡改）",
    Reason.MACHINE_MISMATCH: "授权码与本机机器码不匹配，请使用本机机器码重新申请",
    Reason.UNKNOWN_EDITION: "授权码版本未知",
    Reason.EXPIRED: "授权码已过期",
    Reason.NO_PUBLIC_KEY: "缺少验签公钥，无法校验授权",
}


# ===== 机器码 =====


def _raw_machine_fingerprint() -> str:
    override = os.getenv("GAOJIANG_MACHINE_ID")
    if override and override.strip():
        return override.strip()

    system = platform.system().lower()
    candidates = []
    if system == "windows":
        try:
            import winreg  # type: ignore

            with winreg.OpenKey(
                winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\Cryptography"
            ) as key:
                candidates.append(str(winreg.QueryValueEx(key, "MachineGuid")[0]))
        except Exception:
            pass
    elif system == "darwin":
        try:
            output = subprocess.check_output(
                ["ioreg", "-rd1", "-c", "IOPlatformExpertDevice"], text=True, timeout=5
            )
            for line in output.splitlines():
                if "IOPlatformUUID" in line:
                    candidates.append(line.split("=")[-1].strip().strip('"'))
        except Exception:
            pass
    else:
        for path in ("/etc/machine-id", "/var/lib/dbus/machine-id"):
            try:
                candidates.append(Path(path).read_text(encoding="utf-8").strip())
            except OSError:
                continue

    candidates.append(str(uuid.getnode()))
    return "|".join([platform.node(), *[c for c in candidates if c]])


def machine_code() -> str:
    """稳定的本机机器码，形如 A1B2-C3D4-E5F6-7890"""
    digest = hashlib.sha256(_raw_machine_fingerprint().encode("utf-8")).hexdigest()[:16].upper()
    return "-".join(digest[i : i + 4] for i in range(0, 16, 4))


# ===== 编解码 =====


def _b64e(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")


def _b64d(text: str) -> bytes:
    padding = "=" * (-len(text) % 4)
    return base64.urlsafe_b64decode(text + padding)


def canonical_payload(payload: Dict[str, Any]) -> bytes:
    return json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode(
        "utf-8"
    )


# ===== 密钥 =====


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


def sign_payload(payload: Dict[str, Any], private_key_hex: str) -> str:
    """对 payload 签名，返回授权串"""
    private_key = Ed25519PrivateKey.from_private_bytes(bytes.fromhex(private_key_hex))
    message = canonical_payload(payload)
    signature = private_key.sign(message)
    return f"{TOKEN_PREFIX}.{_b64e(message)}.{_b64e(signature)}"


def _split_token(token: str) -> Tuple[bytes, bytes]:
    parts = (token or "").strip().split(".")
    if len(parts) != 3 or parts[0] != TOKEN_PREFIX:
        raise ValueError("授权码格式不正确")
    return _b64d(parts[1]), _b64d(parts[2])


# ===== 校验 =====


@dataclass
class LicenseInfo:
    valid: bool
    reason: str = Reason.MALFORMED
    message: str = ""
    payload: Dict[str, Any] = field(default_factory=dict)

    def __post_init__(self):
        if not self.message:
            self.message = REASON_MESSAGES.get(self.reason, self.reason)

    @property
    def edition(self) -> str:
        return str(self.payload.get("edition", TRIAL_EDITION))

    @property
    def license_id(self) -> str:
        return str(self.payload.get("license_id", ""))

    @property
    def machine(self) -> str:
        return str(self.payload.get("machine", ""))

    @property
    def expires_at(self) -> Optional[str]:
        value = self.payload.get("expires_at")
        return str(value) if value else None

    @property
    def buyer(self) -> str:
        return str(self.payload.get("buyer", ""))

    def to_dict(self) -> Dict[str, Any]:
        return {
            "valid": self.valid,
            "reason": self.reason,
            "message": self.message,
            "edition": self.edition,
            "plan": self.payload.get("plan", self.edition),
            "order": self.payload.get("order", ""),
            "license_id": self.license_id,
            "machine": self.machine,
            "buyer": self.buyer,
            "expires_at": self.expires_at,
            "issued_at": self.payload.get("issued_at"),
        }


def verify_token(
    token: str,
    public_key_hex: str,
    expected_machine: Optional[str] = None,
    now: Optional[datetime] = None,
) -> LicenseInfo:
    """校验授权串，纯离线、无副作用"""
    if not public_key_hex:
        return LicenseInfo(False, Reason.NO_PUBLIC_KEY)
    if not token or not isinstance(token, str):
        return LicenseInfo(False, Reason.MALFORMED)

    try:
        message, signature = _split_token(token)
        payload = json.loads(message.decode("utf-8"))
        if not isinstance(payload, dict):
            raise ValueError("payload 不是对象")
    except Exception as exc:
        logger.debug(f"授权码解析失败: {exc}")
        return LicenseInfo(False, Reason.MALFORMED)

    # 1. 先验签，篡改任何 1 字节都会失败
    try:
        public_key = Ed25519PublicKey.from_public_bytes(bytes.fromhex(public_key_hex))
        public_key.verify(signature, message)
    except (InvalidSignature, ValueError) as exc:
        logger.debug(f"授权码验签失败: {exc}")
        return LicenseInfo(False, Reason.BAD_SIGNATURE, payload=payload)

    # 2. 版本
    edition = str(payload.get("edition", ""))
    if edition not in EDITIONS:
        return LicenseInfo(False, Reason.UNKNOWN_EDITION, payload=payload)

    # 3. 机器绑定
    if expected_machine and str(payload.get("machine", "")) != expected_machine:
        return LicenseInfo(False, Reason.MACHINE_MISMATCH, payload=payload)

    # 4. 有效期（空 = 永久）
    expires_at = payload.get("expires_at")
    if expires_at:
        try:
            expire_dt = datetime.fromisoformat(str(expires_at).replace("Z", "+00:00"))
            current = now or datetime.now(timezone.utc)
            if expire_dt.tzinfo is None:
                expire_dt = expire_dt.replace(tzinfo=timezone.utc)
            if current > expire_dt:
                return LicenseInfo(False, Reason.EXPIRED, payload=payload)
        except ValueError:
            return LicenseInfo(False, Reason.MALFORMED, payload=payload)

    return LicenseInfo(True, Reason.OK, payload=payload)


# ===== 发码 =====


def build_payload(
    machine: str,
    edition: str = "standard",
    buyer: str = "未登记",
    license_id: Optional[str] = None,
    amount: Optional[float] = None,
    expires_at: Optional[str] = None,
    plan: Optional[str] = None,
    order: Optional[str] = None,
) -> Dict[str, Any]:
    if edition not in EDITIONS:
        raise ValueError(f"未知授权版本: {edition}")
    issued_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
    return {
        "v": 1,
        "edition": edition,
        "plan": plan or edition,
        "order": order or "",
        "machine": machine,
        "buyer": buyer,
        "license_id": license_id
        or "LIC-" + hashlib.sha256(f"{machine}{issued_at}".encode()).hexdigest()[:12].upper(),
        "issued_at": issued_at,
        "expires_at": expires_at,
        "amount": amount,
        "vendor": "gaojiang",
    }


# ===== 本机授权状态 =====


class LicenseManager:
    """管理本机 license.key 与试用额度"""

    def __init__(self, home: Path, config=None):
        self.home = Path(home)
        self.config = config
        self.keys_dir = self.home / "keys"
        if config is not None:
            self.license_path = Path(config.license_file)
            self.trial_max_chapters = config.trial_max_chapters
            self.trial_max_words = config.trial_max_words
        else:
            self.license_path = self.home / "data" / "license.key"
            self.trial_max_chapters = TRIAL_LIMITS["max_chapters"]
            self.trial_max_words = TRIAL_LIMITS["max_words"]

    # --- 密钥（发码端使用） ---

    @property
    def private_key_path(self) -> Path:
        return self.keys_dir / "license_private.key"

    @property
    def public_key_path(self) -> Path:
        return self.keys_dir / "license_public.key"

    def public_key(self) -> str:
        config_key = self.config.license_public_key if self.config is not None else ""
        if config_key:
            return config_key.strip()
        if self.public_key_path.exists():
            return self.public_key_path.read_text(encoding="utf-8").strip()
        return ""

    def ensure_dev_keypair(self) -> Tuple[str, str]:
        """发码人本机：确保存在 Ed25519 密钥对（私钥不入库、不出本机）"""
        self.keys_dir.mkdir(parents=True, exist_ok=True)
        if self.private_key_path.exists() and self.public_key_path.exists():
            return (
                self.private_key_path.read_text(encoding="utf-8").strip(),
                self.public_key_path.read_text(encoding="utf-8").strip(),
            )
        private_hex, public_hex = generate_keypair()
        self.private_key_path.write_text(private_hex, encoding="utf-8")
        self.public_key_path.write_text(public_hex, encoding="utf-8")
        try:
            os.chmod(self.private_key_path, 0o600)
        except OSError:
            pass
        logger.warning("已生成新的授权密钥对：公钥可内置/分发，私钥仅限本机保管")
        return private_hex, public_hex

    # --- 授权文件 ---

    def load_token(self) -> str:
        try:
            return self.license_path.read_text(encoding="utf-8").strip()
        except OSError:
            return ""

    def save_token(self, token: str):
        self.license_path.parent.mkdir(parents=True, exist_ok=True)
        self.license_path.write_text(token.strip(), encoding="utf-8")

    def clear(self):
        try:
            self.license_path.unlink()
        except OSError:
            pass

    # --- 校验 / 权益 ---

    def current(self) -> LicenseInfo:
        token = self.load_token()
        if not token:
            return LicenseInfo(False, Reason.MALFORMED, "尚未激活授权（当前为免费试用）")
        return verify_token(token, self.public_key(), machine_code())

    def activate(self, token: str) -> LicenseInfo:
        info = verify_token(token, self.public_key(), machine_code())
        if info.valid:
            self.save_token(token)
            logger.info(f"授权激活成功: {info.edition} / {info.license_id}")
        else:
            logger.warning(f"授权激活失败: {info.reason} - {info.message}")
        return info

    def entitlement(self) -> Dict[str, Any]:
        info = self.current()
        if info.valid:
            limits = EDITIONS[info.edition]
            return {
                "licensed": True,
                "edition": info.edition,
                "edition_name": limits["name"],
                "max_chapters": limits["max_chapters"],
                "max_words": limits["max_words"],
                "max_devices": limits["max_devices"],
                "license_id": info.license_id,
                "expires_at": info.expires_at,
                "reason": Reason.OK,
            }
        return {
            "licensed": False,
            "edition": TRIAL_EDITION,
            "edition_name": "免费试用",
            "max_chapters": self.trial_max_chapters,
            "max_words": self.trial_max_words,
            "max_devices": TRIAL_LIMITS["max_devices"],
            "license_id": "",
            "expires_at": None,
            "reason": info.reason,
            "message": info.message,
        }

    def allows(self, chapters_done: int, words_done: int, next_words: Optional[int] = None) -> Tuple[bool, str]:
        """判断能否继续生成下一章；返回 (allowed, reason)"""
        ent = self.entitlement()
        if ent["licensed"]:
            return True, Reason.OK
        if chapters_done >= int(ent["max_chapters"]):
            return False, "TRIAL_LIMIT"
        estimate = int(next_words if next_words is not None else 2500)
        if words_done + estimate > int(ent["max_words"]):
            return False, "TRIAL_LIMIT"
        return True, Reason.OK

    def status(self) -> Dict[str, Any]:
        info = self.current()
        ent = self.entitlement()
        return {
            "licensed": info.valid,
            "edition": ent["edition"],
            "edition_name": ent["edition_name"],
            "machine": machine_code(),
            "license_id": info.license_id,
            "buyer": info.buyer,
            "expires_at": info.expires_at,
            "max_chapters": ent["max_chapters"],
            "max_words": ent["max_words"],
            "reason": info.reason if not info.valid else Reason.OK,
            "message": info.message,
        }
