"""规划Agent"""

from typing import Dict, Any, List
from loguru import logger
from .base import BaseAgent
from core.llm_client import LLMClient
from storage.kv_store import KVStore


class PlanAgent(BaseAgent):
    """规划Agent：生成全书大纲"""
    
    def __init__(self, llm_client: LLMClient, kv_store: KVStore):
        super().__init__("plan_agent", llm_client)
        self.kv_store = kv_store
    
    async def execute(self, task: Dict[str, Any]) -> Dict[str, Any]:
        """执行规划任务"""
        action = task.get('action')
        
        if action == 'generate_plan':
            return await self._generate_plan(task)
        elif action == 'revise_chapter_plan':
            return await self._revise_chapter_plan(task)
        else:
            raise ValueError(f"未知动作: {action}")
    
    async def _generate_plan(self, task: Dict[str, Any]) -> Dict[str, Any]:
        """生成全书规划"""
        self.update_state("working")
        logger.info("开始生成全书规划...")
        
        world = self.kv_store.get('world_setting')
        characters = self.kv_store.get('characters')
        target_words = task.get('target_words', 300000)
        
        if not world or not characters:
            logger.error("世界观或角色未生成")
            self.update_state("idle")
            return {'status': 'failed', 'error': '世界观或角色未生成'}
        
        # 1. 生成全书主线
        overall = await self._plan_overall(world, characters, target_words)

        # 2. 生成卷大纲
        volumes = await self._plan_volumes(overall, world, characters)

        # 3. 生成章细纲（全局连续编号）
        global_chapter_num = 1
        for volume in volumes:
            volume_chapters = await self._plan_chapters(volume, world, characters)
            # 重新编号，确保全局连续
            for chapter in volume_chapters:
                chapter['chapter_number'] = global_chapter_num
                global_chapter_num += 1
            volume['chapters'] = volume_chapters

        book_plan = {
            'overall': overall,
            'volumes': volumes
        }
        
        # 保存到KV存储
        self.kv_store.set('book_plan', book_plan)
        
        logger.info(f"全书规划完成: {len(volumes)}卷, {sum(len(v['chapters']) for v in volumes)}章")
        self.update_state("idle")
        
        return {
            'status': 'success',
            'book_plan': book_plan
        }
    
    async def _plan_overall(self, world: Dict, characters: Dict, target_words: int) -> Dict[str, Any]:
        """生成全书主线"""
        prompt = f"""
你是一位资深小说策划师。

请基于以下设定，规划一本{target_words//10000}万字的小说：

世界观：{world}
主角：{characters.get('protagonist', {})}
核心冲突：{world.get('main_conflict', '')}

请输出（JSON格式）：
{{
  "theme": "核心主题（一句话概括）",
  "three_act_structure": {{
    "act1": "第一幕（铺垫）：主要事件",
    "act2": "第二幕（发展）：主要事件",
    "act3": "第三幕（高潮）：主要事件"
  }},
  "key_turning_points": ["转折点1", "转折点2", "转折点3"],
  "ending": "结局描述",
  "thrill_distribution": "爽点分布策略"
}}
"""
        
        return await self.llm.generate_json(prompt, temperature=0.7)
    
    async def _plan_volumes(self, overall: Dict, world: Dict, characters: Dict) -> List[Dict[str, Any]]:
        """生成卷大纲"""
        prompt = f"""
你是一位资深小说大纲设计师。

请基于以下信息设计卷大纲：

全书主题：{overall.get('theme', '')}
三幕结构：{overall.get('three_act_structure', {})}
世界观：{world}

请设计3-5卷的大纲（JSON格式）：
{{
  "volumes": [
    {{
      "volume_id": "v1",
      "title": "卷名",
      "goal": "本卷目标",
      "turning_point": "本卷转折点",
      "word_count": 100000
    }}
  ]
}}
"""
        
        result = await self.llm.generate_json(prompt, temperature=0.7)
        return result.get('volumes', [])
    
    async def _plan_chapters(self, volume: Dict, world: Dict, characters: Dict) -> List[Dict[str, Any]]:
        """生成章细纲"""
        chapter_count = volume['word_count'] // 2500
        
        prompt = f"""
你是一位资深小说大纲设计师。

请为以下卷设计详细的章节大纲：

卷信息：
- 卷名：{volume['title']}
- 卷目标：{volume['goal']}
- 预计字数：{volume['word_count']}

世界观：{world}
出场角色：主要角色

请设计{chapter_count}章的细纲（每章约2500字），每章包含：

{{
  "chapters": [
    {{
      "chapter_number": 1,
      "title": "章节标题",
      "conflict": "核心冲突",
      "events": ["事件1", "事件2", "事件3"],
      "thrill": "爽点设计（如果没有写'无'）",
      "hook": "章末钩子（具体悬念）",
      "foreshadowing": {{
        "plant": ["部署的伏笔"],
        "resolve": ["回收的伏笔"]
      }},
      "emotion_curve": 7,
      "characters_present": ["角色1", "角色2"]
    }}
  ]
}}

要求：
- 每章都要有明确的冲突或目标
- 爽点要多样化（打脸、升级、获宝、情感等）
- 钩子要具体，能驱动读者翻页
- 节奏要有起伏
"""
        
        # 增加max_tokens，因为章节大纲可能很长
        result = await self.llm.generate_json(prompt, temperature=0.6, max_tokens=80000)
        return result.get('chapters', [])
    
    async def _revise_chapter_plan(self, task: Dict[str, Any]) -> Dict[str, Any]:
        """修订章节大纲"""
        chapter_num = task.get('chapter_number')
        failed_dims = task.get('failed_dimensions', [])
        
        logger.info(f"修订第{chapter_num}章大纲...")
        
        # 获取当前大纲
        book_plan = self.kv_store.get('book_plan')
        if not book_plan:
            return {'status': 'failed', 'error': '全书规划不存在'}
        
        # 找到对应章节
        for volume in book_plan['volumes']:
            for chapter in volume['chapters']:
                if chapter['chapter_number'] == chapter_num:
                    # 重新生成该章节大纲
                    revised = await self._regenerate_chapter_plan(chapter, failed_dims)
                    chapter.update(revised)
                    
                    # 保存更新后的规划
                    self.kv_store.set('book_plan', book_plan)
                    
                    return {
                        'status': 'success',
                        'revised_chapter': revised
                    }
        
        return {'status': 'failed', 'error': f'未找到第{chapter_num}章'}
    
    async def _regenerate_chapter_plan(self, chapter: Dict, failed_dims: List[str]) -> Dict[str, Any]:
        """重新生成章节大纲"""
        prompt = f"""
你是一位资深小说大纲设计师。

请修订以下章节大纲，解决以下问题：{', '.join(failed_dims)}

原大纲：
{chapter}

请输出修订后的大纲（JSON格式）：
{{
  "title": "章节标题",
  "conflict": "核心冲突",
  "events": ["事件1", "事件2", "事件3"],
  "thrill": "爽点设计",
  "hook": "章末钩子",
  "foreshadowing": {{
    "plant": ["部署的伏笔"],
    "resolve": ["回收的伏笔"]
  }},
  "emotion_curve": 7,
  "characters_present": ["角色1", "角色2"]
}}
"""
        
        return await self.llm.generate_json(prompt, temperature=0.6)
