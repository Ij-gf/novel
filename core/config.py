"""配置管理模块

配置来源优先级：
1. 显式传入的 config.yaml（本机配置，含用户自己的 DeepSeek Key，已在 .gitignore 中）
2. 内置默认配置（见 DEFAULT_CONFIG），用于「首次启动尚无配置」的场景，
   此时服务不会崩溃，而是引导用户进入配置向导（F1）。
"""

import copy
import os
import stat
from pathlib import Path
from typing import Any, Dict, List

import yaml

DEFAULT_CONFIG: Dict[str, Any] = {
    "deepseek": {
        "api_key": "",
        "base_url": "https://api.deepseek.com/v1",
        "pro_model": "deepseek-chat",
        "flash_model": "deepseek-chat",
    },
    "novel": {
        "keywords": ["都市", "重生", "商战"],
        "genre": "都市",
        "target_words": 300000,
        "chapter_length": 2500,
    },
    "generation": {
        "n_candidates": 3,
        "max_retries": 3,
        "temperature_range": {"min": 0.7, "max": 0.9},
    },
    "verification": {
        # 质量门槛：保持既有 10 维校验与 2000-3000 字硬性要求，不做放松
        "threshold": 0.8,
        "dimensions": [
            "字数检查",
            "时间线一致性",
            "角色状态一致性",
            "伏笔系统",
            "设定约束",
            "文风一致性",
            "重复检测",
            "爽点密度",
            "章节钩子强度",
            "节奏控制",
            "情感共鸣",
        ],
    },
    "output": {
        "dir": "./output",
        "format": "txt",
    },
    "trial": {
        "max_chapters": 3,
        "max_words": 10000,
    },
    "license": {
        # 客户端只内置「公钥」，私钥仅存发码人本机（见 license/issue.py）
        "public_key": "",
        "license_file": "./data/license.key",
    },
    "mock": {
        # 离线 / mock 模式：无 Key 或显式开启时生效，保证服务可启动、可演示
        "enabled": False,
        "chapter_delay": 0.05,
        "fail_chapters": [],
    },
    "logging": {
        "level": "INFO",
        "file": "./logs/gaojiang.log",
    },
    "server": {
        "host": "127.0.0.1",
        "port": 8000,
    },
}


def default_config() -> Dict[str, Any]:
    """返回一份默认配置的深拷贝"""
    return copy.deepcopy(DEFAULT_CONFIG)


def _deep_merge(base: Dict[str, Any], extra: Dict[str, Any]) -> Dict[str, Any]:
    """递归合并配置，extra 覆盖 base"""
    for key, value in extra.items():
        if isinstance(value, dict) and isinstance(base.get(key), dict):
            _deep_merge(base[key], value)
        else:
            base[key] = value
    return base


class Config:
    """配置类（缺配置文件时使用内置默认值，不抛异常）"""

    def __init__(self, config_path: str = "config.yaml"):
        path = Path(config_path).expanduser()
        if not path.is_absolute():
            if path.exists():
                path = path.absolute()
            else:
                path = (Path(__file__).parent.parent / path).absolute()
        self.config_path = path
        self.home = path.parent
        self.missing = not path.exists()
        self._config = self._load_config()

    # ===== 加载 / 保存 =====

    def _load_config(self) -> Dict[str, Any]:
        config = default_config()
        if self.config_path.exists():
            with open(self.config_path, "r", encoding="utf-8") as f:
                data = yaml.safe_load(f) or {}
            if not isinstance(data, dict):
                data = {}
            _deep_merge(config, data)
        self._resolve_env_vars(config)
        return config

    def _resolve_env_vars(self, node: Any):
        """递归解析 ${ENV} 与 ${ENV:-默认值}"""
        if isinstance(node, dict):
            for key, value in list(node.items()):
                if isinstance(value, str):
                    node[key] = self._resolve_value(value)
                else:
                    self._resolve_env_vars(value)
        elif isinstance(node, list):
            for index, value in enumerate(node):
                if isinstance(value, str):
                    node[index] = self._resolve_value(value)
                else:
                    self._resolve_env_vars(value)

    @staticmethod
    def _resolve_value(value: str) -> str:
        if not (value.startswith("${") and value.endswith("}")):
            return value
        expr = value[2:-1]
        if ":-" in expr:
            name, fallback = expr.split(":-", 1)
            return os.getenv(name, fallback)
        return os.getenv(expr, "")

    def reload(self) -> "Config":
        self.missing = not self.config_path.exists()
        self._config = self._load_config()
        return self

    def save(self, updates: Dict[str, Any] = None) -> Path:
        """把配置写回本机 config.yaml（权限 600，不进入版本库）"""
        if updates:
            _deep_merge(self._config, updates)
        self.config_path.parent.mkdir(parents=True, exist_ok=True)
        header = (
            "# 稿匠 · 本机配置（含 DeepSeek Key，请勿提交到 Git 或外传）\n"
            "# 由配置向导自动生成；字段说明见 config.example.yaml\n"
        )
        body = yaml.safe_dump(
            self._config, allow_unicode=True, sort_keys=False, default_flow_style=False
        )
        tmp_path = self.config_path.with_suffix(".yaml.tmp")
        tmp_path.write_text(header + body, encoding="utf-8")
        os.replace(tmp_path, self.config_path)
        try:
            os.chmod(self.config_path, stat.S_IRUSR | stat.S_IWUSR)
        except OSError:
            pass
        self.missing = False
        return self.config_path

    def update(self, updates: Dict[str, Any]):
        """仅更新内存中的配置"""
        _deep_merge(self._config, updates)

    def to_dict(self, mask_secrets: bool = True) -> Dict[str, Any]:
        data = copy.deepcopy(self._config)
        if mask_secrets:
            data["deepseek"]["api_key"] = ""
            data["deepseek"]["api_key_set"] = bool(self.deepseek_api_key)
        return data

    # ===== 基础字段 =====

    def _path(self, value: str) -> Path:
        path = Path(value).expanduser()
        if not path.is_absolute():
            path = self.home / path
        return path

    @property
    def raw(self) -> Dict[str, Any]:
        return self._config

    @property
    def deepseek_api_key(self) -> str:
        return str(self._config.get("deepseek", {}).get("api_key", "") or "")

    @property
    def deepseek_base_url(self) -> str:
        return self._config["deepseek"]["base_url"]

    @property
    def pro_model(self) -> str:
        return self._config["deepseek"]["pro_model"]

    @property
    def flash_model(self) -> str:
        return self._config["deepseek"]["flash_model"]

    @property
    def keywords(self) -> List[str]:
        return self._config["novel"]["keywords"]

    @property
    def genre(self) -> str:
        return self._config["novel"]["genre"]

    @property
    def target_words(self) -> int:
        return int(self._config["novel"]["target_words"])

    @property
    def chapter_length(self) -> int:
        return int(self._config["novel"]["chapter_length"])

    @property
    def n_candidates(self) -> int:
        return int(self._config["generation"]["n_candidates"])

    @property
    def max_retries(self) -> int:
        return int(self._config["generation"]["max_retries"])

    @property
    def temperature_range(self) -> Dict[str, float]:
        return self._config["generation"]["temperature_range"]

    @property
    def verification_threshold(self) -> float:
        return float(self._config["verification"]["threshold"])

    @property
    def verification_dimensions(self) -> List[str]:
        return self._config["verification"]["dimensions"]

    @property
    def output_dir(self) -> Path:
        return self._path(self._config["output"]["dir"])

    @property
    def output_format(self) -> str:
        return self._config["output"]["format"]

    @property
    def trial_max_chapters(self) -> int:
        return int(self._config.get("trial", {}).get("max_chapters", 3))

    @property
    def trial_max_words(self) -> int:
        return int(self._config.get("trial", {}).get("max_words", 10000))

    @property
    def license_public_key(self) -> str:
        return str(self._config.get("license", {}).get("public_key", "") or "")

    @property
    def license_file(self) -> Path:
        return self._path(self._config.get("license", {}).get("license_file", "./data/license.key"))

    @property
    def mock_enabled(self) -> bool:
        return bool(self._config.get("mock", {}).get("enabled", False))

    @property
    def mock_chapter_delay(self) -> float:
        return float(self._config.get("mock", {}).get("chapter_delay", 0.0) or 0.0)

    @property
    def mock_fail_chapters(self) -> List[int]:
        values = self._config.get("mock", {}).get("fail_chapters", []) or []
        return [int(v) for v in values]

    @property
    def log_level(self) -> str:
        return self._config["logging"]["level"]

    @property
    def log_file(self) -> Path:
        return self._path(self._config["logging"]["file"])

    @property
    def server_host(self) -> str:
        return self._config.get("server", {}).get("host", "127.0.0.1")

    @property
    def server_port(self) -> int:
        return int(self._config.get("server", {}).get("port", 8000))

    @property
    def is_configured(self) -> bool:
        """已填 Key 或显式进入离线(mock)模式即视为配置完成"""
        return bool(self.deepseek_api_key) or self.mock_enabled
