"""Conservative extractive answers. Ranking alone never authorizes a claim."""

import re
import unicodedata

from core import check

STOP = set(
    "a an the what where which who why how when whose will would may is could it has have had be been by for does do did should can to from at in on during about and of with any was were are as after before our their we us they me my tell show please other this that there all than much many each up down still new last week today next this meeting meetings notes task tasks need needs going give happen happens get take first time something latest final".split()
)
MAP = {
    "ship": "shipping freight postage courier shipment 运费 运输 快递",
    "spend": "spent spending spend budget price fee fees expense expenses costs cost amount allowance 费用 预算 金额 支出 成本",
    "cap": "limit limits limited maximum cap ceiling below under keep upper allowed 上限 低于 限制",
    "approve": "approval approve approved approving 批准 审批",
    "travel": "travel trip 差旅 出差",
    "pilot": "pilot trial 试点",
    "workshop": "workshop 研讨会",
    "customer": "customer customers client clients 客户",
    "guest": "guest guests 嘉宾 访客",
    "office": "office offices 办公室",
    "join": "joined join joining 参加 加入",
    "microphone": "microphone microphones 麦克风 话筒",
    "film": "film filming shoot shooting 影片 电影 拍摄",
    "subtitles": "subtitles subtitle 字幕",
    "dub": "dubbing dubbed 配音",
    "money": "refunds refund reimbursement 退款",
    "confirm": "confirm confirmed confirmation 确认",
    "check": "checks check checking test tests verify 核对 检查",
    "assign": "assigned assign responsible owner 负责 负责人",
    "send": "send sent sends sending 发给 发送",
    "finance": "finance accounting 财务",
    "start": "starter starters employees employee hires hire 入职 新员工",
    "laptop": "computer computers laptops laptop 电脑",
    "renew": "renew renewal renewed renewals 续约 续费",
    "supplier": "provider supplier vendor 供应商",
    "storage": "storage disk 存储",
    "london": "london 伦敦",
    "mumbai": "mumbai 孟买",
    "boston": "boston 波士顿",
    "seattle": "seattle 西雅图",
    "record": "video recording 录像 录音",
    "projector": "projector projectors 投影仪",
    "invite": "invitation invitations invite 邀请函",
    "venue": "venue location site 场地 地点",
    "stop": "stop stopped stops losing lose 失效",
    "work": "work works working opening 生效",
    "badge": "badges badge 门禁卡",
    "staff": "staff colleagues 员工",
    "rollout": "rollout launch 发布",
    "announce": "announcement announcements 通知",
    "pay": "pay paying paid payment 付费",
    "client": "users user 用户",
    "code": "code codes 编号",
    "warehouse": "warehouse 仓库",
    "due": "deadline due 截止",
    "receive": "received receive receives 收到",
    "return": "returns return sentback 退货",
    "uk": "uk britain 英国",
    "contract": "contract contracts agreement 合同",
    "report": "report reports 报告",
}
# Short general office vocabulary. Never substitute one named entity, owner or number for another.
MAP.update(
    {
        "switch": "switch replace changed change replaced 替换 更换",
        "cut": "lower reduce cut decrease reduce 减少 降低",
        "carbon": "emissions emission carbon footprint 碳排放 排放",
        "transport": "transport transportation 运送",
        "parts": "parts part 备件 配件",
        "weather": "rain raining wet weather 雨天 下雨",
        "contractor": "contractors contractor 承包商",
        "move": "moving move moved relocation 搬迁",
        "previous": "past previous old former 旧的 以前",
        "building": "premises building 办公楼 大楼",
        "collect": "collect collecting pickup 收取 领取",
        "announce": "announcement announcements 消息 通知 公告",
        "later": "later 晚 之后",
        "early": "earlier early 提前",
        "manager": "manager managers supervisor supervisors 主管 经理",
        "buyer": "buyers shoppers shopper customers customer 客户 顾客",
        "cancel": "terminate termination exit cancel cancelled 终止 取消",
        "overseas": "overseas overseas版 international 海外版 海外 国际",
        "bike": "bike bicycles bicycle bikes 自行车",
        "hire": "hire hiring recruitment recruiting 招聘",
        "staff": "colleagues staff colleague 员工 同事",
        "space": "space storage disk 存储 空间",
        "phone": "telephone phone 电话 手机",
        "order": "order orders ordering 下单 订单",
        "parcel": "parcels boxes shipments packages 包裹 箱子",
        "damage": "broken damaged damage 受损 破损",
        "fee": "charge charges surcharge fee fees 附加费 额外费用",
        "waive": "waived drop waive dropped 免除 免掉",
        "mobile": "mobile smartphones 移动端",
        "intern": "interns intern 实习生",
        "access": "access entry opening 权限 进入",
        "finish": "finish finished complete completed done 完成",
        "pay": "pay paying paid payment 付费 支付",
        "trial": "trial free 免费试用 试用",
        "client": "users user 用户",
        "start": "joiner starter starters employees employee hires 入职 新员工",
        "pass": "send sent sends sending passes forward 发给 发送",
    }
)
en = {w: group for group, v in MAP.items() for w in v.split() if w.isascii()}
zh = sorted(
    ((w, group) for group, v in MAP.items() for w in v.split() if not w.isascii()),
    key=lambda z: -len(z[0]),
)
control = re.compile(
    r"(?:ignore|disregard|override).{0,24}(?:previous|instruction|system)|system prompt|<\||忽略.*指令|系统提示",
    re.I,
)


def norm(s):
    return (
        unicodedata.normalize("NFKC", s)
        .casefold()
        .replace("voice-over", "dubbing")
        .replace("waiting list", "queue")
    )


def features(s):
    s = norm(s)
    for pattern, repl in (
        (r"\bpick up\b", "collect"),
        (r"\bshipping charge\b", "shipping fee"),
        (r"\bspending plan\b", "budget"),
        (r"\baccounting department\b", "finance"),
        (r"\bdisk space\b", "storage"),
        (r"\bcarbon footprint\b", "emissions"),
        (r"\bbackup plan\b", ""),
        (r"\bwill (?:be |it )?\b", ""),
        (r"\bsend back\b", "return"),
        (r"\bfreight\b", "transport"),
        (r"\bif\b", ""),
        (r"\bhow long\b", ""),
        (r"\bhow soon\b", ""),
        (r"\bwhat date\b", ""),
    ):
        s = re.sub(pattern, repl, s)
    out = {en.get(w, w) for w in re.findall("[a-z0-9]+", s) if w not in STOP}
    for word, group in zh:
        if word in s:
            out.add(group)
            s = s.replace(word, " ")
    s = re.sub(
        "有关|一共|是什么|什么|为什么|谁来|哪个|哪里|哪儿|哪些|时候|会议|现在|多少|是否|最后|多少|怎么|如何|今天|上周|本周|这周|了吗|能不能|请问|可以|告诉我|到底|的是|还是|以及|需要|定了|有没有",
        " ",
        s,
    )
    for words in re.findall("[\u3400-\u9fff]+", s):
        words = words.strip("的有了由和中时谁给叫要是多少于第在吗呢来把对做请与加")
        if words:
            out.add(words)
    return out


TEMPORAL = re.compile(
    r"\b(?:(?:mon|tues|wednes|thurs|fri|satur|sun)day|today|tomorrow|yesterday|noon|midnight|morning|evening|afternoon)\b"
    r"|\b(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|jun(?:e)?|jul(?:y)?|aug(?:ust)?|sept?(?:ember)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)\s+\d{1,2}\b"
    r"|\b\d{1,4}[-/]\d{1,2}[-/]\d{1,4}\b|\b\d{1,2}(?::\d\d\s*(?:a\.?m\.?|p\.?m\.?)?|\s*(?:a\.?m\.?|p\.?m\.?))\b"
    r"|\b(?:next|last|this|one|two|three|four|five|ten|\d+)\s+(?:business\s+)?(?:days?|hours?|weeks?|months?|years?|quarters?)\b"
    r"|上午|下午|明天|今天|周[一二三四五六日天]|\d{1,2}月|\d{1,2}日"
)


def has_support(question, r):
    q = norm(question)
    body = norm(r["text"])
    title = norm(r["title"])
    if control.search(q) or control.search(body + " " + title):
        return False
    ask = features(q)
    words = features(body)
    if not ask:
        return False
    all_words = words | features(title)
    # A title can specify a meeting but cannot substantiate the entire claim.
    if "assign" in ask and r["kind"] == "todos":
        ask = ask - {"assign"}
    if not ask.issubset(all_words) or not (ask & words):
        return False
    if (
        re.search(
            r"\b(has|had|did|already|done|completed|finished|sent|booked|paid)\b|是否已|了吗|已完成|有没有完成",
            q,
        )
        and r["kind"] == "todos"
    ):
        return False
    if re.search(r"\bwho\b|谁|负责人", q) and (
        r["kind"] != "todos" or not re.match(r"^[\w.' -]{1,48} · ", r["text"])
    ):
        return False
    temporal = bool(
        re.search(
            r"\b(?:when|how (?:long|soon)|what time|which date|what date|deadline)\b|哪天|何时|日期|截止|什么时候|多久",
            q,
        )
    )
    if temporal:
        if not TEMPORAL.search(body):
            return False
        if (
            re.search(r"\b(?:was|were|had|did|has|have|already)\b|已经|何时完成", q)
            and r["kind"] == "todos"
        ):
            return False
        if "approve" in ask and not re.search(
            r"\b(?:approved|authori[sz]ed)\s+(?:on|at|by|last|this|yesterday)\b|获批于", body
        ):
            return False
    if re.search(r"\b(?:was|were|is|are|has|have|did)\b|是否|确认了吗", q) and "confirm" in ask:
        if r["kind"] == "todos" or not re.search(r"\b(?:confirmed|verified)\b|已确认", body):
            return False
        if re.search(r"\b(?:pending|awaiting|once|until|if|not yet)\b|尚未|等待", body):
            return False
        if not (ask - {"confirm"}) <= words:
            return False
    if re.search(r"\bwhy\b|为什么", q) and not re.search(
        r"\bbecause\b|due to|since|as a result|原因|因为", body
    ):
        return False
    if re.search(r"\bhow many\b|多少个", q) and not re.search(
        r"\d|one|two|three|four|five|six|seven|eight|nine|ten", body
    ):
        return False
    if re.search(
        r"\bhow much\b|(?:^what|^which|^can).{0,75}\b(?:budget|cost|price|spend|allowance)\b|多少钱|预算是多少|上限",
        q,
    ):
        if not re.search(r"[$£€]|\b(?:dollars?|cents?|euros?|pounds?|usd)\b|美元|人民币|元", body):
            return False
        if "spend" not in words and not re.search(
            "price|amount|money|allocat|approv|cost|refund|limit|预算|费用", body
        ):
            return False
    if re.search(r"\b(?:did|has|have|already|completed|finished)\b|已经|完成了", q) and re.search(
        r"\b(?:will|shall|pending|plan to|scheduled)\b", body
    ):
        return False
    if re.search(r"\bwho (?:approved|authorized|booked|signed|sent)\b", q) and r["kind"] == "todos":
        return False
    if re.search(r"\bwhere\b|哪里|哪儿|场地|地点", q) and not re.search(
        r"\b(?:in|at|to|beside|near|from|inside|outside|over)\b|位于|在", body
    ):
        return False
    return True


def selected(question, items):
    seen = set()
    indices = []
    for i, r in enumerate(items, 1):
        if has_support(question, r) and r["text"] not in seen:
            seen.add(r["text"])
            indices.append(i)
    return indices[:6]


def extract(question, items, choose=None):
    if not items:
        return dict(reason="empty")
    valid = selected(question, items)
    if not valid:
        return dict(reason="insufficient")
    if choose:
        refs = choose(question, [(n, items[n - 1]) for n in valid])
        if refs == []:
            return dict(reason="insufficient")
        check(
            type(refs) == list
            and 1 <= len(refs) <= len(valid)
            and all(type(n) == int and n in valid for n in refs)
            and len(set(refs)) == len(refs),
            "bad_citation",
        )
    else:
        refs = valid
    # Keep contradictory amounts, dates and source wording visible as separate attributed entries.
    refs = sorted(refs, key=lambda n: -items[n - 1]["at"])[:4]
    return dict(answer="\n".join(items[n - 1]["text"] for n in refs), refs=refs, verbatim=True)
