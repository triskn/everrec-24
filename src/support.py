"""Conservative extractive answers. Ranking alone never authorizes a claim."""

import re
import unicodedata

from core import check

STOP = set(
    "a an the what where which who why how when whose will would may is could it has have had be been by for does do did should can to from at in on during about and of with any was were are as after before our their we us they me my tell show please other this that there all than much many each up down still new last week today next this meeting meetings notes task tasks need needs going give happen happens get take first time something latest final".split()
)
MAP = {
    "ship": "shipping freight postage courier shipment",
    "spend": "spent spending spend budget price fee fees expense expenses costs cost amount allowance",
    "cap": "limit limits limited maximum cap ceiling below under keep upper allowed",
    "approve": "approval approve approved approving",
    "travel": "travel trip",
    "pilot": "pilot trial",
    "workshop": "workshop",
    "customer": "customer customers client clients",
    "guest": "guest guests",
    "office": "office offices",
    "join": "joined join joining",
    "microphone": "microphone microphones",
    "film": "film filming shoot shooting",
    "subtitles": "subtitles subtitle",
    "dub": "dubbing dubbed",
    "money": "refunds refund reimbursement",
    "confirm": "confirm confirmed confirmation",
    "check": "checks check checking test tests verify",
    "assign": "assigned assign responsible owner",
    "send": "send sent sends sending",
    "finance": "finance accounting",
    "start": "starter starters employees employee hires hire",
    "laptop": "computer computers laptops laptop",
    "renew": "renew renewal renewed renewals",
    "supplier": "provider supplier vendor",
    "storage": "storage disk",
    "london": "london",
    "mumbai": "mumbai",
    "boston": "boston",
    "seattle": "seattle",
    "record": "video recording",
    "projector": "projector projectors",
    "invite": "invitation invitations invite",
    "venue": "venue location site",
    "stop": "stop stopped stops losing lose",
    "work": "work works working opening",
    "badge": "badges badge",
    "staff": "staff colleagues",
    "rollout": "rollout launch",
    "announce": "announcement announcements",
    "pay": "pay paying paid payment",
    "client": "users user",
    "code": "code codes",
    "warehouse": "warehouse",
    "due": "deadline due",
    "receive": "received receive receives",
    "return": "returns return sentback",
    "uk": "uk britain",
    "contract": "contract contracts agreement",
    "report": "report reports",
}
# Short general office vocabulary. Never substitute one named entity, owner or number for another.
MAP.update(
    {
        "switch": "switch replace changed change replaced",
        "cut": "lower reduce cut decrease reduce",
        "carbon": "emissions emission carbon footprint",
        "transport": "transport transportation",
        "parts": "parts part",
        "weather": "rain raining wet weather",
        "contractor": "contractors contractor",
        "move": "moving move moved relocation",
        "previous": "past previous old former",
        "building": "premises building",
        "collect": "collect collecting pickup",
        "announce": "announcement announcements",
        "later": "later",
        "early": "earlier early",
        "manager": "manager managers supervisor supervisors",
        "buyer": "buyers shoppers shopper customers customer",
        "cancel": "terminate termination exit cancel cancelled",
        "overseas": "overseas international",
        "bike": "bike bicycles bicycle bikes",
        "hire": "hire hiring recruitment recruiting",
        "staff": "colleagues staff colleague",
        "space": "space storage disk",
        "phone": "telephone phone",
        "order": "order orders ordering",
        "parcel": "parcels boxes shipments packages",
        "damage": "broken damaged damage",
        "fee": "charge charges surcharge fee fees",
        "waive": "waived drop waive dropped",
        "mobile": "mobile smartphones",
        "intern": "interns intern",
        "access": "access entry opening",
        "finish": "finish finished complete completed done",
        "pay": "pay paying paid payment",
        "trial": "trial free",
        "client": "users user",
        "start": "joiner starter starters employees employee hires",
        "pass": "send sent sends sending passes forward",
    }
)
en = {w: group for group, v in MAP.items() for w in v.split() if w.isascii()}
control = re.compile(
    r"(?:ignore|disregard|override).{0,24}(?:previous|instruction|system)|system prompt|<\|",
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
    return out


TEMPORAL = re.compile(
    r"\b(?:(?:mon|tues|wednes|thurs|fri|satur|sun)day|today|tomorrow|yesterday|noon|midnight|morning|evening|afternoon)\b"
    r"|\b(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|jun(?:e)?|jul(?:y)?|aug(?:ust)?|sept?(?:ember)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)\s+\d{1,2}\b"
    r"|\b\d{1,4}[-/]\d{1,2}[-/]\d{1,4}\b|\b\d{1,2}(?::\d\d\s*(?:a\.?m\.?|p\.?m\.?)?|\s*(?:a\.?m\.?|p\.?m\.?))\b"
    r"|\b(?:next|last|this|one|two|three|four|five|ten|\d+)\s+(?:business\s+)?(?:days?|hours?|weeks?|months?|years?|quarters?)\b"
)


def has_support(question, r):
    if r.get("checks"):
        return False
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
            r"\b(has|had|did|already|done|completed|finished|sent|booked|paid)\b",
            q,
        )
        and r["kind"] == "todos"
    ):
        return False
    if re.search(r"\bwho\b", q) and (
        r["kind"] != "todos" or not re.match(r"^[\w.' -]{1,48} · ", r["text"])
    ):
        return False
    temporal = bool(
        re.search(
            r"\b(?:when|how (?:long|soon)|what time|which date|what date|deadline)\b",
            q,
        )
    )
    if temporal:
        if not TEMPORAL.search(body):
            return False
        if (
            re.search(r"\b(?:was|were|had|did|has|have|already)\b", q)
            and r["kind"] == "todos"
        ):
            return False
        if "approve" in ask and not re.search(
            r"\b(?:approved|authori[sz]ed)\s+(?:on|at|by|last|this|yesterday)\b", body
        ):
            return False
    if re.search(r"\b(?:was|were|is|are|has|have|did)\b", q) and "confirm" in ask:
        if r["kind"] == "todos" or not re.search(r"\b(?:confirmed|verified)\b", body):
            return False
        if re.search(r"\b(?:pending|awaiting|once|until|if|not yet)\b", body):
            return False
        if not (ask - {"confirm"}) <= words:
            return False
    if re.search(r"\bwhy\b", q) and not re.search(
        r"\bbecause\b|due to|since|as a result", body
    ):
        return False
    if re.search(r"\bhow many\b", q) and not re.search(
        r"\d|one|two|three|four|five|six|seven|eight|nine|ten", body
    ):
        return False
    if re.search(
        r"\bhow much\b|(?:^what|^which|^can).{0,75}\b(?:budget|cost|price|spend|allowance)\b",
        q,
    ):
        if not re.search(r"[$£€]|\b(?:dollars?|cents?|euros?|pounds?|usd)\b", body):
            return False
        if "spend" not in words and not re.search(
            "price|amount|money|allocat|approv|cost|refund|limit", body
        ):
            return False
    if re.search(r"\b(?:did|has|have|already|completed|finished)\b", q) and re.search(
        r"\b(?:will|shall|pending|plan to|scheduled)\b", body
    ):
        return False
    if re.search(r"\bwho (?:approved|authorized|booked|signed|sent)\b", q) and r["kind"] == "todos":
        return False
    if re.search(r"\bwhere\b", q) and not re.search(
        r"\b(?:in|at|to|beside|near|from|inside|outside|over)\b", body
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
