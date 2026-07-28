"""Agent基类"""

from typing import Dict, Any, Optional
from loguru import logger
from core.llm_client import LLMClient


class BaseAgent:
    """Agent基类"""
    
    def __init__(self, agent_id: str, llm_client: LLMClient):
        """初始化Agent"""
        self.agent_id = agent_id
        self.llm = llm_client
        self.state = "idle"  # idle/working/waiting
        logger.info(f"Agent {agent_id} 初始化完成")
    
    async def execute(self, task: Dict[str, Any]) -> Dict[str, Any]:
        """执行任务（子类实现）"""
        raise NotImplementedError("子类必须实现execute方法")
    
    def update_state(self, state: str):
        """更新状态"""
        self.state = state
        logger.debug(f"[{self.agent_id}] 状态更新: {state}")
