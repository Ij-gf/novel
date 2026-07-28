"""配置管理模块"""

import os
import yaml
from typing import Dict, Any, List
from pathlib import Path


class Config:
    """配置类"""
    
    def __init__(self, config_path: str = "config.yaml"):
        self.config_path = Path(config_path)
        # 如果是相对路径，先尝试当前目录，再尝试项目根目录
        if not self.config_path.is_absolute():
            if not self.config_path.exists():
                # 尝试项目根目录（config.py在core/下，所以parent.parent是项目根）
                root_path = Path(__file__).parent.parent / config_path
                if root_path.exists():
                    self.config_path = root_path
        self._config = self._load_config()
    
    def _load_config(self) -> Dict[str, Any]:
        """加载配置文件"""
        if not self.config_path.exists():
            raise FileNotFoundError(f"配置文件不存在: {self.config_path}")
        
        with open(self.config_path, 'r', encoding='utf-8') as f:
            config = yaml.safe_load(f)
        
        # 处理环境变量
        self._resolve_env_vars(config)
        
        return config
    
    def _resolve_env_vars(self, config: Dict[str, Any]):
        """递归解析环境变量"""
        for key, value in config.items():
            if isinstance(value, str) and value.startswith("${") and value.endswith("}"):
                env_var = value[2:-1]
                config[key] = os.getenv(env_var, "")
            elif isinstance(value, dict):
                self._resolve_env_vars(value)
    
    @property
    def deepseek_api_key(self) -> str:
        """DeepSeek API Key"""
        return self._config['deepseek']['api_key']
    
    @property
    def deepseek_base_url(self) -> str:
        """DeepSeek API Base URL"""
        return self._config['deepseek']['base_url']
    
    @property
    def pro_model(self) -> str:
        """DeepSeek Pro模型"""
        return self._config['deepseek']['pro_model']
    
    @property
    def flash_model(self) -> str:
        """DeepSeek Flash模型"""
        return self._config['deepseek']['flash_model']
    
    @property
    def keywords(self) -> List[str]:
        """小说关键词"""
        return self._config['novel']['keywords']
    
    @property
    def genre(self) -> str:
        """小说类型"""
        return self._config['novel']['genre']
    
    @property
    def target_words(self) -> int:
        """目标字数"""
        return self._config['novel']['target_words']
    
    @property
    def chapter_length(self) -> int:
        """每章字数"""
        return self._config['novel']['chapter_length']
    
    @property
    def n_candidates(self) -> int:
        """生成候选数量"""
        return self._config['generation']['n_candidates']
    
    @property
    def max_retries(self) -> int:
        """最大重试次数"""
        return self._config['generation']['max_retries']
    
    @property
    def temperature_range(self) -> Dict[str, float]:
        """温度范围"""
        return self._config['generation']['temperature_range']
    
    @property
    def verification_threshold(self) -> float:
        """校验通过阈值"""
        return self._config['verification']['threshold']
    
    @property
    def verification_dimensions(self) -> List[str]:
        """校验维度"""
        return self._config['verification']['dimensions']
    
    @property
    def output_dir(self) -> Path:
        """输出目录"""
        return Path(self._config['output']['dir'])
    
    @property
    def output_format(self) -> str:
        """输出格式"""
        return self._config['output']['format']
    
    @property
    def log_level(self) -> str:
        """日志级别"""
        return self._config['logging']['level']
    
    @property
    def log_file(self) -> Path:
        """日志文件路径"""
        return Path(self._config['logging']['file'])
    
    def update(self, updates: Dict[str, Any]):
        """更新配置"""
        def deep_update(d: Dict, u: Dict):
            for k, v in u.items():
                if isinstance(v, dict):
                    d[k] = deep_update(d.get(k, {}), v)
                else:
                    d[k] = v
            return d
        
        deep_update(self._config, updates)
