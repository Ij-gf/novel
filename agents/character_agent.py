"""角色Agent"""

from typing import Dict, Any, List
from loguru import logger
from .base import BaseAgent
from core.llm_client import LLMClient
from storage.kv_store import KVStore


class CharacterAgent(BaseAgent):
    """角色Agent：生成角色档案和关系图谱"""
    
    def __init__(self, llm_client: LLMClient, kv_store: KVStore):
        super().__init__("character_agent", llm_client)
        self.kv_store = kv_store
    
    async def execute(self, task: Dict[str, Any]) -> Dict[str, Any]:
        """执行角色生成任务"""
        action = task.get('action')
        
        if action == 'generate_characters':
            return await self._generate_characters()
        else:
            raise ValueError(f"未知动作: {action}")
    
    async def _generate_characters(self) -> Dict[str, Any]:
        """生成角色"""
        self.update_state("working")
        logger.info("开始生成角色...")
        
        # 获取世界观
        world = self.kv_store.get('world_setting')
        if not world:
            logger.error("世界观未生成")
            self.update_state("idle")
            return {'status': 'failed', 'error': '世界观未生成'}
        
        prompt = f"""
你是一位资深小说角色设计师。

基于以下世界观，设计一套完整的角色体系：

世界观：
{world}

请设计以下角色（JSON格式）：

{{
  "protagonist": {{
    "name": "姓名",
    "age": 25,
    "appearance": "外貌描述",
    "personality": ["性格1", "性格2", "性格3"],
    "motivation": "核心动机",
    "golden_finger": "金手指/特殊能力",
    "weakness": "弱点/缺陷",
    "growth_arc": "成长弧线（从A到B）",
    "speech_habit": "口癖/说话风格"
  }},
  "supporting": [
    {{
      "name": "姓名",
      "role": "角色定位（朋友/导师/爱人）",
      "personality": ["性格1", "性格2"],
      "motivation": "动机",
      "relationship_with_protagonist": "与主角关系",
      "speech_habit": "说话风格"
    }}
  ],
  "antagonist": {{
    "name": "姓名",
    "role": "反派定位",
    "personality": ["性格1", "性格2"],
    "motivation": "动机",
    "conflict_with_protagonist": "与主角的对立点",
    "speech_habit": "说话风格"
  }},
  "relationships": [
    {{
      "from": "角色A",
      "to": "角色B",
      "type": "关系类型（血缘/联盟/敌对/情感）",
      "intensity": 8,
      "evolution": "关系演变"
    }}
  ]
}}

要求：
- 角色要有辨识度，不能脸谱化
- 每个角色都要有明确的动机
- 角色之间要有张力
"""
        
        try:
            characters_data = await self.llm.generate_json(prompt, temperature=0.7)
            
            # 保存到KV存储
            self.kv_store.set('characters', characters_data)
            
            # 初始化角色状态
            self._initialize_character_states(characters_data)
            
            logger.info(f"角色生成完成: {characters_data.get('protagonist', {}).get('name')}")
            self.update_state("idle")
            
            return {
                'status': 'success',
                'characters': characters_data
            }
            
        except Exception as e:
            logger.error(f"角色生成失败: {e}")
            self.update_state("idle")
            return {
                'status': 'failed',
                'error': str(e)
            }
    
    def _initialize_character_states(self, characters_data: Dict[str, Any]):
        """初始化角色状态"""
        # 主角状态
        protagonist = characters_data.get('protagonist', {})
        if protagonist:
            self.kv_store.update_character_state(protagonist['name'], {
                'name': protagonist['name'],
                'status': 'active',
                'location': '未知',
                'abilities': [protagonist.get('golden_finger', '')],
                'relationships': {}
            })
        
        # 配角状态
        for char in characters_data.get('supporting', []):
            self.kv_store.update_character_state(char['name'], {
                'name': char['name'],
                'status': 'active',
                'location': '未知',
                'abilities': [],
                'relationships': {}
            })
        
        # 反派状态
        antagonist = characters_data.get('antagonist', {})
        if antagonist:
            self.kv_store.update_character_state(antagonist['name'], {
                'name': antagonist['name'],
                'status': 'active',
                'location': '未知',
                'abilities': [],
                'relationships': {}
            })
