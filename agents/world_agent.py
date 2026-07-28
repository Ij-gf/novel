"""世界观Agent"""

from typing import Dict, Any
from loguru import logger
from .base import BaseAgent
from core.llm_client import LLMClient
from core.models import WorldSetting
from storage.kv_store import KVStore


class WorldAgent(BaseAgent):
    """世界观Agent：生成世界观设定"""
    
    def __init__(self, llm_client: LLMClient, kv_store: KVStore):
        super().__init__("world_agent", llm_client)
        self.kv_store = kv_store
    
    async def execute(self, task: Dict[str, Any]) -> Dict[str, Any]:
        """执行世界观生成任务"""
        action = task.get('action')
        
        if action == 'generate_world':
            return await self._generate_world(task)
        else:
            raise ValueError(f"未知动作: {action}")
    
    async def _generate_world(self, task: Dict[str, Any]) -> Dict[str, Any]:
        """生成世界观"""
        self.update_state("working")
        logger.info("开始生成世界观...")
        
        keywords = task.get('keywords', [])
        genre = task.get('genre', '都市')
        
        prompt = f"""
你是一位资深小说世界观架构师。

请根据以下关键词构建一个完整的世界观设定：
- 关键词：{', '.join(keywords)}
- 类型：{genre}

请输出JSON格式：
{{
  "title": "小说标题",
  "era": "时代背景（详细）",
  "geography": {{
    "locations": ["地点1", "地点2"],
    "description": "地理格局描述"
  }},
  "factions": [
    {{
      "name": "势力名称",
      "goal": "目标",
      "resources": "资源",
      "conflict_with": ["敌对势力"]
    }}
  ],
  "power_system": {{
    "has_supernatural": true/false,
    "rules": "力量体系规则",
    "levels": ["等级1", "等级2"]
  }},
  "society": {{
    "politics": "政治制度",
    "economy": "经济特点",
    "culture": "文化特点"
  }},
  "taboos": ["禁忌1", "禁忌2"],
  "main_conflict": "核心冲突"
}}

要求：
- 设定要自洽，不能有逻辑矛盾
- 要有足够的冲突点支撑长篇小说
- 要符合{genre}类型的读者期待
"""
        
        try:
            world_data = await self.llm.generate_json(prompt, temperature=0.8)
            
            # 保存到KV存储
            self.kv_store.set('world_setting', world_data)
            
            logger.info(f"世界观生成完成: {world_data.get('title')}")
            self.update_state("idle")
            
            return {
                'status': 'success',
                'world': world_data
            }
            
        except Exception as e:
            logger.error(f"世界观生成失败: {e}")
            self.update_state("idle")
            return {
                'status': 'failed',
                'error': str(e)
            }
