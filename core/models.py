"""数据模型定义"""

from typing import List, Dict, Any, Optional
from dataclasses import dataclass, field
from datetime import datetime
import json


@dataclass
class WorldSetting:
    """世界观设定"""
    title: str
    era: str
    geography: Dict[str, Any]
    factions: List[Dict[str, Any]]
    power_system: Dict[str, Any]
    society: Dict[str, Any]
    taboos: List[str]
    main_conflict: str
    
    def summary(self) -> str:
        """生成摘要"""
        return f"""
标题：{self.title}
时代：{self.era}
地理：{self.geography.get('description', '')}
势力：{', '.join([f['name'] for f in self.factions[:3]])}
力量体系：{self.power_system.get('rules', '无')}
核心冲突：{self.main_conflict}
"""
    
    def to_dict(self) -> Dict[str, Any]:
        """转换为字典"""
        return {
            'title': self.title,
            'era': self.era,
            'geography': self.geography,
            'factions': self.factions,
            'power_system': self.power_system,
            'society': self.society,
            'taboos': self.taboos,
            'main_conflict': self.main_conflict
        }
    
    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> 'WorldSetting':
        """从字典创建"""
        return cls(**data)


@dataclass
class Character:
    """角色"""
    name: str
    age: int
    appearance: str
    personality: List[str]
    motivation: str
    golden_finger: str
    weakness: str
    growth_arc: str
    speech_habit: str
    role_type: str = "supporting"  # protagonist/supporting/antagonist
    role: Optional[str] = None
    relationship_with_protagonist: Optional[str] = None
    conflict_with_protagonist: Optional[str] = None
    
    def summary(self) -> str:
        """生成摘要"""
        return f"{self.name}（{self.age}岁）：{', '.join(self.personality)}，动机：{self.motivation}"
    
    def to_dict(self) -> Dict[str, Any]:
        """转换为字典"""
        return {
            'name': self.name,
            'age': self.age,
            'appearance': self.appearance,
            'personality': self.personality,
            'motivation': self.motivation,
            'golden_finger': self.golden_finger,
            'weakness': self.weakness,
            'growth_arc': self.growth_arc,
            'speech_habit': self.speech_habit,
            'role_type': self.role_type,
            'role': self.role,
            'relationship_with_protagonist': self.relationship_with_protagonist,
            'conflict_with_protagonist': self.conflict_with_protagonist
        }
    
    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> 'Character':
        """从字典创建"""
        return cls(**data)


@dataclass
class Relationship:
    """角色关系"""
    from_character: str
    to_character: str
    relationship_type: str
    intensity: int
    evolution: str
    
    def to_dict(self) -> Dict[str, Any]:
        """转换为字典"""
        return {
            'from': self.from_character,
            'to': self.to_character,
            'type': self.relationship_type,
            'intensity': self.intensity,
            'evolution': self.evolution
        }
    
    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> 'Relationship':
        """从字典创建"""
        return cls(
            from_character=data['from'],
            to_character=data['to'],
            relationship_type=data['type'],
            intensity=data['intensity'],
            evolution=data['evolution']
        )


@dataclass
class ChapterPlan:
    """章节大纲"""
    chapter_number: int
    title: str
    conflict: str
    events: List[str]
    thrill: str
    hook: str
    foreshadowing: Dict[str, List[str]]
    emotion_curve: int
    characters_present: List[str]
    volume_id: Optional[str] = None
    
    def summary(self) -> str:
        """生成摘要"""
        return f"第{self.chapter_number}章 {self.title}：{self.conflict}"
    
    def to_dict(self) -> Dict[str, Any]:
        """转换为字典"""
        return {
            'chapter_number': self.chapter_number,
            'title': self.title,
            'conflict': self.conflict,
            'events': self.events,
            'thrill': self.thrill,
            'hook': self.hook,
            'foreshadowing': self.foreshadowing,
            'emotion_curve': self.emotion_curve,
            'characters_present': self.characters_present,
            'volume_id': self.volume_id
        }
    
    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> 'ChapterPlan':
        """从字典创建"""
        return cls(**data)


@dataclass
class Chapter:
    """章节"""
    plan: ChapterPlan
    content: str
    word_count: int
    verification_result: Optional[Dict[str, Any]] = None
    
    def to_dict(self) -> Dict[str, Any]:
        """转换为字典"""
        return {
            'plan': self.plan.to_dict(),
            'content': self.content,
            'word_count': self.word_count,
            'verification_result': self.verification_result
        }
    
    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> 'Chapter':
        """从字典创建"""
        plan = ChapterPlan.from_dict(data['plan'])
        return cls(
            plan=plan,
            content=data['content'],
            word_count=data['word_count'],
            verification_result=data.get('verification_result')
        )


@dataclass
class VolumePlan:
    """卷大纲"""
    volume_id: str
    title: str
    goal: str
    turning_point: str
    word_count: int
    chapters: List[ChapterPlan] = field(default_factory=list)
    
    def to_dict(self) -> Dict[str, Any]:
        """转换为字典"""
        return {
            'volume_id': self.volume_id,
            'title': self.title,
            'goal': self.goal,
            'turning_point': self.turning_point,
            'word_count': self.word_count,
            'chapters': [c.to_dict() for c in self.chapters]
        }
    
    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> 'VolumePlan':
        """从字典创建"""
        chapters = [ChapterPlan.from_dict(c) for c in data.get('chapters', [])]
        return cls(
            volume_id=data['volume_id'],
            title=data['title'],
            goal=data['goal'],
            turning_point=data['turning_point'],
            word_count=data['word_count'],
            chapters=chapters
        )


@dataclass
class OverallPlan:
    """全书主线规划"""
    theme: str
    three_act_structure: Dict[str, Any]
    key_turning_points: List[str]
    ending: str
    thrill_distribution: str
    
    def to_dict(self) -> Dict[str, Any]:
        """转换为字典"""
        return {
            'theme': self.theme,
            'three_act_structure': self.three_act_structure,
            'key_turning_points': self.key_turning_points,
            'ending': self.ending,
            'thrill_distribution': self.thrill_distribution
        }
    
    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> 'OverallPlan':
        """从字典创建"""
        return cls(**data)


@dataclass
class BookPlan:
    """全书规划"""
    overall: OverallPlan
    volumes: List[VolumePlan]
    
    def total_chapters(self) -> int:
        """总章节数"""
        return sum(len(v.chapters) for v in self.volumes)
    
    def total_words(self) -> int:
        """总字数"""
        return sum(v.word_count for v in self.volumes)
    
    def to_dict(self) -> Dict[str, Any]:
        """转换为字典"""
        return {
            'overall': self.overall.to_dict(),
            'volumes': [v.to_dict() for v in self.volumes]
        }
    
    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> 'BookPlan':
        """从字典创建"""
        overall = OverallPlan.from_dict(data['overall'])
        volumes = [VolumePlan.from_dict(v) for v in data['volumes']]
        return cls(overall=overall, volumes=volumes)


@dataclass
class VerificationResult:
    """校验结果"""
    passed: bool
    failed_dimensions: List[str]
    details: List[Dict[str, Any]]
    fix_suggestions: List[str]
    
    def to_dict(self) -> Dict[str, Any]:
        """转换为字典"""
        return {
            'passed': self.passed,
            'failed_dimensions': self.failed_dimensions,
            'details': self.details,
            'fix_suggestions': self.fix_suggestions
        }
    
    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> 'VerificationResult':
        """从字典创建"""
        return cls(**data)
