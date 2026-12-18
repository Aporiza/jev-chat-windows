"""Small conversational cues used by both the prompt and deterministic re-ranker."""
import re
from typing import NamedTuple


class Cue(NamedTuple):
    kind: str = ''
    token: str = ''


# These hints are fixed literals. Never interpolate the incoming message into a system prompt.
HINTS = {
    'shortcode': '末句可能是缩写或误输入。保留原字母，简短问清含义，不展开猜测或替人做决定。'
                 '给两种不同口吻，例如直接确认与轻松接话。每句最多问一件事。',
    'nearby': '对方问的是附近的去处。缺少地点时只问大致区域或地标，无需详细地址，不要虚构当地信息。',
    'social': '顺着对方的招呼、致谢或收尾简短接话。不要硬找话题、盘问或假设双方经历。',
    'suggest': '对方在征求具体建议。给出两个不同的可选方案，每条先给一个具体选项，可附一句理由。'
               '尊重已给的限制，不要只反问偏好，也不要假装已经下单或约好。',
    'care': '先回应感受，可以给对方留出倾诉空间。避免猜原因、责备、追问细节或承诺代办。',
}

_SOCIAL = re.compile(r'(?:(?:ok(?:ay)?|thx|thanks?|hi|hello|hey|yo|bye|gn|gm|gg|lol|brb|ty|np|yyds|hh+)|'
                     r'(?:好[的哒嘞]?|行|嗯+|收到|知道了|明白了?|谢+你?|多谢|辛苦了?|嗨|哈喽|你们?好|'
                     r'早[安上]?好?|午安|晚安|晚上好|再见|拜拜|哈哈+))[啦哈啊哦呀呢哟喔嘛~～]*', re.I)
_SUGGEST = re.compile(r'(?:吃|喝|玩|读|看|逛|点)(?:一?点|些|个)?(?:啥|什么)|去(?:哪里|哪儿?)(?:玩|逛|吃|喝|好)|'
                      r'推荐.{0,8}(?:电影|剧|片|歌|书|景点|餐厅|菜|小吃|饮料|游戏|好玩|好吃)')
_CARE = re.compile(r'没(?:有)?过(?:关|面试|考试|初试|复试|了|啊|呀|$)|难过|难受|好累|太累|累死|压力|失眠|伤心|失败|'
                   r'焦虑|崩溃|(?:很|好|有点|真|太)烦|心情不好|委屈|失落|丢了|弄丢|搞砸|被拒|失恋')


def classify(turns):
    if not turns or turns[-1][0] in ('我', 'me', '本人'):
        return Cue()
    last = turns[-1][1].strip().rstrip('。！!~～. ')
    if _SOCIAL.fullmatch(last):
        return Cue('social', last)
    token = last.rstrip('？?')
    if (re.fullmatch('[a-zA-Z]{2,5}', token) and token.lower() not in ('no', 'yes', 'what', 'why', 'how', 'sorry', 'good', 'test')
            and (len(token) == 2 or token.isupper() or not re.search('[aeiou]', token, re.I))):
        if not any(token.casefold() in text.casefold() for _, text in turns[:-1]):
            return Cue('shortcode', token)
    if len(turns) == 1 and re.match(r'^(?:这|我这)?附近.{0,8}(?:好玩|好吃|去哪|推荐|吃啥|逛)', last):
        return Cue('nearby')
    if _SUGGEST.search(last) and not re.search(
            r'药|病|过敏|治疗|中毒|投资|股票|基金|昨天|刚才|上次|吃过|喝过|什么时间|什么时候|之前|说过|记得|你在|想吃什么|想喝什么', last):
        return Cue('suggest')
    if _CARE.search(last) and not re.search(r'不(?:太|再|怎么|觉得)?(?:难过|难受|累|伤心|烦|焦虑)|没有压力|没丢|不怕失败|[?？]|吗$', last):
        return Cue('care')
    return Cue()


_UNFOUNDED = re.compile(r'(?:我(?:已经)?(?:替你|帮你|给你)|我已经).{0,6}(?:报了?名|下单|约好|买了|点了|订了|付了|定了)')
_SUPPORT = re.compile(r'抱抱|辛苦|难受|不好受|不容易|心疼|理解|想聊|我(?:在|听)|陪你|歇|休息|别急|别太|慢慢来|缓缓|没关系')
_OFFER = re.compile(r'不如|要不(?!要你)|试[试下]|推荐|建议|比如|《.+》|来(?:一|个|点|杯|份|碗|块)|'
                    r'(?:吃|喝|去|看|逛|玩|听|读|点).{1,18}(?:吧|怎么样|如何|不错|挺好|呀|啊|[？?])')
_PROBE = re.compile(r'(?:什么|啥|怎么|哪[个儿里种]|去哪|想不想|喜欢|想吃|想喝|偏好|预算|几[点个人]|多少钱|为啥|为什么)')


def unsupported(cue, text, question):
    if cue.kind and _UNFOUNDED.search(text) and not re.search(r'还没|没有|没给|没替|要不要|需不需要|要不', text):
        return '对话未确认已替对方办理这件事'
    if cue.kind == 'shortcode' and not question:
        if re.search(r'(?:就是|指的是|意思是|代表|等于|是指|=)', text) or re.match(r'^(?:懂了|明白了|好[的嘞]?[，。]|那就)', text):
            return '孤立的字母含义不明，暂不猜测或确认'
    return ''


def relevance(cue, text, question):
    """A tie-breaker below fact support and above style. Never fabricate alternatives."""
    if not cue.kind:
        return 0, ''
    if len(re.findall(r'[?？]+', text)) > 1:
        return -2, '这条回复连续提问，建议精简'
    if cue.kind == 'nearby':
        if re.search(r'门牌|详细地址|精确位置|定位发|住址', text):
            return -1, ''
        if re.search(r'哪[一区里儿个片边带座]|什么地方|大概位置|大致区域|地标|哪个城市', text):
            return 2, '缺少地点，先确定大致区域'
    if cue.kind == 'shortcode':
        echoed = re.search(r'(?<![a-z])' + re.escape(cue.token) + r'(?![a-z])', text, re.I)
        means = re.search(r'没.{0,3}(?:懂|明白|看出)|什么意|啥意|指什么|什么含义|提示|解释|什么梗|啥梗|啥含义', text)
        if means and echoed:
            return 2, '保留原字母，方便对方确认含义'
        if means:
            return 1, '字母含义不明，先简短确认'
        if re.search('你说的是|这是.{1,10}吗|是不是', text):
            return -1, ''
    if cue.kind == 'social':
        # An opener can appropriately invite a response. A closing generally should not.
        if re.match(r'早|午安|晚上好|嗨|哈喽|你好|hi|hey|hello|gm', cue.token, re.I):
            if re.match(r'^(?:早|午安|晚上好|嗨|哈喽|你好|hi|hey|hello)', text, re.I):
                return 1, '自然回应问候，保留接话空间'
        elif question:
            return -1, ''
        if re.search(r'谢|辛苦|thx|thank', cue.token, re.I):
            if re.search(r'客气|不用谢|不谢|应该的|谢谢|小事|举手之劳|^没事[啊呀啦！!。～~]*$', text):
                return 1, '直接回应对方的感谢'
        elif re.search(r'好[呀啊嘞哒的~～]|收到|嗯|晚安|好梦|再见|拜拜|回聊', text):
            return 1, '直接回应对方的确认或告别'
    if cue.kind == 'suggest':
        if re.search(r'肯定|别.{0,5}了吧|你先|你不是|你得|你必须', text):
            return -1, ''
        if re.match(r'^你.{0,6}(?:平时|一般|经常|有啥|想|喜欢|都)', text) and not re.search('《|比如|不如', text):
            return -1, ''
        if _PROBE.search(text) and not re.search(r'怎么样|《.+》|比如|不如', text):
            return -1, ''
        if _OFFER.search(text) or re.search(r'^[^?？]{2,}(?:怎么样|如何|吧[！!。]?|不错)[？?]?$', text):
            return 2, '给出了可供选择的建议'
        if question:
            return -1, ''
    if cue.kind == 'care':
        if re.search(r'肯定又|一定是|怪你|早就说|谁让你|是不是你|活该', text):
            return -1, ''
        if _SUPPORT.search(text):
            return 2, '先回应对方的感受，给对方留出表达空间'
    return 0, ''
