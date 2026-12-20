"""整机试用账本（B-1 / B1-R）

- 计数落在操作系统用户数据目录，与项目无关：
  Windows: %LOCALAPPDATA%\\Gaojiang\\trial.json
  Linux/macOS: ~/.gaojiang/trial.json（旧拼写 ~/.gaojang 会自动迁移后删除）
- 账本带 HMAC（密钥由机器码 + 内置盐派生），并绑定机器码：
  手改 chapters_used 归零、伪造/删除 hmac、换机器复制账本，都会校验失败并按「剩余 0 章」处理；
- 账本缺失/损坏/HMAC 不匹配一律 fail closed，不自动修复、不重置；
- 发行版（core.build_info.DISTRIBUTION=True）忽略 GAOJIANG_TRIAL_DIR；
  测试覆盖仅在非发行版且 GAOJIANG_TEST_MODE=1 时生效；
- 已知边界：删除整个账本目录（含 .trial_seen）后重启会重新初始化；源码发行下 HMAC 盐可见。
  这两点已写入 README 与买家 FAQ，正式发版以二进制产物缓解。
"""

import hashlib
import hmac
import json
import os
import shutil
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Optional, Tuple

from loguru import logger

from core import build_info
from core.license import machine_code

TRIAL_FILE_NAME = "trial.json"
SEEN_MARKER_NAME = ".trial_seen"
LEGACY_DIR_NAME = ".gaojang"
HMAC_SALT = "gaojiang-trial-ledger-hmac-v2:3f9c1a7e5b2d4086"

LEDGER_MESSAGES = {
    "LEDGER_UNAVAILABLE": "试用账本目录不可写（权限不足或路径被占用），已按剩余 0 章处理；已授权用户不受影响",
    "LEDGER_MISSING": "试用账本缺失，已按剩余 0 章处理；已授权用户不受影响",
    "LEDGER_CORRUPT": "试用账本损坏，已按剩余 0 章处理；已授权用户不受影响",
    "LEDGER_TAMPERED": "试用账本校验失败（疑似被修改），已按剩余 0 章处理；已授权用户不受影响",
    "LEDGER_MACHINE_MISMATCH": "试用账本与本机不匹配，已按剩余 0 章处理；已授权用户不受影响",
    "LEDGER_INVALID": "试用账本不可用，已按剩余 0 章处理；已授权用户不受影响",
}


def _migrate_legacy(directory: Path) -> None:
    """旧目录 ~/.gaojang 存在时迁移到 ~/.gaojiang，迁移后删除旧目录"""
    if directory.name != ".gaojiang":
        return
    legacy = directory.parent / LEGACY_DIR_NAME
    if not legacy.exists() or directory.exists():
        return
    try:
        shutil.move(str(legacy), str(directory))
        logger.info(f"已迁移旧试用账本目录: {legacy} -> {directory}")
        return
    except OSError as exc:
        logger.warning(f"迁移旧试用账本目录失败，尝试复制: {exc}")
    try:
        shutil.copytree(legacy, directory)
        shutil.rmtree(legacy, ignore_errors=True)
        logger.info(f"已复制并清理旧试用账本目录: {legacy} -> {directory}")
    except OSError as exc:
        logger.error(f"旧试用账本迁移失败（将按剩余 0 章处理）: {exc}")


def _test_override_dir() -> Optional[Path]:
    if build_info.DISTRIBUTION:
        return None
    if os.getenv("GAOJIANG_TEST_MODE") != "1":
        return None
    value = os.getenv("GAOJIANG_TRIAL_DIR")
    return Path(value).expanduser() if value else None


def default_trial_dir() -> Path:
    override = _test_override_dir()
    if override is not None:
        return override
    if sys.platform.startswith("win"):
        base = os.getenv("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
        return Path(base) / "Gaojiang"
    return Path.home() / ".gaojiang"


def trial_path() -> Path:
    return default_trial_dir() / TRIAL_FILE_NAME


def _hmac_key(machine: str) -> bytes:
    return hmac.new(HMAC_SALT.encode("utf-8"), machine.encode("utf-8"), hashlib.sha256).digest()


def _hmac_source(state: Dict[str, Any]) -> bytes:
    payload = {
        "version": int(state.get("version", 1)),
        "chapters_used": int(state.get("chapters_used", 0)),
        "words_used": int(state.get("words_used", 0)),
        "machine": str(state.get("machine", "")),
        "created_at": state.get("created_at"),
        "updated_at": state.get("updated_at"),
    }
    return json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode(
        "utf-8"
    )


def _digest(state: Dict[str, Any], machine: str) -> str:
    return hmac.new(_hmac_key(machine), _hmac_source(state), hashlib.sha256).hexdigest()


class TrialLedger:
    """整机试用计数（缺失/损坏/被篡改 = 剩余 0 章）"""

    def __init__(
        self,
        directory: Optional[Path] = None,
        max_chapters: int = 3,
        max_words: int = 10000,
    ):
        if directory is None:
            self.directory = default_trial_dir()
            _migrate_legacy(self.directory)
        else:
            self.directory = Path(directory)
        self.path = self.directory / TRIAL_FILE_NAME
        self.marker = self.directory / SEEN_MARKER_NAME
        self.max_chapters = int(max_chapters)
        self.max_words = int(max_words)
        self.machine = machine_code()
        self.last_error: Optional[str] = None

    # ===== 读取 =====

    def load(self) -> Optional[Dict[str, Any]]:
        """返回通过 HMAC 与机器码校验的账本；否则 None（调用方须按剩余 0 处理）"""
        try:
            if not self.path.exists():
                if self.last_error is None:
                    self.last_error = "LEDGER_MISSING"
                return None
            data = json.loads(self.path.read_text(encoding="utf-8"))
            if not isinstance(data, dict):
                self.last_error = "LEDGER_CORRUPT"
                return None
            chapters = int(data.get("chapters_used", 0))
            words = int(data.get("words_used", 0))
            if chapters < 0 or words < 0:
                self.last_error = "LEDGER_CORRUPT"
                return None
            if str(data.get("machine", "")) != self.machine:
                self.last_error = "LEDGER_MACHINE_MISMATCH"
                logger.warning("试用账本与当前机器码不匹配，按剩余 0 章处理")
                return None
            expected = _digest(data, self.machine)
            if not hmac.compare_digest(str(data.get("hmac", "")), expected):
                self.last_error = "LEDGER_TAMPERED"
                logger.warning("试用账本 HMAC 校验失败（疑似被修改），按剩余 0 章处理")
                return None
            self.last_error = None
            return {
                "version": int(data.get("version", 1)),
                "chapters_used": chapters,
                "words_used": words,
                "machine": str(data.get("machine")),
                "created_at": data.get("created_at"),
                "updated_at": data.get("updated_at"),
            }
        except OSError as exc:
            self.last_error = "LEDGER_UNAVAILABLE"
            logger.error(f"LEDGER_UNAVAILABLE: 试用账本读取失败，按剩余 0 章处理: {exc}")
            return None
        except (ValueError, TypeError):
            self.last_error = "LEDGER_CORRUPT"
            logger.warning(f"试用账本损坏，按剩余 0 章处理: {self.path}")
            return None

    def ensure_initialized(self) -> None:
        """首次运行时创建账本；目录不可写时降级为剩余 0 章，不阻断启动（N7）"""
        try:
            if self.path.exists():
                return
            if self.marker.exists():
                logger.warning(f"试用账本缺失（存在首次运行标记），按剩余 0 章处理: {self.path}")
                self.last_error = "LEDGER_MISSING"
                return
            self.directory.mkdir(parents=True, exist_ok=True)
            now = datetime.now(timezone.utc).isoformat(timespec="seconds")
            state = {
                "version": 2,
                "chapters_used": 0,
                "words_used": 0,
                "machine": self.machine,
                "created_at": now,
                "updated_at": now,
            }
            self._write(state)
            try:
                self.marker.write_text(now, encoding="utf-8")
            except OSError:
                pass
            self.last_error = None
            logger.info(f"已初始化整机试用账本（HMAC + 机器绑定）: {self.path}")
        except OSError as exc:
            self.last_error = "LEDGER_UNAVAILABLE"
            logger.error(
                f"LEDGER_UNAVAILABLE: 试用账本初始化失败（{self.directory}），"
                f"已按剩余 0 章继续启动: {exc}"
            )

    def _write(self, state: Dict[str, Any]) -> None:
        state["hmac"] = _digest(state, self.machine)
        self.directory.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")
        try:
            os.chmod(tmp, 0o600)
        except OSError:
            pass
        os.replace(tmp, self.path)

    # ===== 计数 =====

    def charge(self, words: int) -> bool:
        """成功落库一章后累计；账本无效时保持无效（不重建）"""
        state = self.load()
        if state is None:
            return False
        state["chapters_used"] = int(state["chapters_used"]) + 1
        state["words_used"] = int(state["words_used"]) + max(0, int(words or 0))
        state["updated_at"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
        try:
            self._write(state)
        except OSError as exc:
            self.last_error = "LEDGER_UNAVAILABLE"
            logger.error(f"LEDGER_UNAVAILABLE: 试用账本写入失败，本章不计账: {exc}")
            return False
        self.last_error = None
        return True

    # ===== 判定 =====

    def allows(self, next_words: int = 2500) -> Tuple[bool, str]:
        state = self.load()
        if state is None:
            return False, "TRIAL_LEDGER_INVALID"
        if int(state["chapters_used"]) >= self.max_chapters:
            return False, "TRIAL_CHAPTERS_EXHAUSTED"
        if int(state["words_used"]) + max(0, int(next_words)) > self.max_words:
            return False, "TRIAL_WORDS_EXHAUSTED"
        return True, "OK"

    def snapshot(self) -> Dict[str, Any]:
        state = self.load()
        if state is None:
            reason = self.last_error or "LEDGER_INVALID"
            return {
                "valid": False,
                "reason": reason,
                "message": LEDGER_MESSAGES.get(reason, LEDGER_MESSAGES["LEDGER_INVALID"]),
                "ledger_path": str(self.path),
                "machine": self.machine,
                "chapters_used": None,
                "words_used": None,
                "max_chapters": self.max_chapters,
                "max_words": self.max_words,
                "remaining_chapters": 0,
                "remaining_words": 0,
            }
        remaining_chapters = max(0, self.max_chapters - int(state["chapters_used"]))
        remaining_words = max(0, self.max_words - int(state["words_used"]))
        return {
            "valid": True,
            "reason": "OK",
            "message": "",
            "ledger_path": str(self.path),
            "machine": self.machine,
            "chapters_used": int(state["chapters_used"]),
            "words_used": int(state["words_used"]),
            "max_chapters": self.max_chapters,
            "max_words": self.max_words,
            "remaining_chapters": remaining_chapters,
            "remaining_words": remaining_words,
        }
