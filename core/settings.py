"""本机设置管理：配置向导（F1）的读写、校验与状态汇总

约束：
- DeepSeek Key 只写入本机 config.yaml（权限 600，已在 .gitignore），不写日志、不回显；
- 无 Key 时可进入「离线 / mock 模式」，保证服务能启动、能演示全流程；
- 校验分为本地格式校验与在线连通性校验，在线校验失败会给出明确中文错误。
"""

import os
from pathlib import Path
from typing import Any, Dict, Optional, Tuple

import httpx
from loguru import logger

from core.config import Config

APP_VERSION = "0.1.0-mvp"

KEY_PREFIX = "sk-"
KEY_MIN_LENGTH = 20


def runtime_home() -> Path:
    """运行目录：默认仓库根目录，可用 GAOJIANG_HOME 指向独立目录（测试 / 便携版）"""
    env_home = os.getenv("GAOJIANG_HOME")
    home = Path(env_home).expanduser() if env_home else Path(__file__).parent.parent
    home.mkdir(parents=True, exist_ok=True)
    return home


def mock_env_enabled() -> bool:
    return os.getenv("GAOJIANG_MOCK", "").strip().lower() in ("1", "true", "yes", "on")


class SettingsManager:
    """负责本机配置的加载、保存、校验"""

    def __init__(self, home: Optional[Path] = None):
        self.home = Path(home) if home else runtime_home()
        self.home.mkdir(parents=True, exist_ok=True)
        self.config_path = self.home / "config.yaml"
        self.config = Config(str(self.config_path))

    # ===== 读取 =====

    def reload(self) -> Config:
        self.config = Config(str(self.config_path))
        return self.config

    @property
    def mock_mode(self) -> bool:
        return mock_env_enabled() or self.config.mock_enabled or not self.config.deepseek_api_key

    def status(self) -> Dict[str, Any]:
        config = self.config
        return {
            "version": APP_VERSION,
            "configured": config.is_configured,
            "api_key_set": bool(config.deepseek_api_key),
            "mode": "mock" if self.mock_mode else "live",
            "mock": self.mock_mode,
            "base_url": config.deepseek_base_url,
            "pro_model": config.pro_model,
            "flash_model": config.flash_model,
            "output_dir": str(config.output_dir),
            "config_file": str(config.config_path),
            "config_exists": not config.missing,
            "home": str(self.home),
            "trial": {
                "max_chapters": config.trial_max_chapters,
                "max_words": config.trial_max_words,
            },
        }

    # ===== 校验 =====

    @staticmethod
    def validate_key_format(api_key: str) -> Tuple[bool, str]:
        if not api_key:
            return False, "请填写 DeepSeek API Key"
        if not api_key.startswith(KEY_PREFIX) or len(api_key) < KEY_MIN_LENGTH:
            return False, "API Key 格式不正确（应以 sk- 开头，长度不少于 20）"
        return True, ""

    async def validate_remote(self, api_key: str, base_url: str) -> Tuple[bool, str, int]:
        """调用 DeepSeek 接口验证 Key 是否可用，返回 (ok, message, http_status)"""
        url = base_url.rstrip("/") + "/models"
        try:
            async with httpx.AsyncClient(timeout=12.0) as client:
                response = await client.get(
                    url, headers={"Authorization": f"Bearer {api_key}"}
                )
        except Exception as exc:  # 网络异常
            logger.warning(f"DeepSeek 连通性校验失败（网络）: {exc}")
            return False, "无法连接 DeepSeek 接口，请检查网络或稍后重试（也可先使用离线模式）", 502
        if response.status_code == 200:
            return True, "", 200
        if response.status_code in (401, 403):
            return False, "API Key 无效或已失效，请到 DeepSeek 控制台重新生成后填写", 401
        return False, f"DeepSeek 返回异常状态码 {response.status_code}，请稍后重试", 502

    # ===== 保存 =====

    async def save(self, payload: Dict[str, Any]) -> Tuple[bool, Dict[str, Any], int]:
        """处理配置向导提交，返回 (ok, body, http_status)"""
        config = self.config
        api_key = payload.get("api_key")
        api_key = api_key.strip() if isinstance(api_key, str) else None
        mock_flag = payload.get("mock")
        if mock_flag is None:
            # 未显式指定：保持当前模式；本次没填 Key 则自动进入离线模式
            mock_flag = config.mock_enabled or (not api_key and not config.deepseek_api_key)

        updates: Dict[str, Any] = {}
        deepseek_updates: Dict[str, Any] = {}
        if payload.get("base_url"):
            deepseek_updates["base_url"] = str(payload["base_url"]).strip()
        if payload.get("pro_model"):
            deepseek_updates["pro_model"] = str(payload["pro_model"]).strip()
        if payload.get("flash_model"):
            deepseek_updates["flash_model"] = str(payload["flash_model"]).strip()

        # 只有用户实际填了新 Key 才覆盖，避免空值抹掉已有 Key
        effective_key = api_key if api_key else config.deepseek_api_key

        if not mock_flag:
            ok, message = self.validate_key_format(effective_key)
            if not ok:
                return False, {"code": "INVALID_API_KEY", "message": message}, 401
            base_url = deepseek_updates.get("base_url", config.deepseek_base_url)
            ok, message, status = await self.validate_remote(effective_key, base_url)
            if not ok:
                return False, {"code": "INVALID_API_KEY", "message": message}, status
        elif api_key:
            # 离线模式下也拒绝明显错误的 Key 格式，避免用户误以为已配置成功
            ok, message = self.validate_key_format(api_key)
            if not ok:
                return False, {"code": "INVALID_API_KEY", "message": message}, 401

        if api_key:
            deepseek_updates["api_key"] = api_key
        if deepseek_updates:
            updates["deepseek"] = deepseek_updates

        if payload.get("output_dir"):
            output_dir = Path(str(payload["output_dir"])).expanduser()
            if not output_dir.is_absolute():
                output_dir = self.home / output_dir
            try:
                output_dir.mkdir(parents=True, exist_ok=True)
            except OSError as exc:
                return False, {"code": "BAD_OUTPUT_DIR", "message": f"输出目录不可写: {exc}"}, 400
            updates["output"] = {"dir": str(output_dir)}

        updates["mock"] = {"enabled": bool(mock_flag)}

        config.update(updates)
        config.save()
        logger.info(f"配置已保存到 {config.config_path}（Key 仅存本机，不入库）")
        return True, self.status(), 200
