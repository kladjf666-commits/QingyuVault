from functools import lru_cache
import re
import sys
from PySide6.QtWidgets import (QWidget, QLabel, QLineEdit, QPushButton, QHBoxLayout, QComboBox,
                               QVBoxLayout, QSizePolicy, QFrame)
from PySide6.QtCore import Qt, QSize, QRectF, QPointF
from PySide6.QtGui import (QIcon, QPixmap, QPainter, QColor, QPainterPath, QPolygonF,
                           QLinearGradient, QBrush, QPen)
from PySide6.QtSvg import QSvgRenderer

TEAL = "#08796b"
INK = "#153934"
MUTED = "#627d78"
THEMES = ("密码转盘", "字节矩阵", "指纹纹理")
ACCENTS = (TEAL, "#5846c5", "#215bc7")
_theme = 0


@lru_cache(maxsize=512)
def _tint(color, theme):
    if theme==0 or not color.startswith("#"):
        return color
    if color==TEAL:
        return ACCENTS[theme]
    c = QColor(color)
    h,s,l,a = c.getHsl()
    if not 135<=h<=192:
        return color
    return QColor.fromHsl(248 if theme==1 else 218,min(225,s),min(249,l+14 if l<92 else l),a).name()


def tone(color):
    return _tint(color,_theme)


def set_theme(index):
    global _theme
    _theme = index
    sheet=STYLE.replace("Microsoft YaHei UI","PingFang SC") if sys.platform=="darwin" else STYLE
    return re.sub(r"#[0-9a-f]{6}", lambda m:tone(m.group()), sheet)


ICONS = {
    "lock": "M5 10h14v11H5z M8 10V7a4 4 0 0 1 8 0v3 M12 14v3",
    "unlock": "M5 10h14v11H5z M8 10V7a4 4 0 0 1 8 0 M12 14v3",
    "key": "M14 13a6 6 0 1 0-3-3L3 18v3h4v-3h3v-2z M16 7h.2",
    "grid": "M4 4h6v6H4z M14 4h6v6h-6z M4 14h6v6H4z M14 14h6v6h-6z",
    "star": "M12 2l3.1 6.4 7 .9-5.1 5 1.3 7L12 18l-6.3 3.3 1.3-7-5.1-5 7-.9z",
    "folder": "M3 6a2 2 0 0 1 2-2h5l2 3h7a2 2 0 0 1 2 2v9a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z M3 10h18",
    "plus": "M5 12h14 M12 5v14",
    "minus": "M5 12h14",
    "check": "M4 12l5 5L20 6",
    "close": "M6 6l12 12 M6 18L18 6",
    "import": "M4 15v5h16v-5 M12 3v12 M7 10l5 5 5-5",
    "export": "M4 15v5h16v-5 M12 15V3 M7 8l5-5 5 5",
    "copy": "M9 9h12v12H9z M5 15H3V3h12v2",
    "eye": "M2 12Q12-3 22 12Q12 27 2 12 M15 12a3 3 0 1 1-6 0 3 3 0 0 1 6 0",
    "hide": "M3 3l18 18 M4 9l-2 3q5 8 13 6 M9 6q7-3 13 6l-2 3",
    "search": "M17 10a7 7 0 1 1-14 0 7 7 0 1 1 14 0 M15 15l6 6",
    "trash": "M3 6h18 M6 6l1 15h10l1-15 M9 6V3h6v3 M10 10v7 M14 10v7",
    "edit": "M4 16L17 3l4 4L8 20l-5 1z M14 6l4 4 M13 21h8",
    "settings": "M3 6h4 M11 6h10 M3 18h10 M17 18h4 M9 8a2 2 0 1 1 0-4 2 2 0 1 1 0 4 M15 20a2 2 0 1 1 0-4 2 2 0 1 1 0 4",
    "refresh": "M20 10a8 8 0 1 0-1 7 M15 10h5V5",
    "arrow": "M4 12h16 M14 6l6 6-6 6",
    "shield": "M12 2l8 3v7q0 6-8 10-8-4-8-10V5z M9 12l2 2 4-4",
    "file": "M5 3h9l5 5v13H5z M14 3v6h5 M9 13h6 M9 17h5",
    "user": "M16 8a4 4 0 1 1-8 0 4 4 0 1 1 8 0 M4 21v-2a8 6 0 1 1 16 0v2",
    "clock": "M21 12a9 9 0 1 1-18 0 9 9 0 1 1 18 0 M12 7v5l3 2"
}


def icon(name, color=TEAL, filled=False):
    return _icon(name, tone(color) if color in (TEAL,INK,MUTED) else color, filled)


@lru_cache(maxsize=180)
def _icon(name, color, filled):
    body = f'<path fill="{color if filled else "none"}" stroke="{color}" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" d="{ICONS.get(name, "")}"/>'
    if name == "logo":
        body = (f'<rect width="24" height="24" rx="7" fill="{color}"/>'
                '<path d="M5 6.4L12 3.7l7 2.7v5.1c0 4.2-3.2 7.1-7 9-3.8-1.9-7-4.8-7-9z" fill="#fff"/>'
                f'<path d="M10.85 12.3a2.4 2.4 0 1 1 2.3 0l.55 3.5h-3.4z" fill="{color}"/>')
    svg = f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24">{body}</svg>'
    image = QPixmap(96, 96)
    image.fill(Qt.transparent)
    painter = QPainter(image)
    QSvgRenderer(svg.encode()).render(painter)
    painter.end()
    return QIcon(image)


def layout(parent=None, horizontal=False, margin=0, gap=10):
    box = (QHBoxLayout if horizontal else QVBoxLayout)(parent)
    box.setContentsMargins(*((margin,)*4 if isinstance(margin, int) else margin))
    box.setSpacing(gap)
    return box


def panel(name=""):
    w = QFrame()
    w.setObjectName(name)
    return w


def label(text, size=14, color=INK, bold=False, wrap=False):
    w = QLabel(text)
    w.setTextFormat(Qt.PlainText)
    w.setStyleSheet(f"font-size:{size}px;color:{tone(color)};font-weight:{'bold' if bold else 'normal'};background:transparent;")
    w.setWordWrap(wrap)
    w.setMinimumWidth(0)
    w.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Preferred)
    return w


def button(text="", symbol="", callback=None, mode="flat", tip="", color=None):
    w = QPushButton(text)
    w.setObjectName(mode)
    w.setCursor(Qt.PointingHandCursor)
    w.setAutoDefault(False)
    if symbol:
        w.setIcon(icon(symbol, color or ("white" if mode == "primary" else "#ba4942" if mode == "danger" else TEAL)))
        w.setIconSize(QSize(18, 18))
    if callback is not None:
        w.clicked.connect(lambda checked=False: callback())
    if not text:
        w.setFixedSize(34, 34)
    if tip:
        w.setToolTip(tip)
        w.setAccessibleName(tip)
    return w


def brand(dark=False):
    row = layout(horizontal=True, gap=10)
    mark = QLabel()
    mark.setPixmap(icon("logo","#15183f" if _theme==0 else TEAL).pixmap(36,36))
    row.addWidget(mark)
    row.addWidget(label("青屿", 22, "#f4fffa" if dark else "#15183f" if _theme==0 else INK, True))
    row.addStretch()
    return row


class ComboBox(QComboBox):
    """Use one flat field with a single, theme-aware chevron."""
    def __init__(self,parent=None):
        super().__init__(parent)
        self.setCursor(Qt.PointingHandCursor)
        self.setFocusPolicy(Qt.StrongFocus)

    def wheelEvent(self,event):
        if not self.view().isVisible():
            event.ignore()
            return
        super().wheelEvent(event)

    def paintEvent(self,event):
        super().paintEvent(event)
        if not self.isEnabled():
            return
        p=QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        pen=QPen(QColor(tone(TEAL if self.hasFocus() or self.underMouse() else MUTED)),1.7)
        pen.setCapStyle(Qt.RoundCap)
        pen.setJoinStyle(Qt.RoundJoin)
        p.setPen(pen)
        x,y=self.width()-19,self.height()/2
        path=QPainterPath(QPointF(x-4,y-1.75))
        path.lineTo(x,y+2)
        path.lineTo(x+4,y-1.75)
        p.drawPath(path)
        p.end()


def field(hint="", secret=False):
    w = QLineEdit()
    w.setPlaceholderText(hint)
    if secret:
        w.setEchoMode(QLineEdit.Password)
        action = w.addAction(icon("eye", MUTED), QLineEdit.TrailingPosition)
        action.setToolTip("显示或隐藏密码")
        def toggle():
            show = w.echoMode() == QLineEdit.Password
            w.setEchoMode(QLineEdit.Normal if show else QLineEdit.Password)
            action.setIcon(icon("hide" if show else "eye", MUTED))
        action.triggered.connect(toggle)
    return w


STYLE = """
* {font-family:"Microsoft YaHei UI";font-size:14px;color:#193d38;}
QMainWindow,QDialog,QWidget#white,QFrame#white {background:white;}
QFrame#side {background:#eef6f3;border-right:1px solid #deebe6;}
QFrame#mid {background:#fbfcfc;border-right:1px solid #e5edea;}
QFrame#card {background:#f4f8f7;border:1px solid #e4eeea;border-radius:14px;}
QFrame#bar {background:white;border-bottom:1px solid #e6eeeb;}
QFrame#line {background:#e0ebe7;max-height:1px;min-height:1px;}
QToolTip {background:#173f39;color:white;border:none;padding:6px;}
QPushButton {border:none;border-radius:8px;padding:9px 12px;font-weight:500;color:#166f63;background:transparent;}
QPushButton:hover {background:#e6f3ee;}
QPushButton:pressed {background:#d0eae1;}
QPushButton:focus {border:1px solid #74b7a8;}
QPushButton#primary {background:#08796b;color:white;font-weight:bold;padding:10px 18px;}
QPushButton#primary:hover {background:#05695d;}
QPushButton#primary:pressed {background:#04574d;}
QPushButton#outline {background:white;border:1px solid #d6e4df;color:#245049;}
QPushButton#outline:hover {background:#eff9f5;border-color:#88bbaf;}
QPushButton#danger {color:#b3453e;}
QPushButton#danger:hover {background:#fff0ec;}
QPushButton:disabled,QPushButton#primary:disabled,QPushButton#danger:disabled {color:#829a93;background:#edf3f0;}
QPushButton#nav {text-align:left;padding:10px 12px;color:#385952;}
QPushButton#nav:checked {background:#d4ebe3;color:#086f60;font-weight:bold;}
QLineEdit,QPlainTextEdit,QComboBox {background:white;border:1px solid #d6e3df;border-radius:8px;padding:8px 11px;selection-background-color:#117a69;min-height:21px;}
QLineEdit:focus,QPlainTextEdit:focus,QComboBox:focus {border:1px solid #0b917c;}
QComboBox {padding-right:5px;}
QComboBox:hover {border-color:#86baae;background:#f7fcfa;}
QComboBox::drop-down {subcontrol-origin:padding;subcontrol-position:center right;width:28px;border:none;background:transparent;}
QComboBox::down-arrow {image:none;border:none;width:0;height:0;}
QComboBox QLineEdit {border:0;padding:0;}
QComboBox QAbstractItemView {background:white;selection-background-color:#d9eee8;selection-color:#13594e;outline:0;}
QListWidget,QScrollArea {background:transparent;border:none;outline:none;}
QListWidget::item {padding:0;border-radius:10px;margin:2px 0;}
QListWidget::item:hover {background:#eff6f3;}
QListWidget::item:selected {background:#ddf1ea;color:#16473f;}
QScrollBar:vertical {border:none;background:transparent;width:8px;}
QScrollBar::handle:vertical {background:#c3d7d1;border-radius:4px;min-height:28px;}
QScrollBar::add-line:vertical,QScrollBar::sub-line:vertical {height:0;}
QScrollBar::add-page:vertical,QScrollBar::sub-page:vertical {background:transparent;}
QCheckBox {spacing:8px;}
QWidget#groupBody {background:#eef6f3;}
QMessageBox {background:white;}
"""


