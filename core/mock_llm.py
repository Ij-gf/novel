"""离线 / mock LLM（无 Key 也能启动与演示全流程）

设计目标：
- 与 core.llm_client.LLMClient 完全相同的异步接口，便于直接替换；
- 输出可确定复现（不需要网络、不消耗 token）；
- 生成的章节字数落在既有硬门槛 2000-3000 字内，保证 10 维校验中的字数门槛不被绕过；
- 支持 fail_chapters：把指定章节的正文写短，用于稳定复现「校验失败 → 留稿」场景（F6）。
"""

import asyncio
import json
import re
from typing import Any, Dict, List, Optional

MARKER = "【离线模拟文本】"

_PARAGRAPHS = [
    "雨停之后，城西旧仓库的铁皮顶还在滴水，一下一下，敲得人心烦。顾行舟站在门口，手指在裤缝上蹭了蹭，掌心全是凉的。",
    "对面那个戴鸭舌帽的男人把文件袋往桌上一推，抬了抬下巴：先看货，再谈价。语气不重，尾音却压着，像刀背贴在皮肤上。",
    "顾行舟没急着伸手。他先扫了一眼桌角那道新划痕，又看了看男人鞋底的泥，才慢慢坐下。这个动作让屋里的空气松了一寸。",
    "纸页翻到第三张，数字对上了。十年后的行情、今天没人当回事的旧厂房，还有那份被压在抽屉最底层的协议，全在眼前。",
    "“你只有十分钟。”男人看了眼表。顾行舟笑了一下，把文件推回去，说出的话却让对方的笑僵在脸上：价格是错的，人也是错的。",
    "门外的雨又落下来，砸在积水里，溅起细小的白点。男人身后的两个人同时站直，屋里能听见衣料摩擦的声响。",
    "顾行舟没退。他把话拆得很慢，一条一条摆在桌面上：谁欠谁的人情，谁挪了哪笔款，谁在三天前见过不该见的人。",
    "鸭舌帽的手停住了。屋角那盏旧灯忽明忽暗，把他的表情切成两半，一半是警惕，一半是重新打量。",
    "“你到底是谁？”这句话问出来的时候，声音已经比刚才低了一截。顾行舟没回答，只把桌上的笔转了一圈，笔尖停在协议的签名处。",
    "这笔买卖不能这么做。他说完，起身，把外套搭在臂弯，走到门口又停下，背对着众人补了一句：想清楚再来找我，明天这个点，过时不候。",
    "巷子窄，车灯扫过墙面，广告纸被照得发白。他数着步子往前走，脑子里却在理另一件事：消息是谁放出去的。",
    "街口的便利店还亮着灯，收银台后面的姑娘正低头看手机。顾行舟买了一瓶水，拧开喝了一半，剩下的浇在路边的纸盒上。",
    "手机在口袋里震了两下，是个陌生号码。他没接，等第三遍响起来才按了免提，听筒里先传来一阵呼吸声。",
    "“东西拿到了吗？”对方的声音很轻，背景里有音乐。顾行舟把水瓶捏出响声，回了一句：你那边的人，手伸得太长。",
    "电话挂断，他站在路灯下没动。多年的经验告诉他，越是看起来干净的局，底下越脏。今天这步棋，必须比对方多看三步。",
    "回到住处已经是后半夜，楼道声控灯坏了两盏。他摸黑上楼，在三层半的平台停住，听见楼上有人在等他。",
    "脚步声很轻，却瞒不过他。顾行舟把钥匙换到左手，右手搭在扶手上，慢慢往上走，每一步都踩得很稳。",
    "来人是个瘦高的年轻人，抱着一摞账本，眼圈发红。话没说两句，膝盖先软了：顾哥，出事了，账上少了钱。",
    "顾行舟没开灯。他借着窗外的光，一页一页翻账，翻到中间忽然停住，指腹在一处墨色不同的地方按了按。",
    "字是后补的，笔迹模仿得很像，但写字的人心里急。他把账本合上，问了一句：这页谁经手。年轻人的脸一下白了。",
    "屋里静了很久。顾行舟起身倒了杯水，放到年轻人面前，语气缓下来：别慌，先把你看到的从头说一遍，漏一个字都得重来。",
    "窗外的天开始泛白，楼下有早班的人推着车经过，金属摩擦地面的声音拖得很长。账说到一半，事情已经清楚了七分。",
    "剩下的三分藏在人心后面。顾行舟靠回椅背，闭了闭眼，再睁开时已经拿定了主意：这件事不能报，得先让对方自己动。",
    "天亮之后，他换了一件干净衬衫，去了那栋旧厂房。铁门半开，里面有人已经在等他，桌上摆着两杯还冒热气的茶。",
    "对方开口就是客气话，绕了三个圈子才转到正题。顾行舟听得很耐心，偶尔点头，直到听见那个名字才抬起眼皮。",
    "“他昨天来过。”顾行舟说的很平常，像在讲天气。对面端茶的手停在半空，茶水晃了一下，落到桌上。",
    "局面在这一刻翻了过来。他没拍桌子，也没放狠话，只把条件一条条说清楚：账要补，人要交，往后这条线谁也别越。",
    "从厂房出来时，日头已经高了。手机里躺着一条新消息，只有四个字：算你厉害。他看完删掉，顺手把号码拉黑。",
    "路边的小吃摊刚支起来，油锅响着。顾行舟要了一碗面，吃了两口，抬头看见街对面停了辆车，车窗降下一半。",
    "车里的人没下车，只朝他举了举杯。顾行舟把面钱压在碗底，起身往回走，经过那辆车时停了半秒。",
    "“下次别用这种法子。”他说得很轻。车窗后面的人笑了一声，没接话，玻璃慢慢升上去，映出他半张脸。",
    "回到办公室，桌上多了一个快递。拆开只有一张纸，上面写着一个日期和一串地址，字迹陌生，却和账本上的补字一模一样。",
    "顾行舟把纸对着窗光照了照，纸背有压痕，是从别的本子上撕下来的。他拿起笔，把那串地址抄进随身的本子，旁边画了个圈。",
    "门外传来敲门声，三下，停一下，再两下。暗号不差。他合上本子，拉开抽屉，把账本和一叠照片放了进去。",
    "进来的是老周，手里拎着两袋早饭，进门先看窗户，再看他脸色：昨晚没睡？顾行舟嗯了一声，把地址推过去。",
    "老周只看了一眼，眉头就皱起来：这地方三年前就封了。顾行舟把筷子放下，问：谁封的。老周沉默了几秒，说了个名字。",
    "这个名字一出来，屋里的空气就变了。顾行舟靠在椅背上，眼睛望着天花板，像在算一笔很久以前就该算的账。",
    "“准备一下。”他站起身，把外套从椅背上拿下来，“今天下午，我们去看看那栋封了三年的楼。”",
]

_DIALOGUES = [
    "“你不怕？”老周问。顾行舟把车钥匙在掌心转了一圈：“怕，但更怕什么都不知道。”",
    "“这事要是翻出来，得有人兜不住。”顾行舟点头：“所以才要翻。”",
    "“你想清楚，走这一步就回不了头了。”他笑了一下：“我本来就没打算回头。”",
    "“他们人多。”顾行舟说：“人多，心就不齐。”",
]


def _extract(prompt: str, pattern: str, default: str = "") -> str:
    match = re.search(pattern, prompt)
    return match.group(1).strip() if match else default


def _chapter_number(prompt: str) -> int:
    for pattern in (r"章节序号：(\d+)", r"第(\d+)章是开篇", r"第(\d+)章"):
        match = re.search(pattern, prompt)
        if match:
            return int(match.group(1))
    return 0


def _build_chapter_text(prompt: str, length: int, variant: int = 0) -> str:
    title = _extract(prompt, r"章节标题：([^\n]+)") or _extract(prompt, r"【原章节标题】([^\n]+)")
    chapter_num = _chapter_number(prompt)
    head = f"{MARKER} 第{chapter_num}章 {title}".strip()
    if variant:
        head += "（改写稿）"
    pieces = [head]
    index = variant * 7
    while len("\n".join(pieces)) < length:
        pieces.append(_PARAGRAPHS[index % len(_PARAGRAPHS)])
        if index % 9 == 8:
            pieces.append(_DIALOGUES[(index // 9) % len(_DIALOGUES)])
        index += 1
    text = "\n".join(pieces)
    if len(text) > length + 120:
        text = text[: length + 120].rstrip()
    return text


def _world_payload() -> Dict[str, Any]:
    return {
        "title": "离线模拟·旧城账本",
        "era": "当代都市，旧城改造前后",
        "geography": {"locations": ["城西旧仓库", "老纺织厂", "南街便利店"], "description": "以旧城改造为背景的沿海城市"},
        "factions": [
            {"name": "顾氏商会", "goal": "夺回被侵吞的资产", "resources": "旧账本与人脉", "conflict_with": ["恒昌集团"]},
            {"name": "恒昌集团", "goal": "吞并旧城地块", "resources": "资金与关系网", "conflict_with": ["顾氏商会"]},
        ],
        "power_system": {"has_supernatural": False, "rules": "现实向商战，无超自然设定", "levels": []},
        "society": {"politics": "地方商会与集团博弈", "economy": "旧城改造成风口", "culture": "重人情、讲规矩"},
        "taboos": ["不写违法违规细节", "不涉及真实企业"],
        "main_conflict": "主角带着十年记忆重来一次，要拿回本该属于自己的东西",
    }


def _characters_payload() -> Dict[str, Any]:
    return {
        "protagonist": {
            "name": "顾行舟",
            "age": 32,
            "appearance": "身形清瘦，眼神很沉，习惯穿深色衬衫",
            "personality": ["冷静", "记仇", "护短"],
            "motivation": "查清父辈旧案，拿回被吞掉的资产",
            "golden_finger": "记得十年后发生的每一件大事",
            "weakness": "对身边人过于心软",
            "growth_arc": "从独自复仇到学会与人并肩",
            "speech_habit": "说话慢，喜欢用短句",
        },
        "supporting": [
            {
                "name": "老周",
                "role": "朋友",
                "personality": ["谨慎", "忠诚"],
                "motivation": "保住跟着自己的兄弟",
                "relationship_with_protagonist": "旧部兼搭档",
                "speech_habit": "爱叹气，习惯先泼冷水",
            },
            {
                "name": "林晚",
                "role": "爱人",
                "personality": ["清醒", "倔强"],
                "motivation": "把真相写完",
                "relationship_with_protagonist": "记者，掌握关键线索",
                "speech_habit": "问句多，语速快",
            },
        ],
        "antagonist": {
            "name": "沈万山",
            "role": "反派",
            "personality": ["沉稳", "狠"],
            "motivation": "彻底吞下旧城地块",
            "conflict_with_protagonist": "当年旧案的直接受益者",
            "speech_habit": "客气话里藏刀",
        },
        "relationships": [
            {"from": "顾行舟", "to": "沈万山", "type": "敌对", "intensity": 9, "evolution": "从试探到正面开战"},
            {"from": "顾行舟", "to": "林晚", "type": "情感", "intensity": 7, "evolution": "从利用到并肩"},
        ],
    }


def _overall_payload() -> Dict[str, Any]:
    return {
        "theme": "一个人带着十年记忆，把被吞掉的东西一件件拿回来",
        "three_act_structure": {
            "act1": "旧仓库谈判，拿到第一份账本",
            "act2": "顺着补字查到封了三年的旧厂房",
            "act3": "公开最后一页账，正面开战",
        },
        "key_turning_points": ["识破设局", "账本补字被证实伪造", "名单上的名字"],
        "ending": "旧案翻出，主角拿回资产也付出了代价",
        "thrill_distribution": "每三章一次正面反击，章末留悬念",
    }


def _volumes_payload() -> Dict[str, Any]:
    return {
        "volumes": [
            {
                "volume_id": "v1",
                "title": "第一卷 旧城账本",
                "goal": "拿回第一块地，站稳脚跟",
                "turning_point": "账本补字被证实为伪造",
                "word_count": 15000,
            }
        ]
    }


def _revise_payload() -> Dict[str, Any]:
    return {
        "title": "修订后的章节",
        "conflict": "主角在旧城棋局里再抢先手",
        "events": ["发现新线索", "当面对质", "拿走主动权"],
        "thrill": "反手翻盘",
        "hook": "旧对手突然现身",
        "foreshadowing": {"plant": [], "resolve": []},
        "emotion_curve": 7,
        "characters_present": ["顾行舟", "老周"],
    }


def _plan_payload(chapter_count: int = 6) -> Dict[str, Any]:
    titles = [
        "旧仓库的十分钟",
        "账本上的补字",
        "封了三年的楼",
        "谁在放消息",
        "对不上的数字",
        "明天这个点",
    ]
    events_pool = [
        ["低价收厂谈判", "识破对方设局", "留下再谈的余地"],
        ["发现账本被改", "锁定经手人", "决定不惊动对方"],
        ["踩点旧厂房", "遇到旧人", "拿到半张名单"],
        ["追查消息源", "反将一军", "拿到转账凭证"],
        ["核对仓库流水", "当面对质", "逼出背后的人"],
        ["公开最后一页账", "局势反转", "新的对手浮出水面"],
    ]
    chapters = []
    for index in range(chapter_count):
        chapter_number = index + 1
        chapters.append(
            {
                "chapter_number": chapter_number,
                "title": titles[index % len(titles)],
                "conflict": f"第{chapter_number}章：顾行舟在旧城改造的棋局里抢先一步",
                "events": events_pool[index % len(events_pool)],
                "thrill": "当场识破对方的算计，反手拿走主动权",
                "hook": "名单上出现了一个不该出现的名字",
                "foreshadowing": {
                    "plant": [f"第{chapter_number}章埋下的线索：账本第{chapter_number}页"],
                    "resolve": [],
                },
                "emotion_curve": 6 + (index % 4),
                "characters_present": ["顾行舟", "老周", "沈万山"],
            }
        )
    return {
        "chapters": chapters,
    }


class MockLLMClient:
    """离线 mock LLM，接口与 LLMClient 一致"""

    def __init__(
        self,
        delay: float = 0.0,
        chapter_length: int = 2450,
        fail_chapters: Optional[List[int]] = None,
    ):
        self.delay = max(0.0, float(delay or 0.0))
        self.chapter_length = int(chapter_length or 2450)
        self.fail_chapters = set(int(n) for n in (fail_chapters or []))

    async def _tick(self):
        if self.delay:
            await asyncio.sleep(self.delay)

    @staticmethod
    def _kind(prompt: str) -> str:
        text = prompt or ""
        if "best_candidate" in text:
            return "select"
        if '"passed"' in text or "请评估" in text:
            return "verify"
        if "修订" in text and "大纲" in text:
            return "revise"
        if "【写作要求】" in text or "请开始写作" in text:
            return "chapter"
        if "卷大纲" in text or '"volumes"' in text:
            return "volumes"
        if "细纲" in text or '"chapters"' in text:
            return "chapters"
        if "三幕结构" in text or '"theme"' in text:
            return "overall"
        if "角色" in text and ("protagonist" in text or "角色设计师" in text):
            return "characters"
        if "世界观" in text:
            return "world"
        return "chapter"

    async def generate(
        self,
        prompt: str,
        system_prompt: Optional[str] = None,
        temperature: float = 0.7,
        max_tokens: int = 4000,
        response_format: Optional[Dict[str, str]] = None,
    ) -> str:
        await self._tick()
        kind = self._kind(prompt)
        if kind == "select":
            return json.dumps({"best_candidate": 1, "reason": "离线模式：取第一个候选"}, ensure_ascii=False)
        if kind == "revise":
            return json.dumps(_revise_payload(), ensure_ascii=False)
        if kind == "chapters":
            return json.dumps(_plan_payload(), ensure_ascii=False)
        if kind == "overall":
            return json.dumps(_overall_payload(), ensure_ascii=False)
        if kind == "volumes":
            return json.dumps(_volumes_payload(), ensure_ascii=False)
        if kind == "world":
            return json.dumps(_world_payload(), ensure_ascii=False)
        if kind == "characters":
            return json.dumps(_characters_payload(), ensure_ascii=False)
        if kind == "verify":
            return json.dumps(
                {"passed": True, "score": 9, "issues": [], "fix_suggestion": ""}, ensure_ascii=False
            )
        chapter_number = _chapter_number(prompt)
        length = 800 if chapter_number in self.fail_chapters else self.chapter_length
        is_rewrite = "改写任务" in prompt or "【改写要求】" in prompt
        return _build_chapter_text(prompt, length, variant=1 if is_rewrite else 0)

    async def generate_json(
        self,
        prompt: str,
        system_prompt: Optional[str] = None,
        temperature: float = 0.7,
        max_tokens: int = 4000,
    ) -> Dict[str, Any]:
        return json.loads(await self.generate(prompt, system_prompt, temperature, max_tokens))

    async def generate_multiple(
        self,
        prompt: str,
        n: int = 3,
        system_prompt: Optional[str] = None,
        temperature_range: tuple = (0.7, 0.9),
    ) -> List[str]:
        results = []
        for _ in range(max(1, n)):
            results.append(await self.generate(prompt, system_prompt, temperature_range[0]))
        return results
