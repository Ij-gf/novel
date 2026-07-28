"""LLM客户端封装"""

import json
import asyncio
from typing import Dict, Any, List, Optional
from openai import AsyncOpenAI
from loguru import logger


class LLMClient:
    """DeepSeek API客户端"""
    
    def __init__(self, api_key: str, base_url: str, model: str = "deepseek-chat"):
        self.client = AsyncOpenAI(api_key=api_key, base_url=base_url)
        self.model = model
    
    async def generate(
        self,
        prompt: str,
        system_prompt: Optional[str] = None,
        temperature: float = 0.7,
        max_tokens: int = 4000,
        response_format: Optional[Dict[str, str]] = None
    ) -> str:
        """生成文本"""
        messages = []
        
        if system_prompt:
            messages.append({"role": "system", "content": system_prompt})
        
        messages.append({"role": "user", "content": prompt})
        
        try:
            params = {
                "model": self.model,
                "messages": messages,
                "temperature": temperature,
                "max_tokens": max_tokens
            }
            if response_format:
                params["response_format"] = response_format

            response = await self.client.chat.completions.create(**params)
            
            return response.choices[0].message.content
            
        except Exception as e:
            logger.error(f"LLM调用失败: {e}")
            raise
    
    async def generate_json(
        self,
        prompt: str,
        system_prompt: Optional[str] = None,
        temperature: float = 0.7,
        max_tokens: int = 4000
    ) -> Dict[str, Any]:
        """生成JSON格式响应"""
        try:
            # DeepSeek API要求prompt中必须包含"json"这个词
            if "json" not in prompt.lower():
                prompt = prompt + "\n\n请以JSON格式输出。"
            
            response = await self.generate(
                prompt=prompt,
                system_prompt=system_prompt,
                temperature=temperature,
                max_tokens=max_tokens,
                response_format={"type": "json_object"}
            )
            
            # 尝试解析JSON
            try:
                return json.loads(response)
            except json.JSONDecodeError as e:
                # 如果解析失败，尝试修复截断的JSON
                logger.warning(f"JSON解析失败，尝试修复: {e}")
                fixed_response = self._try_fix_json(response)
                if fixed_response:
                    return fixed_response
                # 如果修复失败，重新生成一次
                logger.warning("JSON修复失败，重新生成...")
                response = await self.generate(
                    prompt=prompt,
                    system_prompt=system_prompt,
                    temperature=temperature,
                    max_tokens=max_tokens,
                    response_format={"type": "json_object"}
                )
                return json.loads(response)
            
        except json.JSONDecodeError as e:
            logger.error(f"JSON解析失败: {e}")
            logger.debug(f"原始响应: {response}")
            raise
        except Exception as e:
            logger.error(f"JSON生成失败: {e}")
            raise
    
    def _try_fix_json(self, text: str) -> Optional[Dict[str, Any]]:
        """尝试修复截断的JSON"""
        import re
        
        # 移除末尾的不完整字符串
        text = re.sub(r',\s*"[^"]*$', '', text)
        text = re.sub(r',\s*\d+$', '', text)
        text = re.sub(r',\s*true$', '', text)
        text = re.sub(r',\s*false$', '', text)
        text = re.sub(r',\s*null$', '', text)
        
        # 补全缺失的括号
        open_braces = text.count('{') - text.count('}')
        open_brackets = text.count('[') - text.count(']')
        
        if open_braces > 0:
            text += '}' * open_braces
        if open_brackets > 0:
            text += ']' * open_brackets
        
        try:
            return json.loads(text)
        except:
            return None
    
    async def generate_multiple(
        self,
        prompt: str,
        n: int = 3,
        system_prompt: Optional[str] = None,
        temperature_range: tuple = (0.7, 0.9)
    ) -> List[str]:
        """生成多个候选文本"""
        tasks = []
        
        for i in range(n):
            # 温度递增
            temp = temperature_range[0] + (temperature_range[1] - temperature_range[0]) * i / max(n - 1, 1)
            
            task = self.generate(
                prompt=prompt,
                system_prompt=system_prompt,
                temperature=temp
            )
            tasks.append(task)
        
        results = await asyncio.gather(*tasks, return_exceptions=True)
        
        # 过滤异常结果
        valid_results = [r for r in results if not isinstance(r, Exception)]
        
        if not valid_results:
            logger.error("所有生成任务都失败")
            raise Exception("生成任务全部失败")
        
        return valid_results
