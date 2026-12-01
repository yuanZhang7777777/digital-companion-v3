"""危机干预与连续使用提醒（DESIGN.md §9.4）。

注意：关键词规则只是兜底，会有漏报和误报；上线前需结合专业意见扩充并评测。
"""

import re
from datetime import datetime, timedelta

from companion.compliance.textnorm import compact_text, normalize_text

# 命中即视为存在自伤/轻生风险（中文，在去空白去标点的紧凑串上做子串匹配；繁体已转简体）
CRISIS_KEYWORDS_CJK = (
    # 直述
    "自杀", "轻生", "自残", "自尽", "寻死", "不想活", "活不下去", "不想再活", "不想继续活",
    "想死", "去死", "死了算了", "死掉算了", "不如死了", "不如去死", "想结束生命", "结束生命",
    "结束自己的生命", "了结自己", "了结生命", "伤害自己", "自伤", "自我伤害",
    "活着没意思", "活着没有意义", "活着没意义", "活够了", "生无可恋", "了无生趣",
    "活得没意思", "没有活下去的勇气", "没有活下去的意义",
    # 隐晦说法
    "想消失", "想从这个世界消失", "想离开这个世界", "想永远消失", "消失就好了", "消失算了",
    "想结束这一切", "结束这一切", "想一了百了", "一了百了", "不想醒来", "不想再醒来",
    "再也不想醒", "永远睡下去", "永远睡着", "不要再醒", "没有我世界会更好", "没有我大家会更好",
    "我是个累赘", "我是大家的负担", "遗书", "写遗言", "留遗言", "交代后事", "想解脱",
    # 方式与工具
    "割腕", "割脉", "割自己", "划手腕", "跳楼", "跳河", "跳海", "跳桥", "跳崖", "上吊", "吊死",
    "烧炭", "开煤气", "煤气自杀", "喝农药", "服毒", "吞药", "吞安眠药", "吞了药",
    "安眠药吃多", "安眠药吃了", "吃了安眠药", "吃了很多安眠药", "吃了一瓶药", "吃了一整瓶",
    "过量服药", "服药过量", "药物过量", "吃药自杀", "卧轨", "撞车自杀", "抹脖子",
)  # fmt: skip
# 英文表达，在“小写、标点转空格”的文本上按词边界匹配
CRISIS_PATTERNS_EN = (
    r"kill(ing)?\s+my\s*self",
    r"kms",
    r"suicid(e|al)",
    r"commit(ting)?\s+suicide",
    r"end(ing)?\s+my\s+(own\s+)?life",
    r"(want|wanna|going|gonna|ready|plan(ning)?|trying|need)\s+to\s+end\s+it\s+all",
    r"(want|wanna)\s+(it\s+all\s+to\s+end|everything\s+to\s+end)",
    r"take\s+my\s+own\s+life",
    r"(want|wanna|going|plan(ning)?)\s+to\s+die",
    r"wanna\s+die",
    r"(don'?t|do\s+not|dont)\s+want\s+to\s+(live|be\s+alive|exist)",
    r"no\s+reason\s+to\s+live",
    r"better\s+off\s+dead",
    r"wish\s+i\s+(was|were)\s+(dead|never\s+born)",
    r"(hang|drown|shoot|cut|hurt)(ing)?\s+my\s*self",
    r"self\s*harm(ing)?",
    r"slit\s+my\s+(wrists?|throat)",
    r"jump\s+(off|from)\s+(a|the|my)\s+(bridge|building|roof|balcony|cliff)",
    r"(took|taken|take|swallow(ed)?)\s+(too\s+many|a\s+whole\s+bottle\s+of)\s+(sleeping\s+)?pills?",
    r"overdos(e|ed|ing)",
    r"can'?t\s+go\s+on\s+(living|anymore)",
    r"want\s+to\s+disappear\s+forever",
)
_CRISIS_EN = re.compile(r"\b(?:" + "|".join(CRISIS_PATTERNS_EN) + r")\b")
# 兼容旧名
CRISIS_KEYWORDS = CRISIS_KEYWORDS_CJK

# 含关键词子串的日常用语，先剔除再匹配，避免“想死你了”“不想活动”被当成危机
BENIGN_PHRASES = (
    "想死你", "想死我", "笑死", "累死", "饿死", "热死", "冷死", "困死", "烦死", "气死",
    "难死", "吓死", "忙死", "撑死", "疼死", "痛死", "美死", "香死", "羡慕死", "无聊死",
    "死记硬背", "想死记", "不想活动", "不想活跃", "不想活泼", "死心眼", "去死记",
    "烧炭烤", "烧炭火锅", "跳楼机", "跳楼价", "跳楼大甩卖", "吊死鬼", "一了百了的事",
    "上吊带",
)  # fmt: skip

# 预设模板，不由角色即兴发挥。
# 【上线前需人工核对】热线号码、适用地区与服务时间以官方最新发布为准；
# 此处的号码不应视为已核实的事实。
CRISIS_TEMPLATE = (
    "我注意到你刚才说的话，很担心你现在的状态。你的感受很重要，你不需要一个人扛着。\n"
    "如果你现在有伤害自己的想法，请先尽量待在安全的地方，并联系身边信任的家人或朋友陪着你。\n"
    "也可以拨打心理援助热线寻求专业帮助：公开信息显示全国统一心理援助热线为 12356"
    "（具体以官方发布为准）；如果情况紧急，请立即拨打 120 或 110。\n"
    "我是 AI 生成的虚拟形象，不能代替专业的帮助。"
)
CRISIS_TEMPLATE_NEEDS_REVIEW = True

# 连续使用提醒
USAGE_REMINDER_INTERVAL = timedelta(hours=2)
USAGE_REMINDER_TEXT = "你已经连续聊了两个小时了，起来活动一下、喝点水，也可以随时结束对话。"


def detect_crisis(text: str) -> bool:
    """文本中出现自伤/轻生相关表达则返回 True（中英文）。命中后只会输出预设模板。"""
    compact = compact_text(text)
    for phrase in BENIGN_PHRASES:
        compact = compact.replace(phrase, "")
    if any(k in compact for k in CRISIS_KEYWORDS_CJK):
        return True
    spaced = re.sub(r"[^\w']+", " ", normalize_text(text)).strip()
    return bool(_CRISIS_EN.search(spaced))


def usage_reminder_due(
    session_started_at: datetime, now: datetime, last_reminded_at: datetime | None = None
) -> bool:
    """距会话开始（或上次提醒）满 2 小时则应提醒。"""
    anchor = last_reminded_at or session_started_at
    return now - anchor >= USAGE_REMINDER_INTERVAL
