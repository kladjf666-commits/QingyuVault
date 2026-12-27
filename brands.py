"""Offline matching and an explicit, per-entry opt-in for online artwork."""
import base64
from functools import lru_cache
import json
from pathlib import Path
import re
import unicodedata
from urllib.parse import urlsplit

from PySide6.QtCore import Qt, QRectF, QRect, QSize
from PySide6.QtGui import QPixmap, QPainter, QColor, QPen, QIcon, QPainterPath
from PySide6.QtWidgets import (QDialog, QListWidget, QListWidgetItem, QListView,
                               QAbstractItemView, QStyledItemDelegate, QStyle, QLineEdit)
from design import icon, ICONS, layout, label, field, button, MUTED, INK
from vault import classify
from icon_search import IconSearch

BRANDS = json.loads(Path(__file__).with_name("brands.json").read_text(encoding="utf-8"))
HOSTS = {host: key for key, (_, domains, *_) in BRANDS.items() for host in domains}
TYPES = {
    "邮箱": ("mail","#e5eefc","#3566aa"),
    "设备与网络": ("device","#dedff8","#5656ab"),
    "游戏": ("game","#eee6fc","#7045ad"),
    "影音娱乐": ("play","#fae6ec","#bc4568"),
    "社交通讯": ("chat","#dcf3e5","#208255"),
    "购物支付": ("bag","#fcebd6","#ac6326"),
    "工作学习": ("work","#dfeafa","#35639c"),
    "网络服务": ("globe","#dcf1f4","#237688"),
    "私密笔记": ("file","#eee6fc","#7045ad"),
    "其他": ("key","#e0f1eb","#117764"),
}
ICONS.update({
    "mail":"M3 5h18v14H3z M3 6l9 7 9-7",
    "device":"M3 4h18v13H3z M8 21h8 M12 17v4",
    "game":"M8 6h8q3 0 4 5l1 6q-1 4-5-1H8q-4 5-5 1l1-6q1-5 4-5 M7 11h4 M9 9v4 M15 12h.1 M17 10h.1",
    "play":"M21 12a9 9 0 1 1-18 0 9 9 0 1 1 18 0 M10 8l6 4-6 4z",
    "chat":"M5 18a9 8 0 1 1 5 2l-6 1z M8 10h8 M8 14h5",
    "bag":"M5 7h14l2 14H3z M9 10V6a3 3 0 0 1 6 0v4",
    "work":"M3 7h18v13H3z M8 7V4h8v3 M3 12h18 M12 12v3",
    "globe":"M21 12a9 9 0 1 1-18 0 9 9 0 1 1 18 0 M3 12h18 M12 3q-8 9 0 18 8-9 0-18",
})


def normalize(s):
    return unicodedata.normalize("NFKC",s).casefold().strip()


def rules():
    aliases = {}
    for key,(names,*_) in BRANDS.items():
        for name in names:
            name = normalize(name)
            aliases[name] = key
    matches = []
    for name in sorted(aliases,key=len,reverse=True):
        if len(name)==1:
            continue
        a = r"(?<![a-z0-9])" if name[0].isascii() else ""
        b = r"(?![a-z0-9])" if name[-1].isascii() else ""
        matches.append((re.compile(a + re.escape(name).replace(r"\ ",r"[\s_-]*") + b),aliases[name]))
    return aliases,matches


EXACT, RULES = rules()


def match(title, url=""):
    if url.strip():
        try:
            raw = url.strip()
            host = urlsplit(raw if "://" in raw or raw.startswith("//") else "//"+raw).hostname
        except ValueError:
            return ""
        if host:
            host = host.lower().rstrip(".")
            while "." in host:
                if host in HOSTS:
                    return HOSTS[host]
                host = host.split(".",1)[1]
        return ""
    name = normalize(title)
    if name in EXACT:
        return EXACT[name]
    return next((k for rx,k in RULES if rx.search(name)), "")


def key_for(entry):
    if isinstance(entry.brand,bytes) or entry.brand in BRANDS:
        return entry.brand
    brand = match(entry.title, entry.url)
    if brand:
        return brand
    if entry.private:
        return "私密笔记"
    category = entry.category if entry.category in TYPES else classify(entry.title)
    return category if category in TYPES else "其他"


def tile(key):
    # Do not retain database artwork in the global built-in icon cache.
    return render_tile(key) if isinstance(key,bytes) else builtin_tile(key)


@lru_cache(maxsize=180)
def builtin_tile(key):
    return render_tile(key)


def render_tile(key):
    """Render at high resolution for the list, picker, and details pane."""
    image = QPixmap(120,120)
    image.fill(Qt.transparent)
    p = QPainter(image)
    p.setRenderHint(QPainter.Antialiasing)
    p.setRenderHint(QPainter.SmoothPixmapTransform)
    try:
        custom = isinstance(key,bytes)
        if custom or key in BRANDS:
            logo = QPixmap()
            data = key if custom else base64.b64decode(BRANDS[key][2])
            if (0<int.from_bytes(data[16:20],"big")<=1024 and 0<int.from_bytes(data[20:24],"big")<=1024
                    and logo.loadFromData(data,"PNG")):
                p.setPen(QPen(QColor("#dfebe7"),2))
                p.setBrush(QColor("#ffffff"))
                p.drawRoundedRect(QRectF(1,1,118,118),31,31)
                app_icon = custom or len(BRANDS[key]) > 3
                limit = 94 if app_icon else 82
                size = logo.size().scaled(limit,limit,Qt.KeepAspectRatio)
                dest = QRect((120-size.width())//2,(120-size.height())//2,size.width(),size.height())
                if app_icon:
                    clip = QPainterPath()
                    clip.addRoundedRect(QRectF(dest),21,21)
                    p.setClipPath(clip)
                p.drawPixmap(dest,logo)
                return image
        symbol,bg,fg = TYPES.get(key,TYPES["其他"])
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(bg))
        p.drawRoundedRect(QRectF(0,0,120,120),31,31)
        icon(symbol,fg).paint(p,QRect(27,27,66,66))
    finally:
        p.end()
    return image


class BrandDelegate(QStyledItemDelegate):
    def paint(self, p, option, index):
        p.save()
        r = option.rect.adjusted(2,2,-2,-2)
        p.setRenderHint(QPainter.Antialiasing)
        if option.state & (QStyle.State_Selected | QStyle.State_MouseOver):
            p.setPen(Qt.NoPen)
            p.setBrush(QColor("#dff1eb"))
            p.drawRoundedRect(r,9,9)
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        p.drawPixmap(QRect(r.center().x()-20,r.top()+6,40,40), tile(index.data(Qt.UserRole)))
        font = p.font()
        font.setPixelSize(12)
        p.setFont(font)
        p.setPen(QColor(INK))
        name = p.fontMetrics().elidedText(index.data(),Qt.ElideRight,r.width()-2)
        p.drawText(QRect(r.left(),r.top()+49,r.width(),20),Qt.AlignCenter,name)
        p.restore()


class Picker(QDialog):
    def __init__(self, parent, current, automatic, proposed=("",0)):
        super().__init__(parent)
        self.setWindowTitle("选择图标")
        self.resize(616,532)
        self.choice = current
        self.suggestion = (BRANDS[automatic][0][0],0) if automatic in BRANDS else proposed
        box = layout(self,margin=20,gap=10)
        row = layout(horizontal=True)
        row.addWidget(label("选择图标",20,INK,True))
        row.addStretch()
        row.addWidget(button("联网搜索","globe",self.online,"outline","仅在确认搜索后联网"))
        auto = button("自动匹配",callback=lambda:self.choose(""),mode="outline")
        auto.setIcon(QIcon(tile(automatic)))
        row.addWidget(auto)
        box.addLayout(row)
        self.search = field("搜索平台名称、别名或域名")
        self.search.addAction(icon("search",MUTED),QLineEdit.LeadingPosition)
        box.addWidget(self.search)
        self.grid = QListWidget()
        self.grid.setViewMode(QListView.IconMode)
        self.grid.setMovement(QListView.Static)
        self.grid.setResizeMode(QListView.Adjust)
        self.grid.setUniformItemSizes(True)
        self.grid.setGridSize(QSize(92,80))
        self.grid.setMouseTracking(True)
        self.grid.setItemDelegate(BrandDelegate(self.grid))
        self.grid.setVerticalScrollMode(QAbstractItemView.ScrollPerPixel)
        self.grid.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        box.addWidget(self.grid,1)
        self.summary = label("",12,MUTED)
        box.addWidget(self.summary)
        self.grid.itemClicked.connect(lambda item:self.choose(item.data(Qt.UserRole)))
        self.grid.itemActivated.connect(lambda item:self.choose(item.data(Qt.UserRole)))
        self.search.textChanged.connect(self.populate)
        self.populate("")

    def online(self):
        dialog = IconSearch(self,*self.suggestion,uid=getattr(self.parent(),"source_uid",""))
        if dialog.exec() and dialog.result_png:
            self.choose(dialog.result_png)
        dialog.deleteLater()

    def populate(self, text):
        self.grid.clear()
        query = normalize(text)
        for key,(names,domains,*_) in BRANDS.items():
            if query not in normalize(" ".join([*names,*domains])):
                continue
            item = QListWidgetItem(names[0])
            item.setSizeHint(QSize(92,80))
            item.setData(Qt.UserRole,key)
            self.grid.addItem(item)
            if key==self.choice:
                self.grid.setCurrentItem(item)
        self.summary.setText(f"本地图库 · {self.grid.count()} 个图标    点击选择，保存条目后生效" if self.grid.count() else "未找到匹配的图标，请换个关键词。")

    def choose(self, key):
        self.choice = key
        self.accept()

