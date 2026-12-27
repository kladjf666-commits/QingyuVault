"""Conservative Notepad import. Every nonblank line belongs to a visible draft."""
from dataclasses import dataclass
import re
from vault import Entry, classify, ROOT


@dataclass
class Line:
    number: int
    raw: str
    name: str
    kind: str
    value: str


@dataclass
class Draft:
    lines: list[Line]
    entry: Entry
    reason: str = ""
    skip: bool = False


def decode(data):
    if data.startswith((b"\xff\xfe", b"\xfe\xff")):
        return data.decode("utf-16")
    if b"\x00" in data:
        return data.decode("utf-16-le")
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError:
        return data.decode("gb18030")


ACCOUNT = r"登录账号|登录帐号|账号|帐号|账户|帐户|用户名|邮箱地址|邮箱|手机号|username|account|user|login|email"
SECRET = r"登录密码|登陆密码|密码|口令|密碼|password|passwd|pwd|pass"
CARD = r"卡号|卡密|激活码|序列号|密钥|兑换码|验证码|PIN"
FIELD = re.compile(rf"(.*?)(?:({ACCOUNT})|({SECRET})|({CARD}))\s*$", re.I)
SEP = re.compile(r"[:：=]")
VARIANT = re.compile(r"主|副|备用|小号|大号|国区|港区|日区|美区|台区|欧区|韩区|英区|区服\d+|\d+", re.I)


def line_info(n, raw):
    parts = SEP.split(raw, maxsplit=1)
    if len(parts) == 1:
        match = re.fullmatch(rf"(.*?(?:{ACCOUNT}|{SECRET}|{CARD}))[\t ]+(.+)", raw, re.I)
        if not match:
            return Line(n, raw, "", "unknown", raw)
        parts = match.groups()
    label, value = parts[0].strip(), parts[1].lstrip(" \t　")
    field = FIELD.fullmatch(label)
    if field is None or not value:
        return Line(n, raw, "", "unknown", raw)
    name = field[1].strip(" \t_-")
    kind = "account" if field[2] else "password" if field[3] else "card"
    if kind == "card":
        name = label
    return Line(n, raw, name, kind, value)


def compatible(a, b):
    if {a.kind, b.kind} != {"account", "password"}:
        return False
    x, y = sorted((re.sub(r"\s", "", v.name).casefold() for v in (a, b)), key=len)
    return not x or x == y or (y.startswith(x) and VARIANT.fullmatch(y[len(x):]) is not None)


def draft(lines, custom=()):
    a = next((x for x in lines if x.kind == "account"), None)
    p = next((x for x in lines if x.kind in ("password", "card")), None)
    name = max((x.name for x in lines), key=len)
    entry = Entry(name, a.value if a else "", p.value if p else "", category=classify(name, custom))
    if a and p:
        reason = "" if name else "请补充平台名称"
    elif p:
        reason = "请确认卡号或密钥的归属" if p.kind == "card" else "只有密码，可单独保存或合并"
    elif a:
        reason = "只有账号，可补充密码或合并"
    else:
        reason = "未识别格式，请分配原文并填写名称"
    return Draft(lines, entry, reason)


HEADER = re.compile(r"(?:备用(?:验证)?码|备份(?:验证)?码|恢复(?:代)?码|应急码|救援码|(?:backup|recovery)\s+codes?)", re.I)
CODE = re.compile(r"(?:[-*•]\s*|\d{1,2}\s*[.、)）]\s*)?[a-zA-Z0-9][a-zA-Z0-9 \t-]{4,78}[a-zA-Z0-9]")


def as_note(lines, custom=(), title=""):
    lines = sorted(lines, key=lambda line: line.number)
    name = title or f"私密笔记 · 第 {lines[0].number} 行"
    body = "\n".join(line.raw for line in lines)
    return Draft(lines, Entry(name, notes=body, category=classify(name, custom), private=True),
                 f"私密笔记 · {len(lines)} 行，请核对内容")


def group_codes(drafts, custom):
    result = []
    i = 0
    while i < len(drafts):
        current = drafts[i]
        i += 1
        first = current.lines[0]
        match = HEADER.search(first.raw) if first.kind=="unknown" else None
        if not match:
            result.append(current)
            continue
        lines = [first]
        while i < len(drafts):
            line = drafts[i].lines[0]
            raw = line.raw.strip()
            if (line.kind!="unknown" or line.number!=lines[-1].number+1 or not CODE.fullmatch(raw)
                    or not any(c.isdigit() for c in raw) or HEADER.search(raw)):
                break
            lines.append(line)
            i += 1
        # Never put arbitrary header text, identifiers or codes in the visible title.
        prefix = first.raw[:match.start()].strip().casefold()
        provider = next((s for s in ("谷歌","Google","GitHub","微软","Microsoft","Apple","苹果")
                         if prefix.startswith(s.casefold())), "")
        result.append(as_note(lines, custom, provider + match.group()))
    return result


def parse(text, custom=()):
    result = []
    pending = None
    for n, raw in enumerate(text.splitlines(), 1):
        current = line_info(n, raw) if raw.strip() else None
        if pending:
            if current and compatible(pending, current):
                result.append(draft([pending, current], custom))
                pending = None
                continue
            result.append(draft([pending], custom))
        pending = current
    if pending:
        result.append(draft([pending], custom))
    return group_codes(result, custom)


def combine(first, second):
    a, b = first.entry, second.entry
    if (a.password and b.password and a.password != b.password) or (
            a.account and b.account and a.account != b.account):
        raise ValueError
    name = a.title or b.title
    e = Entry(name, a.account or b.account, a.password or b.password,
              "\n".join(filter(None, (a.notes, b.notes))),
              a.category if a.category != ROOT else b.category)
    return Draft(first.lines + second.lines, e, "请核对合并后的内容")

