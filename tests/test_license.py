"""F3 / F8：离线授权与发码台账"""

import csv
from datetime import datetime, timedelta, timezone

import pytest

from conftest import make_license
from core.ledger import LicenseLedger
from core.license import (
    LicenseManager,
    build_payload,
    machine_code,
    verify_token,
)
from license.devtools import ensure_dev_keypair, generate_keypair, sign_payload


def test_sign_and_verify():
    private_hex, public_hex = generate_keypair()
    token = sign_payload(
        build_payload("AAAA-BBBB-CCCC-DDDD", "standard", "张三", amount=149,
                      plan="standard", order="ORD-1"),
        private_hex,
    )
    info = verify_token(token, public_hex, "AAAA-BBBB-CCCC-DDDD")
    assert info.valid is True
    assert info.reason == "OK"
    assert info.edition == "standard"
    assert info.buyer == "张三"
    assert info.to_dict()["plan"] == "standard"
    assert info.to_dict()["order"] == "ORD-1"


def test_tamper_one_byte_returns_false():
    import base64

    private_hex, public_hex = generate_keypair()
    token = sign_payload(build_payload("AAAA-BBBB-CCCC-DDDD"), private_hex)
    prefix, payload, signature = token.split(".")

    def decode(text):
        return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))

    def encode(raw):
        return base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")

    # 1 字节篡改正文
    payload_bytes = bytearray(decode(payload))
    payload_bytes[len(payload_bytes) // 2] ^= 0x01
    tampered = f"{prefix}.{encode(bytes(payload_bytes))}.{signature}"
    assert verify_token(tampered, public_hex, "AAAA-BBBB-CCCC-DDDD").valid is False

    # 1 字节篡改签名
    signature_bytes = bytearray(decode(signature))
    signature_bytes[0] ^= 0x01
    tampered_sig = f"{prefix}.{payload}.{encode(bytes(signature_bytes))}"
    assert verify_token(tampered_sig, public_hex, "AAAA-BBBB-CCCC-DDDD").valid is False


def test_machine_mismatch():
    private_hex, public_hex = generate_keypair()
    token = sign_payload(build_payload("AAAA-BBBB-CCCC-DDDD"), private_hex)
    info = verify_token(token, public_hex, "9999-8888-7777-6666")
    assert info.valid is False
    assert info.reason == "MACHINE_MISMATCH"


def test_expired_license():
    private_hex, public_hex = generate_keypair()
    past = (datetime.now(timezone.utc) - timedelta(days=1)).isoformat(timespec="seconds")
    token = sign_payload(build_payload("AAAA-BBBB-CCCC-DDDD", expires_at=past), private_hex)
    info = verify_token(token, public_hex, "AAAA-BBBB-CCCC-DDDD")
    assert info.valid is False
    assert info.reason == "EXPIRED"


def test_malformed_and_missing_public_key():
    assert verify_token("not-a-token", "00" * 32).reason == "MALFORMED"
    assert verify_token("GJ1.abc.def", "").reason == "NO_PUBLIC_KEY"


def test_manager_activate_and_trial_limits(home):
    manager = LicenseManager(home)
    assert manager.status()["licensed"] is False
    assert manager.entitlement()["max_chapters"] == 3
    assert manager.allows(2, 5000) == (True, "OK")
    assert manager.allows(3, 7500)[0] is False
    assert manager.allows(1, 9000)[0] is False  # 字数闸门

    token = make_license(home)
    info = manager.activate(token)
    assert info.valid is True
    assert manager.status()["licensed"] is True
    assert manager.entitlement()["max_chapters"] is None
    assert manager.allows(120, 300000) == (True, "OK")

    manager.clear()
    assert manager.status()["licensed"] is False


def test_wrong_machine_activation_rejected(home):
    manager = LicenseManager(home)
    ensure_dev_keypair(manager)
    token = make_license(home, machine="9999-8888-7777-6666")
    info = manager.activate(token)
    assert info.valid is False
    assert info.reason == "MACHINE_MISMATCH"
    assert manager.status()["licensed"] is False


def test_distribution_ignores_machine_env(home, monkeypatch):
    """N1：发行版必须忽略 GAOJIANG_MACHINE_ID；开发版仅测试模式生效"""
    from core import build_info
    from core.license import machine_code

    monkeypatch.setattr(build_info, "DISTRIBUTION", True)
    monkeypatch.setenv("GAOJIANG_TEST_MODE", "1")
    real = machine_code()
    monkeypatch.setenv("GAOJIANG_MACHINE_ID", "FORGED-MACHINE-X")
    assert machine_code() == real

    monkeypatch.setattr(build_info, "DISTRIBUTION", False)
    assert machine_code() != real

    monkeypatch.delenv("GAOJIANG_TEST_MODE")
    assert machine_code() == real


def test_status_exposes_plan_and_order(home):
    """N5：状态接口需回显 plan / order 便于售后核对"""
    manager = LicenseManager(home)
    private_hex, _ = ensure_dev_keypair(manager)
    token = sign_payload(
        build_payload(machine_code(), "studio", buyer="售后核对",
                      plan="studio", order="ORD-N5-001"),
        private_hex,
    )
    assert manager.activate(token).valid is True
    status = manager.status()
    assert status["plan"] == "studio"
    assert status["order"] == "ORD-N5-001"
    assert status["machine"] == machine_code()


def test_ledger_idempotent(home):
    ledger = LicenseLedger(home / "data" / "licenses" / "orders.csv")
    row = {
        "order": "ORD-1",
        "plan": "standard",
        "buyer": "张三",
        "machine_code": "AAAA-BBBB-CCCC-DDDD",
        "license_token": "GJ1.x.y",
        "edition": "standard",
        "amount": "149.00",
    }
    first = ledger.append(row)
    second = ledger.append({**row, "order": "ORD-2"})
    assert first["order"] == second["order"] == "ORD-1"
    rows = ledger.rows()
    assert len(rows) == 1
    assert rows[0]["plan"] == "standard"
    assert ledger.summary()["amount_total"] == 149.0
    with open(ledger.path, encoding="utf-8", newline="") as f:
        header = next(csv.reader(f))
    assert header == [
        "order",
        "plan",
        "buyer",
        "machine_code",
        "license_token",
        "edition",
        "amount",
        "issued_at",
    ]
