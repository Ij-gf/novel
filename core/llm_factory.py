"""LLM 构建工厂：有 Key 走 DeepSeek，无 Key / 显式离线走 mock

这样「没有 Key 也能启动、能跑通全流程演示」，同时真实用户填了 Key 后自动切回真实模型。
"""

import os
from typing import List

from core.config import Config
from core.llm_client import LLMClient
from core.mock_llm import MockLLMClient
from core.settings import mock_env_enabled


def is_mock_mode(config: Config) -> bool:
    return mock_env_enabled() or config.mock_enabled or not config.deepseek_api_key


def _env_fail_chapters() -> List[int]:
    raw = os.getenv("GAOJIANG_MOCK_FAIL_CHAPTERS", "").strip()
    if not raw:
        return []
    chapters = []
    for item in raw.replace("，", ",").split(","):
        item = item.strip()
        if item.isdigit():
            chapters.append(int(item))
    return chapters


def build_llm(config: Config, model: str):
    if is_mock_mode(config):
        return MockLLMClient(
            delay=config.mock_chapter_delay,
            chapter_length=config.chapter_length,
            fail_chapters=list(config.mock_fail_chapters) + _env_fail_chapters(),
        )
    return LLMClient(
        api_key=config.deepseek_api_key,
        base_url=config.deepseek_base_url,
        model=model,
    )
