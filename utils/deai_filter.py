"""去AI化过滤器 - 自动替换AI味表达"""

import re
from typing import List, Tuple


# AI味表达及其替换方案
AI_EXPRESSIONS: List[Tuple[str, str]] = [
    # 连接词类
    ("值得注意的是", "不过"),
    ("需要注意的是", "不过"),
    ("需要指出的是", "其实"),
    ("众所周知", ""),
    ("不言而喻", ""),
    ("显而易见", ""),
    
    # 总结词类
    ("总之", "说白了"),
    ("综上所述", "说到底"),
    ("由此可见", "这么一看"),
    ("总而言之", "说白了"),
    ("归根结底", "说到底"),
    ("总的来说", "整体看"),
    
    # 转折词类
    ("然而", "但"),
    ("然而却", "但"),
    ("尽管如此", "虽然这样"),
    ("即便如此", "就算这样"),
    ("话虽如此", "话是这么说"),
    
    # 递进词类
    ("不仅如此", "而且"),
    ("更重要的是", "关键是"),
    ("尤其值得一提的是", "特别是"),
    ("更值得一提的是", "特别是"),
    
    # 因果词类
    ("因此", "所以"),
    ("因而", "所以"),
    ("之所以", "为啥"),
    ("究其原因", "为啥呢"),
    ("有鉴于此", "所以"),
    
    # 举例词类
    ("例如", "比如"),
    ("譬如", "比如"),
    ("诸如", "像"),
    ("以...为例", "拿...来说"),
    
    # 程度副词类
    ("极其", "特别"),
    ("极为", "特别"),
    ("非常", "挺"),
    ("相当", "挺"),
    ("颇为", "挺"),
    ("格外", "特别"),
    
    # 时间词类
    ("与此同时", "同时"),
    ("在此期间", "这期间"),
    ("随着时间的推移", "日子一天天过去"),
    ("随着时间的推移", "慢慢地"),
    
    # 情态动词类
    ("不禁", "忍不住"),
    ("不由得", "忍不住"),
    ("竟然", "居然"),
    ("居然", "没想到"),
    ("仿佛", "好像"),
    ("似乎", "好像"),
    ("宛如", "像"),
    ("犹如", "像"),
    ("恍若", "像"),
    
    # 心理描写类
    ("他的心中", "他心里"),
    ("她的内心", "她心里"),
    ("在心中", "在心里"),
    ("内心深处", "心底"),
    ("暗自想到", "心想"),
    ("暗自思忖", "心想"),
    
    # 其他AI味表达
    ("毫无疑问", "肯定"),
    ("毋庸置疑", "没得说"),
    ("不可否认", "确实"),
    ("事实上", "其实"),
    ("实际上", "其实"),
    ("从某种意义上说", "说白了"),
    ("在某种程度上", "有点"),
    ("毋庸置疑", "没得说"),
]

# 编译正则表达式，提高匹配效率
AI_PATTERNS = [(re.compile(re.escape(old)), new) for old, new in AI_EXPRESSIONS]


def filter_ai_expressions(text: str) -> str:
    """
    过滤AI味表达，替换为更自然的表达
    
    Args:
        text: 原始文本
        
    Returns:
        过滤后的文本
    """
    result = text
    
    for pattern, replacement in AI_PATTERNS:
        result = pattern.sub(replacement, result)
    
    # 清理多余的空格
    result = re.sub(r'\s+', ' ', result)
    result = re.sub(r'\s+([，。！？；：、])', r'\1', result)
    
    return result


def detect_ai_expressions(text: str) -> List[str]:
    """
    检测文本中的AI味表达
    
    Args:
        text: 待检测文本
        
    Returns:
        检测到的AI味表达列表
    """
    detected = []
    
    for old, _ in AI_EXPRESSIONS:
        if old in text:
            detected.append(old)
    
    return detected


def count_ai_expressions(text: str) -> int:
    """
    统计AI味表达的数量
    
    Args:
        text: 待统计文本
        
    Returns:
        AI味表达出现次数
    """
    count = 0
    
    for old, _ in AI_EXPRESSIONS:
        count += text.count(old)
    
    return count


def is_natural_enough(text: str, threshold: int = 3) -> bool:
    """
    判断文本是否足够自然（AI味表达少于阈值）
    
    Args:
        text: 待判断文本
        threshold: AI味表达阈值，默认3
        
    Returns:
        是否足够自然
    """
    return count_ai_expressions(text) <= threshold


if __name__ == "__main__":
    # 测试
    test_text = """
    值得注意的是，这个项目的成功不仅取决于技术实力，更重要的是团队合作。
    众所周知，创业之路充满挑战。然而，只要我们坚持不懈，终将取得成功。
    综上所述，这个项目有着广阔的前景。毫无疑问，我们会全力以赴。
    """
    
    print("原始文本：")
    print(test_text)
    print("\n检测到的AI味表达：")
    print(detect_ai_expressions(test_text))
    print(f"\nAI味表达数量：{count_ai_expressions(test_text)}")
    print(f"\n是否足够自然：{is_natural_enough(test_text)}")
    print("\n过滤后文本：")
    print(filter_ai_expressions(test_text))
