"""数据模型定义"""

from typing import Dict, Any, List, Optional
from dataclasses import dataclass, field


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
    
    def to_dict(self) -> Dict[str, Any]:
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
        return cls(
            title=data.get('title', ''),
            era=data.get('era', ''),
            geography=data.get('geography', {}),
            factions=data.get('factions', []),
            power_system=data.get('power_system', {}),
            society=data.get('society', {}),
            taboos=data.get('taboos', []),
            main_conflict=data.get('main_conflict', '')
        )


@dataclass
class ChapterPlan:
    """章节规划"""
    chapter_number: int
    title: str
    conflict: str
    events: List[str]
    thrill: str
    hook: str
    foreshadowing: Dict[str, List[str]]
    emotion_curve: int
    characters_present: List[str]
    
    def to_dict(self) -> Dict[str, Any]:
        return {
            'chapter_number': self.chapter_number,
            'title': self.title,
            'conflict': self.conflict,
            'events': self.events,
            'thrill': self.thrill,
            'hook': self.hook,
            'foreshadowing': self.foreshadowing,
            'emotion_curve': self.emotion_curve,
            'characters_present': self.characters_present
        }
    
    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> 'ChapterPlan':
        return cls(
            chapter_number=data.get('chapter_number', 0),
            title=data.get('title', ''),
            conflict=data.get('conflict', ''),
            events=data.get('events', []),
            thrill=data.get('thrill', ''),
            hook=data.get('hook', ''),
            foreshadowing=data.get('foreshadowing', {'plant': [], 'resolve': []}),
            emotion_curve=data.get('emotion_curve', 5),
            characters_present=data.get('characters_present', [])
        )


@dataclass
class BookPlan:
    """全书规划"""
    overall: Dict[str, Any]
    volumes: List[Dict[str, Any]]
    
    def to_dict(self) -> Dict[str, Any]:
        return {
            'overall': self.overall,
            'volumes': self.volumes
        }
    
    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> 'BookPlan':
        return cls(
            overall=data.get('overall', {}),
            volumes=data.get('volumes', [])
        )
    
    def get_total_chapters(self) -> int:
        """获取总章节数"""
        total = 0
        for volume in self.volumes:
            total += len(volume.get('chapters', []))
        return total
    
    def get_all_chapter_plans(self) -> List[Dict[str, Any]]:
        """获取所有章节规划"""
        all_chapters = []
        for volume in self.volumes:
            all_chapters.extend(volume.get('chapters', []))
        return all_chapters
