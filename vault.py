"""Local KDBX 4 storage. All file writes contain encrypted bytes only."""
from dataclasses import dataclass
import io
import hashlib
import sys
import base64
from lxml import etree
import os
from pathlib import Path
import secrets
import string
import tempfile
import uuid

from pykeepass import PyKeePass, create_database
from pykeepass.entry import Entry as KPEntry
from pykeepass.kdbx_parsing.kdbx4 import kdf_uuids

ROOT = "未分类"
FAV = "Favorite"
NOTE_TAG = "Qingyu.SecureNote"
ICON_TAG = "Qingyu.Icon."
RULES = {
    "邮箱": ("邮箱", "email", "mail", "outlook", "163邮", "foxmail"),
    "设备与网络": ("电脑", "路由", "wifi", "wi-fi", "手机锁", "宽带", "设备", "nas", "windows", "开机"),
    "游戏": ("游戏", "网游", "加速器", "steam", "epic", "战网", "原神", "wegame", "任天堂"),
    "影音娱乐": ("爱奇艺", "优酷", "b站", "哔哩", "bilibili", "视频", "音乐", "抖音", "youtube", "netflix", "spotify"),
    "社交通讯": ("微信", "qq", "微博", "小红书", "facebook", "twitter", "telegram", "discord", "instagram"),
    "购物支付": ("银行", "支付", "淘宝", "京东", "拼多多", "美团", "amazon", "paypal"),
    "工作学习": ("学校", "公司", "办公", "教务", "学习", "github", "gitlab", "飞书", "钉钉", "notion"),
    "网络服务": ("谷歌", "google", "百度", "微软", "apple", "icloud", "openai", "网盘", "microsoft"),
}
LIMIT = 64 * 1024 * 1024


def classify(title, custom=()):
    name = title.casefold()
    for category in custom:
        if category not in RULES and category != ROOT and category.casefold() in name:
            return category
    return next((k for k, keys in RULES.items() if any(x in name for x in keys)), ROOT)


@dataclass
class Entry:
    title: str = ""
    account: str = ""
    password: str = ""
    notes: str = ""
    category: str = ROOT
    favorite: bool = False
    uid: str = ""
    updated: str = ""
    url: str = ""
    trash: bool = False
    private: bool = False
    brand: str | bytes = ""

    def identity(self):
        return self.title.casefold(), self.account, self.password, self.notes, self.url, self.private

    def matches(self, query):
        hay = "\n".join((self.title, self.account, "" if self.private else self.notes, self.category, self.url)).casefold()
        return all(word in hay for word in query.casefold().split())


def generate():
    groups = (string.ascii_lowercase, string.ascii_uppercase, string.digits, "!@$%&*-_+=?")
    while True:
        value = "".join(secrets.choice("".join(groups)) for _ in range(20))
        if all(set(value).intersection(g) for g in groups):
            return value


class Changed(Exception):
    pass


def read(path):
    with path.open("rb") as src:
        data = src.read(LIMIT + 1)
    if len(data) > LIMIT:
        raise ValueError
    return data


def write_file(path: Path, data: bytes, previous=None, *, limit=LIMIT):
    if len(data) > limit:
        raise ValueError
    tmp = tempfile.NamedTemporaryFile(dir=path.parent, delete=False, suffix=".tmp")
    try:
        with tmp:
            tmp.write(data)
            tmp.flush()
            os.fsync(tmp.fileno())
        if previous is None:
            if os.name == "nt":
                os.rename(tmp.name, path)  # exclusive on Windows
            else:
                os.link(tmp.name, path)
        else:
            if not path.exists() or read(path) != previous:
                raise Changed
            os.replace(tmp.name, path)
    finally:
        Path(tmp.name).unlink(missing_ok=True)


def valid_password(value):
    return len(value) >= 10 and bool(value.strip())


def groups(kp):
    result = {ROOT: kp.root_group}
    mapping = {kp.root_group.uuid: ROOT}
    recycle = kp.recyclebin_group
    def walk(root, prefix, deleted):
        for g in root.subgroups:
            trash = deleted or (recycle is not None and g.uuid == recycle.uuid)
            name = prefix + (g.name or "无名称")
            while name in result:
                name += " ·"
            if not trash:
                result[name] = g
            mapping[g.uuid] = None if trash else name
            walk(g, name + " / ", trash)
    walk(kp.root_group, "", False)
    return result, mapping


def custom_icons(kp):
    """Keep native KDBX custom icons interoperable with other clients."""
    icons = {}
    for node in kp.tree.findall("Meta/CustomIcons/Icon"):
        key, data = node.findtext("UUID"), node.findtext("Data")
        if key and data and len(data) <= 700_000:
            try:
                png = base64.b64decode(data,validate=True)
            except ValueError:
                continue
            if png.startswith(b"\x89PNG\r\n\x1a\n"):
                icons[key] = png
    return icons


def set_icon(kp, entry, brand, icons):
    ref = entry._element.find("CustomIconUUID")
    if isinstance(brand, bytes):
        if not brand.startswith(b"\x89PNG\r\n\x1a\n") or len(brand)>524288:
            raise ValueError("invalid icon")
        uid = next((k for k,v in icons.items() if v==brand),None)
        if not uid:
            meta = kp.tree.find("Meta")
            table = meta.find("CustomIcons")
            if table is None:
                table = etree.SubElement(meta,"CustomIcons")
            node = etree.SubElement(table,"Icon")
            uid = base64.b64encode(uuid.uuid4().bytes).decode("ascii")
            etree.SubElement(node,"UUID").text = uid
            etree.SubElement(node,"Data").text = base64.b64encode(brand).decode("ascii")
            icons[uid] = brand
        if ref is None:
            ref = etree.SubElement(entry._element,"CustomIconUUID")
        ref.text = uid
    elif ref is not None and (brand or ref.text in icons):
        entry._element.remove(ref)


def sync_secret(password):
    # Sensitive, session-only input to the independent per-version Argon2id KDF.
    return hashlib.sha256(b"QingyuVault/PQ1/session\0" + password.encode("utf-8")).digest() if password else None


class Vault:
    def __init__(self, path, data, kp):
        self.path, self.data, self._key = path, data, kp.transformed_key
        self._sync_secret = sync_secret(kp.password)
        self.session = None
        if sys.platform=="win32" and kp.password:
            from win_session import SessionPassword
            self.session = SessionPassword(kp.password)
        if kp.version[0] != 4:
            raise ValueError("KDBX 4 required")
        self.root_id = str(kp.root_group.uuid)
        table, names = groups(kp)
        self.categories = list(table)
        self.entries = []
        icons = custom_icons(kp)
        for e in kp.entries:
            name = names[e.group.uuid]
            stamp = e.mtime.astimezone().strftime("%Y-%m-%d %H:%M") if e.mtime else ""
            self.entries.append(Entry(e.title or "", e.username or "", e.password or "", e.notes or "",
                                      name or ROOT, FAV in (e.tags or []), str(e.uuid), stamp,
                                      e.url or "", name is None, NOTE_TAG in (e.tags or []),
                                      icons.get(e._element.findtext("CustomIconUUID")) or
                                      next((t[len(ICON_TAG):] for t in e.tags or [] if t.startswith(ICON_TAG)), "")))

    @classmethod
    def new(cls, path, password):
        if not valid_password(password):
            raise ValueError
        kp = create_database(io.BytesIO(), password=password)
        kp.root_group.uuid = uuid.uuid4()
        kp.root_group.name = "青屿"
        kp.root_group.touch(modify=True)
        kp.root_group.ctime = kp.root_group.mtime
        kp.database_name = "青屿密码库"
        params = kp.kdbx.header.value.dynamic_header.kdf_parameters.data.dict
        params["$UUID"].value = kdf_uuids["argon2id"]
        params.I.value = 4
        params.M.value = 64 * 1024 * 1024
        return cls._write(path, kp, password=password)

    @classmethod
    def open(cls, path, password):
        data = read(path)
        return cls(path, data, PyKeePass(io.BytesIO(data), password=password))

    @classmethod
    def _write(cls, path, kp, previous=None, key=None, password=None):
        stream = io.BytesIO()
        kp.save(stream, transformed_key=key)
        data = stream.getvalue()
        verify = PyKeePass(io.BytesIO(data), password=password, transformed_key=key)
        result = cls(path, data, verify)
        write_file(path, data, previous)
        return result

    def end_session(self):
        if self.session:
            self.session.clear()
        self._sync_secret = None

    def rekey(self, old, new):
        if not valid_password(new):
            raise ValueError
        kp = PyKeePass(io.BytesIO(self.data), password=old)
        kp.password = new
        updated = self._write(self.path, kp, self.data, password=new)
        self.end_session()
        return updated

    def change(self, edits=(), add_group=None, rename=None):
        # Work on a fresh in-memory copy so failed saves never modify the open vault.
        kp = PyKeePass(io.BytesIO(self.data), transformed_key=self._key)
        table, names = groups(kp)
        if rename:
            old, new = rename
            if old == ROOT or new in table:
                raise ValueError
            table[old].name = new
            table[old].touch(modify=True)
        existing = {str(e.uuid): e for e in kp.entries}
        icons = custom_icons(kp)
        def category(name):
            if name not in table:
                table[name] = kp.add_group(kp.root_group, name)
            return table[name]
        if add_group:
            category(add_group)
        added = []
        for item in edits:
            if item.uid:
                e = existing[item.uid]
                if item.trash:
                    kp.trash_entry(e)
                    e.touch(modify=True)
                    continue
                if (e.title or "", e.username or "", e.password or "", e.notes or "", e.url or "") != (
                        item.title, item.account, item.password, item.notes, item.url):
                    e.save_history()
                    e.title, e.username, e.password, e.notes, e.url = (
                        item.title, item.account, item.password, item.notes, item.url)
                if names[e.group.uuid] != item.category:
                    kp.move_entry(e, category(item.category))
            else:
                e = KPEntry(title=item.title, username=item.account, password=item.password,
                            notes=item.notes, url=item.url, kp=kp)
                e.uuid = uuid.uuid4()
                category(item.category).append(e)
                added.append((item, str(e.uuid)))
            tags = [t for t in (e.tags or []) if t not in (FAV,NOTE_TAG) and not t.startswith(ICON_TAG)]
            set_icon(kp,e,item.brand,icons)
            if isinstance(item.brand,str) and item.brand:
                tags.append(ICON_TAG + item.brand)
            e.tags = tags + ([FAV] if item.favorite else []) + ([NOTE_TAG] if item.private else [])
            e.touch(modify=True)
        saved = self._write(self.path, kp, self.data, key=self._key)
        saved._sync_secret = self._sync_secret
        saved.session = self.session
        for item, uid in added:
            item.uid = uid
        return saved

