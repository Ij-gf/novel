"""
AI小说创作系统 - 主入口
多Agent协同，全自动创作
"""

import asyncio
import sys
from pathlib import Path
from loguru import logger
from tqdm import tqdm

from core.config import Config
from core.llm_client import LLMClient
from core.llm_factory import build_llm, is_mock_mode
from storage.kv_store import KVStore
from storage.vector_db import VectorDB

from agents.coordinator import CoordinatorAgent
from agents.world_agent import WorldAgent
from agents.character_agent import CharacterAgent
from agents.plan_agent import PlanAgent
from agents.generation_agent import GenerationAgent
from agents.verification_agent import VerificationAgent
from agents.memory_agent import MemoryAgent
from agents.output_agent import OutputAgent


class NovelAICreator:
    """AI小说创作系统"""
    
    def __init__(self, config_path: str = "config.yaml"):
        """初始化系统"""
        logger.info("初始化AI小说创作系统...")

        # 加载配置（缺文件时使用内置默认值，不抛异常）
        self.config = Config(config_path)

        # 初始化存储（放在配置目录下，便于便携版整体搬迁）
        data_dir = self.config.home / "data" / "cli"
        data_dir.mkdir(parents=True, exist_ok=True)
        self.kv_store = KVStore(str(data_dir / "kv_store.db"))
        self.vector_db = VectorDB(str(data_dir / "vector_db"))

        # 初始化LLM客户端（无 Key 时自动进入离线 mock 模式）
        self.llm_pro = build_llm(self.config, self.config.pro_model)
        self.llm_flash = build_llm(self.config, self.config.flash_model)
        if is_mock_mode(self.config):
            logger.warning("未配置 DeepSeek Key，已进入离线 mock 模式（不会消耗 token）")
        
        # 初始化Agent
        self.coordinator = CoordinatorAgent(self.llm_pro, self.kv_store)
        self.world_agent = WorldAgent(self.llm_pro, self.kv_store)
        self.character_agent = CharacterAgent(self.llm_pro, self.kv_store)
        self.plan_agent = PlanAgent(self.llm_pro, self.kv_store)
        self.generation_agent = GenerationAgent(self.llm_flash, self.kv_store)
        self.verification_agent = VerificationAgent(self.llm_pro, self.kv_store)
        self.memory_agent = MemoryAgent(self.llm_pro, self.kv_store, self.vector_db)
        self.output_agent = OutputAgent(self.llm_flash, self.kv_store, self.config.output_dir)
        
        logger.info("系统初始化完成")
    
    async def create_novel(self, keywords: list, genre: str, target_words: int = 300000):
        """创作小说主流程"""
        logger.info(f"开始创作小说: 关键词={keywords}, 类型={genre}, 目标字数={target_words}")
        
        try:
            # 阶段1: 初始化小说
            logger.info("=" * 60)
            logger.info("阶段1: 初始化小说")
            logger.info("=" * 60)
            await self.coordinator.execute({
                'action': 'initialize_novel',
                'keywords': keywords,
                'genre': genre,
                'target_words': target_words
            })
            
            # 阶段2: 生成世界观
            logger.info("=" * 60)
            logger.info("阶段2: 生成世界观")
            logger.info("=" * 60)
            world_result = await self.world_agent.execute({
                'action': 'generate_world',
                'keywords': keywords,
                'genre': genre
            })
            
            if world_result['status'] != 'success':
                raise Exception(f"世界观生成失败: {world_result.get('error')}")
            
            logger.info(f"✓ 世界观生成完成: {world_result['world'].get('title')}")
            
            # 阶段3: 生成角色
            logger.info("=" * 60)
            logger.info("阶段3: 生成角色")
            logger.info("=" * 60)
            character_result = await self.character_agent.execute({
                'action': 'generate_characters'
            })
            
            if character_result['status'] != 'success':
                raise Exception(f"角色生成失败: {character_result.get('error')}")
            
            protagonist = character_result['characters'].get('protagonist', {})
            logger.info(f"✓ 角色生成完成: 主角={protagonist.get('name')}")
            
            # 阶段4: 生成全书规划
            logger.info("=" * 60)
            logger.info("阶段4: 生成全书规划")
            logger.info("=" * 60)
            plan_result = await self.plan_agent.execute({
                'action': 'generate_plan',
                'target_words': target_words
            })
            
            if plan_result['status'] != 'success':
                raise Exception(f"全书规划失败: {plan_result.get('error')}")
            
            book_plan = plan_result['book_plan']
            total_chapters = sum(len(v['chapters']) for v in book_plan['volumes'])
            logger.info(f"✓ 全书规划完成: {len(book_plan['volumes'])}卷, {total_chapters}章")
            
            # 阶段5: 逐章生成+校验Loop
            logger.info("=" * 60)
            logger.info("阶段5: 逐章生成+校验")
            logger.info("=" * 60)
            await self._generate_all_chapters(book_plan)

            # 阶段5.5: 全局一致性校验
            logger.info("=" * 60)
            logger.info("阶段5.5: 全局一致性校验")
            logger.info("=" * 60)
            global_verify = await self.verification_agent.execute({
                'action': 'verify_global'
            })
            logger.info(f"全局校验结果: {global_verify}")
            
            # 阶段6: 导出小说
            logger.info("=" * 60)
            logger.info("阶段6: 导出小说")
            logger.info("=" * 60)
            export_result = await self.output_agent.execute({
                'action': 'export_novel'
            })
            
            if export_result['status'] != 'success':
                raise Exception(f"导出失败: {export_result.get('error')}")
            
            logger.info("=" * 60)
            logger.info("✓ 小说创作完成!")
            logger.info(f"输出目录: {export_result['output_dir']}")
            logger.info(f"总章节: {export_result['total_chapters']}")
            logger.info(f"总字数: {export_result['total_words']}")
            logger.info("=" * 60)
            
            return export_result
            
        except Exception as e:
            logger.error(f"创作失败: {e}")
            raise
    
    async def _generate_all_chapters(self, book_plan: dict):
        """生成所有章节"""
        all_chapters = []
        for volume in book_plan['volumes']:
            all_chapters.extend(volume['chapters'])
        
        total = len(all_chapters)
        logger.info(f"开始生成 {total} 章...")
        
        with tqdm(total=total, desc="生成进度") as pbar:
            for chapter_plan in all_chapters:
                chapter_num = chapter_plan['chapter_number']
                
                # 重试机制
                max_retries = self.config.max_retries
                success = False
                
                for attempt in range(max_retries):
                    try:
                        # 1. 检索上下文
                        context_result = await self.memory_agent.execute({
                            'action': 'retrieve_context',
                            'chapter_plan': chapter_plan
                        })
                        
                        # 2. 生成章节
                        gen_result = await self.generation_agent.execute({
                            'action': 'generate_chapter',
                            'chapter_plan': chapter_plan,
                            'context': context_result.get('context', {})
                        })
                        
                        if gen_result['status'] != 'success':
                            raise Exception(f"生成失败: {gen_result.get('error')}")
                        
                        chapter = gen_result['chapter']
                        
                        # 3. 校验章节
                        verify_result = await self.verification_agent.execute({
                            'action': 'verify_chapter',
                            'chapter': chapter
                        })
                        
                        if verify_result['status'] != 'success':
                            raise Exception(f"校验失败: {verify_result.get('error')}")
                        
                        if verify_result['passed']:
                            # 校验通过，更新记忆
                            await self.memory_agent.execute({
                                'action': 'update_memory',
                                'chapter': chapter
                            })
                            success = True
                            break
                        else:
                            # 校验失败
                            failed_dims = verify_result['failed_dimensions']
                            logger.warning(f"第{chapter_num}章校验失败 (尝试 {attempt+1}/{max_retries}): {failed_dims}")
                            
                            # 判断失败严重程度
                            serious_dims = ['时间线一致性', '角色状态一致性', '设定约束']
                            is_serious = any(dim in serious_dims for dim in failed_dims)
                            
                            if is_serious:
                                # 严重问题：重新规划
                                logger.warning(f"第{chapter_num}章存在严重问题，重新规划...")
                                revise_result = await self.plan_agent.execute({
                                    'action': 'revise_chapter_plan',
                                    'chapter_number': chapter_num,
                                    'failed_dimensions': failed_dims
                                })
                                
                                if revise_result['status'] == 'success':
                                    # 更新章节大纲
                                    chapter_plan = revise_result['revised_chapter']
                            else:
                                # 轻微问题：重新生成
                                logger.warning(f"第{chapter_num}章存在轻微问题，重新生成...")
                                regen_result = await self.generation_agent.execute({
                                    'action': 'regenerate_chapter',
                                    'chapter_number': chapter_num,
                                    'feedback': ', '.join(failed_dims)
                                })
                                
                                if regen_result['status'] == 'success':
                                    chapter = regen_result['chapter']
                                    # 重新校验
                                    verify_result2 = await self.verification_agent.execute({
                                        'action': 'verify_chapter',
                                        'chapter': chapter
                                    })
                                    
                                    if verify_result2['passed']:
                                        await self.memory_agent.execute({
                                            'action': 'update_memory',
                                            'chapter': chapter
                                        })
                                        success = True
                                        break
                        
                    except Exception as e:
                        logger.error(f"第{chapter_num}章生成异常 (尝试 {attempt+1}/{max_retries}): {e}")
                        if attempt == max_retries - 1:
                            logger.error(f"第{chapter_num}章最终失败，跳过")
                
                if success:
                    logger.info(f"✓ 第{chapter_num}章完成")
                else:
                    logger.warning(f"✗ 第{chapter_num}章失败，已跳过")
                
                pbar.update(1)


async def main():
    """主函数"""
    # 解析命令行参数
    import argparse
    
    parser = argparse.ArgumentParser(description='AI小说创作系统')
    parser.add_argument('--keywords', nargs='+', default=['都市', '重生', '商战'],
                        help='关键词列表，如: --keywords 都市 重生 商战')
    parser.add_argument('--genre', default='都市', help='小说类型，如: 都市、玄幻、言情')
    parser.add_argument('--words', type=int, default=300000, help='目标字数，默认300000')
    parser.add_argument('--config', default='config.yaml', help='配置文件路径')
    
    args = parser.parse_args()
    
    # 配置日志
    from pathlib import Path
    log_dir = Path("logs")
    log_dir.mkdir(exist_ok=True)

    logger.remove()
    logger.add(sys.stdout, format="<green>{time:YYYY-MM-DD HH:mm:ss}</green> | <level>{level: <8}</level> | <cyan>{name}</cyan>:<cyan>{function}</cyan>:<cyan>{line}</cyan> - <level>{message}</level>")
    logger.add(str(log_dir / "novel_ai.log"), rotation="10 MB")
    
    # 创建系统
    creator = NovelAICreator(args.config)
    
    # 创作小说
    await creator.create_novel(
        keywords=args.keywords,
        genre=args.genre,
        target_words=args.words
    )


if __name__ == "__main__":
    asyncio.run(main())
