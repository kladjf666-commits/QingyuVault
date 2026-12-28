import ctypes
import hashlib
import html
import tempfile
import gc
import os
from pathlib import Path
import sys
import time
from dataclasses import replace

from PySide6.QtCore import (QEvent, QLockFile, QMimeData, QSize, QSettings, QTimer, Qt, QRect)
from PySide6.QtGui import (QColor, QFont, QKeySequence, QPainter, QShortcut, QGuiApplication)
from PySide6.QtWidgets import (QApplication, QComboBox, QDialog, QFileDialog, QFrame, QInputDialog, QCheckBox,
    QLabel, QLineEdit, QListWidget, QListWidgetItem, QMainWindow, QScrollArea, QSizePolicy,
    QStyle, QStyledItemDelegate, QWidget)
from design import (STYLE, THEMES, set_theme, tone, TEAL, INK, MUTED, brand, label, field, layout, button, panel, icon, ComboBox)
from themes import Cover, DialLogin
from dialogs import Source, Review, Editor, ask, warn
from brands import BRANDS, key_for, tile
from icon_search import BatchIcons, IconSearch
from updates import Updates, VERSION
from pq_ui import BackupDialog, RestoreDialog
from vault import Vault, Changed, Entry, ROOT, valid_password, write_file, read

MAC = sys.platform=="darwin"
if sys.platform=="win32":
    from cloud_ui import Cloud
HOME = (Path.home()/"Library"/"Application Support"/"QingyuVault" if MAC else
        Path(sys.executable if getattr(sys, "frozen", False) else __file__).resolve().parent)
if sys.platform=="win32" and len(sys.argv)==3 and sys.argv[1]=="--profile-dir":
    profile=Path(sys.argv[2])
    if profile.is_absolute() and not profile.drive.startswith("\\\\") and profile.is_dir():
        HOME=profile
DEFAULT = (Path.home()/"Documents" if MAC else HOME) / "青屿.kdbx"


def clear_layout(box):
    while box.count():
        part = box.takeAt(0)
        if part.widget():
            part.widget().hide()
            part.widget().deleteLater()
        elif part.layout():
            clear_layout(part.layout())


def scroll_body():
    scroll = QScrollArea()
    scroll.setWidgetResizable(True)
    scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
    w = QWidget()
    w.setStyleSheet("background:transparent;")
    scroll.setWidget(w)
    return scroll,w


def elide(w, text, width):
    return w.fontMetrics().elidedText(text, Qt.ElideRight, width)


class EntryDelegate(QStyledItemDelegate):
    def paint(self, painter, option, index):
        p = painter
        p.save()
        p.setRenderHint(QPainter.Antialiasing)
        r = option.rect.adjusted(0,2,0,-2)
        active = option.state & QStyle.State_Selected
        hover = option.state & QStyle.State_MouseOver
        if active or hover:
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(tone("#dcefe8" if active else "#eef5f2")))
            p.drawRoundedRect(r,10,10)
        title, account, favorite, brand = index.data(Qt.UserRole)
        avatar = QRect(r.x()+12, r.y()+14, 40, 40)
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        p.drawPixmap(avatar,tile(brand))
        font = QFont("PingFang SC" if MAC else "Microsoft YaHei UI")
        for text,y,size,color in [(title or "未命名",11,15,INK),(account or "未填写账号",35,12,MUTED)]:
            font.setPixelSize(size)
            font.setBold(size==15)
            p.setFont(font)
            p.setPen(QColor(tone(color)))
            rect = QRect(r.x()+64,r.y()+y,r.width()-99,23)
            p.drawText(rect, Qt.AlignVCenter|Qt.AlignLeft, p.fontMetrics().elidedText(text,Qt.ElideRight,rect.width()))
        if favorite:
            icon("star","#d79b35",True).paint(p, QRect(r.right()-27,r.top()+15,16,16))
        p.restore()


class Window(QMainWindow):
    def __init__(self, path=None, *, config=None):
        super().__init__()
        self.setWindowTitle("青屿密码库")
        self.settings = QSettings(str(config or HOME/"青屿.ini"), QSettings.IniFormat)
        self.updates = Updates(self,self.settings)
        pref = self.settings.value("theme","")
        self.apply_theme(THEMES.index(pref) if pref in THEMES else 0)
        saved = self.settings.value("file","")
        self.path = path or (Path(saved) if saved else DEFAULT)
        self.creating = not self.path.exists() and not saved and path is None
        self.vault = None
        self.icon_job = None
        self.cloud=Cloud(self) if sys.platform=="win32" else None
        self.file_lock = None
        self.setMinimumSize(900,620)
        self.resize(1100,710)
        self.clip_id = None
        self.clip_timer = QTimer(self, singleShot=True)
        self.clip_timer.timeout.connect(self.clear_clipboard)
        self.lifetime = QTimer(self, interval=1000)
        self.lifetime.timeout.connect(self.check_lock)
        self.lifetime.start()
        self.displayer = QTimer(self, singleShot=True)
        self.displayer.timeout.connect(self.hide_secret)
        self.timeout = int(self.settings.value("lock",5))
        if self.timeout not in (1,3,5,10,15,30):
            self.timeout = 5
        self.toast = label("",13,"white",True)
        self.toast.setParent(self)
        self.toast.setStyleSheet("background:#12473f;color:white;font-size:13px;border-radius:9px;padding:11px 20px;")
        self.toast.hide()
        self.toast_timer = QTimer(self, singleShot=True)
        self.toast_timer.timeout.connect(self.toast.hide)
        for key, action in [("Ctrl+L", self.lock),("Ctrl+F", self.focus_search),
                            ("Ctrl+N", lambda: self.edit()),("Ctrl+Shift+C", lambda: self.copy_current(False)),
                            ("Ctrl+Shift+P", lambda: self.copy_current(True))]:
            QShortcut(QKeySequence(key),self,activated=action)
        QApplication.instance().installEventFilter(self)
        self.auth()
        if sys.platform=="win32" and QApplication.platformName()=="windows":
            ctypes.windll.wtsapi32.WTSRegisterSessionNotification(ctypes.c_void_p(int(self.winId())),0)

    def nativeEvent(self, kind, message):
        if sys.platform=="win32":
            from ctypes.wintypes import MSG
            msg = MSG.from_address(int(message))
            if (msg.message==0x02B1 and msg.wParam==7) or (msg.message==0x0218 and msg.wParam==4):
                QTimer.singleShot(0,self.lock)
        return super().nativeEvent(kind,message)

    def eventFilter(self, obj, event):
        if self.vault and event.type() in (QEvent.KeyPress, QEvent.MouseButtonPress, QEvent.Wheel, QEvent.MouseMove):
            now = time.monotonic()
            manual = (event.type()==QEvent.KeyPress and event.key()==Qt.Key_L and event.modifiers()==Qt.ControlModifier)
            if manual or now-self.last_input >= self.timeout*60:
                QTimer.singleShot(0,self.lock if manual else self.idle_lock)
                return True
            self.last_input = now
        return super().eventFilter(obj,event)

    def check_lock(self):
        if self.vault and time.monotonic()-self.last_input >= self.timeout*60:
            self.idle_lock()

    def idle_lock(self):
        if self.vault and time.monotonic()-self.last_input >= self.timeout*60:
            self.lock(idle=True)

    def notice(self, text):
        self.toast.setText(text)
        self.toast.adjustSize()
        self.toast.move((self.width()-self.toast.width())//2,self.height()-self.toast.height()-32)
        self.toast.raise_()
        self.toast.show()
        self.toast_timer.start(2500)

    def copy_current(self, password):
        if self.vault and self.selected:
            if self.selected.private:
                if password:
                    self.copy(self.selected.notes, "笔记")
                return
            self.copy(self.selected.password if password else self.selected.account, "密码" if password else "账号")

    def copy(self, value, what):
        if not value or not self.vault:
            return
        mime = QMimeData()
        mime.setText(value)
        if QApplication.platformName()=="windows":
            for key in ["CanIncludeInClipboardHistory","CanUploadToCloudClipboard"]:
                mime.setData(f'application/x-qt-windows-mime;value="{key}"', bytes(4))
            mime.setData('application/x-qt-windows-mime;value="ExcludeClipboardContentFromMonitorProcessing"',b"1")
        token=os.urandom(16)
        mime.setData("application/x-qingyu-copy",token)
        cb = QApplication.clipboard()
        cb.setMimeData(mime)
        self.clip_id = ctypes.windll.user32.GetClipboardSequenceNumber() if QApplication.platformName()=="windows" else token
        self.clip_timer.start(30000)
        self.notice(what+"已复制，30 秒后清空剪贴板")

    def clear_clipboard(self):
        cb = QApplication.clipboard()
        if self.clip_id is not None:
            if QApplication.platformName()=="windows":
                current = ctypes.windll.user32.GetClipboardSequenceNumber()
            else:
                content=cb.mimeData()
                current=bytes(content.data("application/x-qingyu-copy")) if content else None
            if self.clip_id == current:
                cb.clear()
            self.clip_id = None
        self.clip_timer.stop()

    def lock(self,*,idle=False):
        if not self.vault:
            if self.cloud and self.cloud.running:
                self.cloud.reset()
            for dialog in self.findChildren(RestoreDialog):
                if dialog.isVisible():
                    dialog.reject()
            if self.icon_job and not idle:
                self.icon_job.pause()
            return
        for dialog in self.findChildren(QDialog):
            if isinstance(dialog,(BatchIcons,IconSearch)) and dialog.isVisible():
                job=dialog.detach(self)
                if job:
                    self.icon_job=job
                    job.scope=(self.path.resolve(),self.vault.root_id)
                    job.stamps={e.uid:self.icon_stamp(e) for e in self.vault.entries if e.uid in job.queries}
                    job.changed.connect(self.icon_status)
                    break
        if self.icon_job and not idle:
            self.icon_job.pause()
        if self.cloud:
            self.cloud.reset()
        self.hide()
        self.clear_clipboard()
        self.displayer.stop()
        self.toast.hide()
        self.vault.end_session()
        self.vault = self.selected = None
        self.items = []
        for w in self.findChildren(QDialog):
            if w.isVisible():
                w.reject()
        if self.file_lock:
            self.file_lock.unlock()
            self.file_lock = None
        self.creating = False
        self.auth()
        self.show()
        QTimer.singleShot(50, gc.collect)

    def closeEvent(self, event):
        self.discard_icons()
        if self.vault:
            self.vault.end_session()
        if self.cloud:
            self.cloud.reset()
        self.clear_clipboard()
        if self.file_lock:
            self.file_lock.unlock()
            self.file_lock = None
        self.vault = None
        try:
            self.updates.finish()
        except Exception:
            warn(self,"无法安装更新，请检查程序目录的写入权限，或从 GitHub Releases 下载新版。")
        event.accept()

    def apply_theme(self, index):
        self.theme = index
        QApplication.instance().setStyleSheet(set_theme(index))
        self.setWindowIcon(icon("logo"))

    def switch_auth(self,index):
        if index==self.theme or self.vault:
            return
        typed = self.master.text()
        confirmation = self.confirmation.text() if self.confirmation else ""
        self.master.clear()
        if self.confirmation:
            self.confirmation.clear()
        self.settings.setValue("theme",THEMES[index])
        self.apply_theme(index)
        self.auth()
        self.master.setText(typed)
        if self.confirmation:
            self.confirmation.setText(confirmation)

    def auth(self):
        self.resize(978,650)
        new = self.creating
        center = self.theme==2
        flat = self.theme==0
        root = DialLogin() if flat else (Cover(2) if center else panel("white"))
        self.setCentralWidget(root)
        card = root.card if flat else panel("login")
        if not flat:
            row = layout(root, horizontal=True, gap=0)
        if flat:
            side = layout(root.art, margin=(31,28,26,28))
            side.addLayout(brand())
            side.addStretch()
            card.setStyleSheet("""
              QFrame#login {background:white;}
              QPushButton#primary {background:#171a48; border-radius:12px;}
              QPushButton#primary:hover {background:#282b63;}
              QPushButton#primary:pressed {background:#0e1032;}
              QLineEdit {background:#fafbfe;border-color:#dce0e9;border-radius:11px;}
              QLineEdit:focus {border:1px solid #05886b;background:#fff;}
            """)
        elif center:
            card.setFixedSize(468,588 if new else 508)
            card.setStyleSheet("QFrame#login {background:#ffffff;border-radius:22px;}")
            row.addWidget(card,0,Qt.AlignCenter)
        else:
            art = Cover(self.theme)
            side = layout(art, margin=(32,28,30,28))
            side.addLayout(brand(dark=True))
            side.addStretch()
            row.addWidget(card,54)
            row.addWidget(art,46)
        form = layout(card,margin=(38,26,38,24) if center else (46,32,46,25),gap=8)
        top = layout(horizontal=True)
        if center:
            top.addLayout(brand())
        else:
            emblem = QLabel()
            emblem.setPixmap(icon("shield").pixmap(18,18))
            top.addWidget(emblem)
            top.addWidget(label("本地加密",13,TEAL,True))
            top.addStretch()
        top.addWidget(label("KDBX  4",12,MUTED,True))
        form.addLayout(top)
        form.addStretch(2)
        form.addWidget(label("创建密码库" if new else "解锁密码库",30 if flat else 28,"#15183f" if flat else INK,True))
        self.auth_hint=label("请设置一个只有你知道的主密码。" if new else "输入主密码，访问保存在本机的条目。",14,MUTED)
        hint=layout(horizontal=True,gap=4)
        hint.addWidget(self.auth_hint,1)
        self.cancel_icons=button("取消搜图",callback=self.discard_icons)
        self.cancel_icons.setVisible(self.icon_job is not None)
        hint.addWidget(self.cancel_icons)
        form.addLayout(hint)
        self.icon_status()
        form.addSpacing(13)
        form.addWidget(label("主密码",13,INK,True))
        self.master = field("至少 10 个字符，建议使用长口令" if new else "输入主密码",True)
        if flat:
            self.master.addAction(icon("lock","#505674"),QLineEdit.LeadingPosition)
        self.master.setMinimumHeight(44)
        form.addWidget(self.master)
        self.confirmation = None
        if new:
            self.confirmation = field("再次输入主密码",True)
            if flat:
                self.confirmation.addAction(icon("lock","#505674"),QLineEdit.LeadingPosition)
            self.confirmation.setMinimumHeight(44)
            form.addWidget(label("确认主密码",13,INK,True))
            form.addWidget(self.confirmation)
            self.master.returnPressed.connect(self.confirmation.setFocus)
            self.confirmation.returnPressed.connect(self.unlock)
        else:
            self.master.returnPressed.connect(self.unlock)
        filebar = layout(horizontal=True, gap=3)
        filename = label("",13,MUTED)
        filename.setText(elide(filename,self.path.name,208))
        filename.setToolTip(str(self.path))
        filebar.addWidget(filename,1)
        filebar.addWidget(button("更改保存位置" if new else "切换密码库","folder",lambda:self.choose(new)))
        form.addLayout(filebar)
        self.auth_error = label("主密码无法找回，请妥善保管。" if new else "",13,"#9b6025",wrap=True)
        form.addWidget(self.auth_error)
        go = button("创建并进入" if new else "解锁密码库","lock" if new else "unlock",self.unlock,"primary")
        go.setMinimumHeight(46)
        form.addWidget(go)
        form.addWidget(button("打开已有密码库" if new else "新建其他密码库", callback=lambda:self.choose(not new)))
        recovery = layout(horizontal=True, gap=4)
        if self.cloud:
            recovery.addWidget(button("从坚果云下载","refresh",lambda:self.cloud.show(True)))
        recovery.addWidget(button("恢复后量子备份","key",self.restore_pq))
        form.addLayout(recovery)
        form.addStretch(2)
        form.addWidget(panel("line"))
        choices = layout(horizontal=True,gap=5)
        choices.addWidget(label("外观",12,MUTED))
        choices.addStretch()
        for i, name in enumerate(THEMES):
            choice = button(name,callback=lambda n=i:self.switch_auth(n))
            color = tone(TEAL if i==self.theme else MUTED)
            bg = tone("#e1f2ec") if i==self.theme else "transparent"
            choice.setStyleSheet(f"QPushButton{{background:{bg};color:{color};font-size:12px;padding:6px 10px;}} QPushButton:hover{{background:{tone('#eaf5f1')};}}")
            choices.addWidget(choice)
        form.addLayout(choices)
        self.master.setFocus()

    def restore_pq(self):
        if self.cloud and self.cloud.running:
            return self.notice("正在下载，请稍后再恢复。")
        dlg = RestoreDialog(self)
        if dlg.exec() and dlg.restored:
            if self.open_verified(dlg.restored):
                self.notice("已恢复并打开新密码库")
        dlg.restored = None
        dlg.deleteLater()

    def choose(self, new):
        if new:
            path, _ = QFileDialog.getSaveFileName(self,"新建密码库",str(self.path.parent/"新密码库.kdbx"),
                                                   "KeePass 数据库 (*.kdbx)",options=QFileDialog.DontConfirmOverwrite)
            if path and Path(path).exists():
                return warn(self, "该文件已存在，请选择新文件名。")
        else:
            path, _ = QFileDialog.getOpenFileName(self,"打开密码库",str(self.path.parent),"KeePass 数据库 (*.kdbx)")
        if path:
            if Path(path).resolve()!=self.path.resolve():
                self.discard_icons()
            if self.cloud:
                self.cloud.reset()
            self.path, self.creating = Path(path), new
            self.auth()

    def acquire_file(self):
        lock_id = hashlib.sha256(str(self.path.resolve()).casefold().encode()).hexdigest()
        mutex = QLockFile(str(Path(tempfile.gettempdir())/("qingyu-"+lock_id+".lock")))
        mutex.setStaleLockTime(0)
        return mutex if mutex.tryLock(0) else None

    def open_verified(self, vault, *, enter=True):
        """Reuse a just-authenticated restore/download without retaining its password."""
        self.discard_icons()
        self.path, self.creating = vault.path, False
        if not enter:
            self.auth()
            return False
        mutex = self.acquire_file()
        if mutex:
            try:
                unchanged = read(self.path) == vault.data
            except (OSError, ValueError):
                unchanged = False
            if unchanged:
                self.enter_vault(vault, mutex)
                return True
            mutex.unlock()
        self.auth()
        self.auth_error.setText("文件已变更或被占用，请确认后重新解锁。")
        return False

    def unlock(self):
        if self.cloud and self.cloud.running:
            return self.notice("正在下载，请稍后再解锁。")
        password = self.master.text()
        if not password:
            return self.auth_error.setText("请输入主密码。")
        if self.creating:
            if not valid_password(password):
                return self.auth_error.setText("主密码至少需要 10 个字符，不能全为空格。")
            if password != self.confirmation.text():
                return self.auth_error.setText("两次输入不一致，请重新确认。")
        mutex = self.acquire_file()
        if not mutex:
            return self.auth_error.setText("文件夹不可写或密码库已在其他窗口打开，请检查保存位置。")
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            v = (Vault.new if self.creating else Vault.open)(self.path,password)
        except FileExistsError:
            mutex.unlock()
            return self.auth_error.setText("文件已存在，请打开已有密码库或更改保存位置。")
        except OSError:
            mutex.unlock()
            return self.auth_error.setText("文件无法读写，请检查路径和权限。")
        except Exception:
            mutex.unlock()
            return self.auth_error.setText("创建失败，请更换保存位置重试。" if self.creating else "解锁失败，请检查主密码或文件是否为完整的 KDBX 4 密码库。")
        finally:
            QApplication.restoreOverrideCursor()
        self.enter_vault(v, mutex)
        if self.cloud:
            self.cloud.automatic()

    def enter_vault(self, v, mutex):
        self.file_lock = mutex
        self.settings.setValue("file", "" if self.path==DEFAULT else str(self.path))
        self.settings.sync()
        self.master.clear()
        if self.confirmation:
            self.confirmation.clear()
        self.last_input = time.monotonic()
        if self.cloud:
            self.cloud.reset()
        self.vault = v
        self.main()
        if self.icon_job:
            QTimer.singleShot(0,self.resume_icons)


    def main(self):
        self.resize(1140,735)
        self.selected = None
        self.section = "all"
        self.category = None
        root = panel("white")
        self.setCentralWidget(root)
        row = layout(root,horizontal=True,gap=0)
        sidebar = panel("side")
        sidebar.setFixedWidth(203)
        row.addWidget(sidebar)
        side = layout(sidebar, margin=(15,23,15,17),gap=9)
        logo = brand()
        logo.setContentsMargins(10,0,0,15)
        side.addLayout(logo)
        self.navigation = layout(gap=3)
        side.addLayout(self.navigation)
        side.addSpacing(9)
        categorybar = layout(horizontal=True, gap=0)
        categorybar.addWidget(label("   我的分类",12,MUTED,True))
        categorybar.addStretch()
        categorybar.addWidget(button("", "plus", self.add_category, tip="新建分类"))
        side.addLayout(categorybar)
        scroll,body = scroll_body()
        body.setStyleSheet("")
        body.setObjectName("groupBody")
        self.group_list = layout(body,gap=3)
        side.addWidget(scroll,1)
        side.addWidget(panel("line"))
        if self.cloud:
            self.cloud.btn=button("  坚果云同步","refresh",lambda:self.cloud.show(),"nav", "连接坚果云，上传或下载加密密码库")
            side.addWidget(self.cloud.btn)
        side.addWidget(button("  设置与备份","settings",self.options,"nav"))
        side.addWidget(button("  锁定密码库","lock",self.lock,"outline","Ctrl+L"))
        content = layout(gap=0)
        row.addLayout(content,1)
        header = panel("bar")
        head = layout(header, horizontal=True, margin=(24,16,24,16),gap=10)
        self.heading = label("",21,INK,True)
        self.heading.setSizePolicy(QSizePolicy.Ignored,QSizePolicy.Preferred)
        head.addWidget(self.heading,1)
        head.addWidget(button("补齐图标","globe",self.batch_icons,"outline","为全库缺少图标的条目批量联网搜索，先核对再发送"))
        head.addWidget(button("导入记事本","import",self.import_txt,"outline"))
        self.new_btn = button("新建条目","plus",lambda:self.edit(),"primary","Ctrl+N")
        head.addWidget(self.new_btn)
        content.addWidget(header)
        main = layout(horizontal=True,gap=0)
        content.addLayout(main,1)
        mid = panel("mid")
        mid.setMinimumWidth(274)
        mid.setMaximumWidth(400)
        middle = layout(mid,margin=(14,20,14,14),gap=10)
        self.search = field("搜索名称、账号、备注…")
        self.search.addAction(icon("search",MUTED),QLineEdit.LeadingPosition)
        self.search.setClearButtonEnabled(True)
        self.search.setToolTip("搜索当前列表 · Ctrl+F")
        self.search.textChanged.connect(lambda: self.refresh_items())
        middle.addWidget(self.search)
        self.counter = label("",12,MUTED)
        middle.addWidget(self.counter)
        self.list = QListWidget()
        self.list.setItemDelegate(EntryDelegate(self.list))
        self.list.setUniformItemSizes(True)
        self.list.setMouseTracking(True)
        self.list.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.list.currentRowChanged.connect(self.details)
        self.list.itemDoubleClicked.connect(lambda: self.copy_current(True))
        self.list.setToolTip("双击复制密码或私密笔记全文")
        middle.addWidget(self.list,1)
        middle.addWidget(label("  双击复制密码或笔记全文",12,MUTED))
        main.addWidget(mid, 36)
        right = panel("white")
        self.detail = layout(right,margin=(26,24,26,23),gap=14)
        main.addWidget(right,64)
        self.refresh()

    def focus_search(self):
        if self.vault:
            self.search.setFocus()
            self.search.selectAll()

    def refresh(self, uid=None):
        clear_layout(self.navigation)
        clear_layout(self.group_list)
        def link(area,name,symbol,section,group=None):
            w = button("  "+name, symbol, lambda:self.navigate(section,group), "nav")
            w.setText("  "+elide(w,name,108).replace("&","&&"))
            w.setToolTip(html.escape(name))
            w.setCheckable(True)
            w.setChecked(self.section==section and group==self.category)
            area.addWidget(w)
            if w.isChecked():
                self.heading.setText(elide(self.heading,name,290))
        link(self.navigation,"全部条目","grid","all")
        link(self.navigation,"我的收藏","star","star")
        link(self.navigation,"私密笔记","file","notes")
        link(self.navigation,"回收站","trash","trash")
        self.new_btn.setText("新建私密笔记" if self.section=="notes" else "新建条目")
        self.search.setPlaceholderText("搜索笔记标题、分类…" if self.section=="notes" else "搜索名称、账号、备注…")
        for cat in self.vault.categories:
            link(self.group_list,cat,"folder","group",cat)
        self.group_list.addStretch()
        self.refresh_items(uid)

    def navigate(self, section, group=None):
        self.section, self.category = section,group
        self.search.blockSignals(True)
        self.search.clear()
        self.search.blockSignals(False)
        self.refresh()

    def refresh_items(self, uid=None):
        if not self.vault:
            return
        query = self.search.text().strip()
        self.items = sorted((e for e in self.vault.entries
            if e.trash == (self.section=="trash")
            and (self.section!="star" or e.favorite)
            and (self.section!="notes" or e.private)
            and (not self.category or e.category==self.category)
            and e.matches(query)),key=lambda e:e.title.casefold())
        self.list.blockSignals(True)
        self.list.clear()
        selected = 0
        for i,e in enumerate(self.items):
            item = QListWidgetItem()
            item.setSizeHint(QSize(216,72))
            item.setData(Qt.UserRole,(e.title,"私密笔记" if e.private else e.account,e.favorite,key_for(e)))
            self.list.addItem(item)
            if e.uid==uid:
                selected = i
        self.counter.setText(f"  {len(self.items)} 个条目" + ("   ·   搜索结果" if query else ""))
        self.list.blockSignals(False)
        if self.items:
            self.list.setCurrentRow(selected)
        else:
            self.details(-1)

    def details(self, idx):
        if not self.vault:
            return
        self.displayer.stop()
        self.selected = e = self.items[idx] if idx>=0 else None
        box = self.detail
        clear_layout(box)
        if not e:
            box.addStretch()
            art = QLabel()
            art.setPixmap(icon("folder" if self.category else "shield").pixmap(42,42))
            art.setAlignment(Qt.AlignCenter)
            art.setFixedSize(88,88)
            art.setStyleSheet(f"background:{tone('#e4f3ee')};border-radius:26px;")
            box.addWidget(art,0,Qt.AlignCenter)
            text = "没有匹配的条目" if self.search.text() else (
                "回收站为空" if self.section=="trash" else "还没有收藏" if self.section=="star" else "还没有条目")
            box.addWidget(label(text,21,INK,True),0,Qt.AlignCenter)
            if self.search.text():
                box.addWidget(button("清空搜索","close",self.search.clear),0,Qt.AlignCenter)
            elif self.section=="notes":
                box.addWidget(label("保存备用码、密钥或任意格式的文字",13,MUTED),0,Qt.AlignCenter)
                box.addWidget(button("新建私密笔记","plus",lambda:self.edit(),"primary"),0,Qt.AlignCenter)
            elif self.section in ("all","group"):
                box.addWidget(label("从记事本批量导入，或手动添加第一条记录。",13,MUTED),0,Qt.AlignCenter)
                box.addWidget(button("导入记事本","import",self.import_txt,"primary"),0,Qt.AlignCenter)
            box.addStretch()
            self.footer()
            return
        line = layout(horizontal=True,gap=12)
        avatar = QLabel()
        avatar.setAlignment(Qt.AlignCenter)
        art = tile(key_for(e)).scaled(110,110,Qt.KeepAspectRatio,Qt.SmoothTransformation)
        art.setDevicePixelRatio(2)
        avatar.setPixmap(art)
        avatar.setFixedSize(55,55)
        line.addWidget(avatar)
        title = layout(gap=2)
        t = label("",21,INK,True)
        t.setText(elide(t,e.title or "未命名",255))
        t.setToolTip(html.escape(e.title))
        t.setSizePolicy(QSizePolicy.Ignored,QSizePolicy.Preferred)
        title.addWidget(t)
        sub = label("回收站" if e.trash else e.category,13,MUTED)
        sub.setSizePolicy(QSizePolicy.Ignored,QSizePolicy.Preferred)
        title.addWidget(sub)
        line.addLayout(title,1)
        if not e.trash:
            star = button("", "star",self.star,tip="取消收藏" if e.favorite else "加入收藏")
            star.setIcon(icon("star","#d99d2b" if e.favorite else MUTED,e.favorite))
            line.addWidget(star)
            line.addWidget(button("编辑","edit",lambda:self.edit(e),"outline"))
        else:
            line.addWidget(button("恢复","refresh",self.restore,"outline"))
        box.addLayout(line)
        box.addSpacing(6)
        if e.private:
            self.note_details(e, box)
        else:
            self.login_details(e, box)
        meta = layout(horizontal=True)
        meta.addWidget(label("更新于  "+e.updated,12,MUTED))
        meta.addStretch()
        if not e.trash:
            meta.addWidget(button("移至回收站","trash",self.remove,"danger"))
        box.addLayout(meta)
        self.footer()

    def note_details(self, e, box):
        self.note_rows = QListWidget()
        self.note_rows.setWordWrap(True)
        self.note_rows.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.note_rows.setStyleSheet("QListWidget::item {padding:8px 12px;}")
        self.note_rows.itemDoubleClicked.connect(lambda: self.copy_note_line())
        header = layout(horizontal=True, gap=4)
        header.addWidget(label("私密笔记",15,TEAL,True))
        header.addStretch()
        self.note_toggle = button("显示", "eye", self.toggle_note, tip="显示内容 15 秒")
        header.addWidget(self.note_toggle)
        header.addWidget(button("复制全文","copy",lambda:self.copy_current(True),"outline"))
        box.addLayout(header)
        box.addWidget(self.note_rows,1)
        self.draw_note(False)
        row = layout(horizontal=True)
        row.addWidget(label("选择一行，双击即可复制",12,MUTED))
        row.addStretch()
        row.addWidget(button("复制此行","copy",self.copy_note_line,"outline"))
        box.addLayout(row)

    def draw_note(self, visible):
        self.note_visible = visible
        idx = max(self.note_rows.currentRow(),0)
        self.note_rows.clear()
        for number, text in enumerate(self.selected.notes.split("\n"),1):
            value = text if visible else ("••••  ••••  ••••" if text else "")
            self.note_rows.addItem(f"{number:02}     {value}")
        self.note_rows.setCurrentRow(idx)
        self.note_toggle.setText("隐藏" if visible else "显示")
        self.note_toggle.setIcon(icon("hide" if visible else "eye"))

    def toggle_note(self):
        if self.note_visible:
            self.hide_secret()
        else:
            self.draw_note(True)
            self.displayer.start(15000)

    def copy_note_line(self):
        idx = self.note_rows.currentRow()
        if idx>=0:
            self.copy(self.selected.notes.split("\n")[idx],f"第 {idx+1} 行")

    def login_details(self, e, box):
        card = panel("card")
        fields = layout(card,margin=(18,14,14,14),gap=10)
        for name, value, key in [("账号",e.account,"Ctrl+Shift+C"),("密码",e.password,"Ctrl+Shift+P"),("网址",e.url,"")]:
            if name=="网址" and not value:
                continue
            if name!="账号":
                fields.addWidget(panel("line"))
            row = layout(horizontal=True,gap=5)
            info = layout(gap=4)
            info.addWidget(label(name,12,MUTED))
            text = QLineEdit(value)
            text.setReadOnly(True)
            text.setPlaceholderText("未填写")
            text.setStyleSheet("border:0;padding:0;background:transparent;font-size:16px;")
            text.setCursorPosition(0)
            info.addWidget(text)
            row.addLayout(info,1)
            if name=="密码":
                self.secret = text
                text.setEchoMode(QLineEdit.Password)
                self.show_btn = button("","eye",self.reveal,tip="显示密码 15 秒")
                row.addWidget(self.show_btn)
            cp = button("复制","copy",lambda v=value,n=name:self.copy(v,n),"outline","复制"+name+"  "+key)
            cp.setEnabled(bool(value))
            row.addWidget(cp)
            fields.addLayout(row)
        box.addWidget(card)
        notes = layout(horizontal=True)
        notes.addWidget(label("备注",14,INK,True))
        notes.addStretch()
        if e.notes:
            notes.addWidget(button("","copy",lambda:self.copy(e.notes,"备注"),tip="复制备注"))
        box.addLayout(notes)
        scroll, body = scroll_body()
        n = layout(body)
        value = label(e.notes or "暂无备注",14,INK if e.notes else MUTED,wrap=True)
        value.setTextInteractionFlags(Qt.TextSelectableByMouse)
        n.addWidget(value)
        n.addStretch()
        box.addWidget(scroll,1)

    def footer(self):
        self.detail.addWidget(panel("line"))
        line = layout(horizontal=True, gap=7)
        mark = QLabel()
        mark.setPixmap(icon("shield").pixmap(16,16))
        line.addWidget(mark)
        line.addWidget(label("本地加密保存",12,TEAL))
        line.addStretch()
        line.addWidget(label(f"{self.timeout} 分钟无操作后锁定",12,MUTED))
        self.detail.addLayout(line)

    def reveal(self):
        if self.secret.echoMode()==QLineEdit.Normal:
            self.hide_secret()
        else:
            self.secret.setEchoMode(QLineEdit.Normal)
            self.show_btn.setIcon(icon("hide"))
            self.displayer.start(15000)

    def hide_secret(self):
        if self.vault and self.selected:
            if self.selected.private:
                self.draw_note(False)
            else:
                self.secret.setEchoMode(QLineEdit.Password)
                self.show_btn.setIcon(icon("eye"))
        self.displayer.stop()


    def commit(self, edits=(), **kwargs):
        if not self.vault:
            return False
        try:
            self.vault = self.vault.change(edits,**kwargs)
            if self.cloud:
                self.cloud.changed()
            return True
        except Changed:
            warn(self,"磁盘上的密码库已被修改或移动。为防止覆盖，本次未保存。请锁定后重新打开最新文件，再进行修改。")
        except Exception:
            warn(self,"保存失败。请检查文件夹权限、空间及输入中的特殊字符。")
        return False

    def edit(self, e=None):
        if not self.vault:
            return
        dialog = Editor(self,e or Entry(category=self.category or ROOT,private=self.section=="notes"))
        if dialog.exec() and self.vault:
            saved = dialog.result_item
            if saved.private and self.section=="notes" and not e:
                self.navigate("notes")
            elif (not e or self.category and self.category!=saved.category or
                    self.section=="star" and not saved.favorite or not saved.matches(self.search.text())):
                self.navigate("all")
            self.refresh(saved.uid)
            self.notice("条目已加密保存")
        dialog.deleteLater()

    def star(self):
        e = replace(self.selected,favorite=not self.selected.favorite)
        if self.commit([e]):
            self.refresh(e.uid)

    def remove(self):
        if ask(self,"将此条目移至回收站？之后可以恢复。") and self.vault:
            if self.commit([replace(self.selected,trash=True)]):
                self.refresh()
                self.notice("已移至回收站")

    def restore(self):
        e = replace(self.selected,trash=False)
        if self.commit([e]):
            self.navigate("all")
            self.refresh(e.uid)
            self.notice("已恢复到未分类")

    def add_category(self):
        name, ok = QInputDialog.getText(self,"新建分类","分类名称")
        name = name.strip()
        if not ok or not name or not self.vault:
            return
        if name in self.vault.categories:
            return self.navigate("group",name)
        if self.commit(add_group=name):
            self.navigate("group",name)

    @staticmethod
    def icon_stamp(entry):
        # No entry, account, password or note is kept in the pending job.
        return hashlib.sha256(repr((entry.title,entry.url,entry.private,entry.brand)).encode()).digest()

    def icon_status(self):
        job=self.icon_job
        if self.vault or not job or not hasattr(self,"auth_hint"):
            return
        if job.finished:
            text="图标搜索已结束，解锁后核对"
        else:
            text=("搜图已暂停" if job.paused else "正在搜图")+f"  {job.done} / {job.total}"
        self.auth_hint.setText(text)

    def discard_icons(self):
        job,self.icon_job=self.icon_job,None
        if job:
            job.changed.disconnect(self.icon_status)
            job.stop()
            job.deleteLater()
            if not self.vault:
                self.cancel_icons.hide()
                self.auth_hint.setText("输入主密码，访问保存在本机的条目。")

    def resume_icons(self):
        job=self.icon_job
        if not self.vault or not job:
            return
        if job.scope!=(self.path.resolve(),self.vault.root_id):
            self.discard_icons()
            return
        current={e.uid:e for e in self.vault.entries if not e.trash and e.uid in job.stamps
                 and self.icon_stamp(e)==job.stamps[e.uid]}
        entries=[current[uid] for uid in job.queries if uid in current]
        if not entries:
            self.discard_icons()
            return self.notice("原条目已变更，已取消图标恢复")
        self.icon_job=None
        job.changed.disconnect(self.icon_status)
        job.keep_rows(current)
        if job.single:
            entry=entries[0]
            dialog=IconSearch(self,uid=entry.uid,job=job)
            if dialog.exec() and self.vault and dialog.result_png:
                self.edit(replace(entry,brand=dialog.result_png))
            dialog.deleteLater()
        else:
            self.batch_icons(job,entries)

    def batch_icons(self,job=None,entries=None):
        missing = entries if entries is not None else [e for e in self.vault.entries if not e.trash and not e.brand and key_for(e) not in BRANDS]
        if not missing:
            return self.notice("所有条目都已有平台图标")
        uid=self.selected.uid if self.selected else None
        dlg=BatchIcons(self,sorted(missing,key=lambda e:e.title.casefold()),job=job)
        if dlg.exec() and self.vault:
            self.refresh(uid)
            self.notice(f"已补齐 {dlg.count} 个条目的图标")
        dlg.deleteLater()

    def import_txt(self):
        source = Source(self)
        if source.exec() and self.vault:
            dialog = Review(self,source.drafts)
            source.text.clear()
            if dialog.exec() and self.vault:
                self.navigate("all")
                self.notice(f"已加密导入 {dialog.count} 个新条目")
            dialog.deleteLater()
        source.deleteLater()

    def options(self):
        dlg = QDialog(self)
        dlg.setWindowTitle("设置与备份")
        dlg.setFixedWidth(540)
        box = layout(dlg,margin=22,gap=10)
        box.addWidget(label("设置与备份",22,INK,True))
        box.addWidget(label("当前密码库",13,MUTED))
        path = label(str(self.path),14,INK,wrap=True)
        path.setTextInteractionFlags(Qt.TextSelectableByMouse)
        box.addWidget(path)
        box.addWidget(label("使用侧栏「坚果云同步」连接安卓。请勿同时用其他同步工具改写同一文件。" if self.cloud else "可将 .kdbx 保存在同步目录，切换设备前请等待同步完成。",13,MUTED,wrap=True))
        row = layout(horizontal=True)
        row.addWidget(button("另存加密备份","export",lambda:self.backup(dlg),"outline"))
        row.addWidget(button("后量子备份","shield",lambda:self.backup_pq(dlg),"outline"))
        row.addWidget(button("修改主密码","key",lambda:self.rekey(dlg),"outline"))
        box.addLayout(row)
        box.addWidget(panel("line"))
        row = layout(horizontal=True)
        row.addWidget(label("无操作后锁定"))
        row.addStretch()
        timeout = ComboBox()
        for n in (1,3,5,10,15,30):
            timeout.addItem(f"{n} 分钟",n)
        timeout.setCurrentIndex(timeout.findData(self.timeout))
        row.addWidget(timeout)
        box.addLayout(row)
        appearance = layout(horizontal=True)
        appearance.addWidget(label("界面外观"))
        appearance.addStretch()
        theme = ComboBox()
        theme.addItems(THEMES)
        theme.setCurrentIndex(self.theme)
        appearance.addWidget(theme)
        box.addLayout(appearance)
        box.addWidget(panel("line"))
        updates=layout(horizontal=True)
        auto=QCheckBox(("版本" if MAC else "自动更新")+f"    ·    v{VERSION}")
        auto.setChecked(self.updates.enabled)
        auto.setEnabled(self.updates.portable)
        auto.setToolTip("开启后每天通过 GitHub 检查一次，下载已签名的新版并在退出时安装。")
        auto.toggled.connect(self.updates.enable)
        updates.addWidget(auto)
        updates.addStretch()
        updates.addWidget(button("检查更新" if MAC else "检查并更新","refresh",self.updates.check,"outline"))
        box.addLayout(updates)
        status=label(self.updates.status,12,MUTED,wrap=True)
        self.updates.changed.connect(status.setText)
        box.addWidget(status)
        box.addWidget(label("从 GitHub 下载，验证签名后退出时安装。仅 Windows 便携版支持自动安装。",12,MUTED,wrap=True))
        keys="Ctrl+F 搜索    Ctrl+L 锁定    Ctrl+N 新建\nCtrl+Shift+C 复制账号    Ctrl+Shift+P 复制密码"
        box.addWidget(label(keys.replace("Ctrl","⌘") if MAC else keys,13,MUTED))
        box.addWidget(button("完成","check",dlg.accept,"primary"))
        if dlg.exec() and self.vault:
            self.timeout = timeout.currentData()
            self.settings.setValue("lock",self.timeout)
            if theme.currentIndex()!=self.theme:
                section,cat,query = self.section,self.category,self.search.text()
                selected = self.selected.uid if self.selected else None
                self.settings.setValue("theme",theme.currentText())
                self.apply_theme(theme.currentIndex())
                self.main()
                self.navigate(section,cat)
                self.search.setText(query)
                self.refresh_items(selected)
            else:
                self.details(self.list.currentRow())
        dlg.deleteLater()

    def backup_pq(self, parent):
        dlg = BackupDialog(parent, self)
        if dlg.exec() and self.vault:
            parent.accept()
            self.notice("已另存后量子备份，请分开保管私钥")
        dlg.deleteLater()

    def backup(self, dlg):
        path, _ = QFileDialog.getSaveFileName(dlg,"另存加密备份",str(self.path.with_name("青屿备份-"+time.strftime("%Y%m%d-%H%M%S")+".kdbx")),
                                               "KeePass 数据库 (*.kdbx)",options=QFileDialog.DontConfirmOverwrite | QFileDialog.DontUseNativeDialog)
        if path and self.vault:
            try:
                write_file(Path(path),self.vault.data)
            except OSError:
                return warn(dlg,"备份失败，请选择新的文件名和可写入的位置。")
            dlg.accept()
            self.notice("已另存加密备份")

    def rekey(self, parent):
        dlg = QDialog(parent)
        dlg.setWindowTitle("修改主密码")
        dlg.setFixedWidth(426)
        box = layout(dlg,margin=24,gap=12)
        fields = [field(h,True) for h in ("当前主密码","新主密码，至少 10 个字符","再次输入新主密码")]
        for w in fields:
            box.addWidget(w)
        box.addWidget(label("请牢记新密码。独立备份仍需使用创建备份时的主密码。",13,MUTED,wrap=True))
        def save():
            old, new, confirm = [w.text() for w in fields]
            if not valid_password(new) or new!=confirm:
                return warn(dlg,"请确认新密码长度和两次输入。")
            if not self.vault:
                return
            try:
                self.vault = self.vault.rekey(old,new)
                if self.cloud:
                    self.cloud.changed()
            except Changed:
                return warn(dlg,"文件已更改，请锁定并重新打开最新密码库。")
            except Exception:
                return warn(dlg,"修改失败，请检查当前密码和文件写入权限。")
            dlg.accept()
        box.addWidget(button("更改主密码","lock",save,"primary"))
        if dlg.exec():
            parent.accept()
            self.notice("主密码已更改")
        dlg.deleteLater()


def run():
    app = QApplication(sys.argv)
    app.setApplicationName("青屿密码库")
    app.setStyle("Fusion")
    app.setStyleSheet(STYLE)
    if sys.argv[1:]==["--self-test"]:
        if sys.platform=="win32":
            from nutstore import Account, Dav
            dav=Dav(Account("offline","synthetic"))
            dav.close()
        # Exercise the bundled Qt plugins, template and native crypto libraries in isolation.
        import secrets
        from importer import parse
        from PySide6.QtNetwork import QSslSocket
        from PySide6.QtCore import QBuffer, QIODevice
        from icon_search import IconSearch, standard_png
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp)/"check.kdbx"
            password = secrets.token_urlsafe(24)
            vault = Vault.new(path,password)
            demo = parse("谷歌账号：sample\n谷歌密码：example")[0].entry
            if key_for(demo)!="google" or tile("rail").isNull():
                return 5
            if not QSslSocket.supportsSsl():
                return 7
            buf=QBuffer()
            buf.open(QIODevice.WriteOnly)
            tile("rail").save(buf,"JPEG")
            demo.brand=standard_png(bytes(buf.data()))
            if not demo.brand:
                return 8
            vault.change([demo])
            reopened = Vault.open(path,password)
            if reopened.entries[0].identity()!=demo.identity() or reopened.entries[0].brand!=demo.brand:
                return 2
            import pq_backup as pq
            phrase = secrets.token_urlsafe(24)
            pub, private = pq.generate(path.parent, phrase)
            sealed, restored = path.with_suffix(".kdbx.age"), path.with_name("restored.kdbx")
            pq.backup(reopened, pq.read_public(pub), sealed)
            pq.restore(sealed, private, phrase, password, restored)
            if restored.read_bytes() != reopened.data:
                return 10
            from nutstore import EncryptedSnapshot, revision, transform
            snapshot = EncryptedSnapshot(reopened)
            name = revision(snapshot.data, [])
            packet = transform(b"E", snapshot.secret, name, snapshot.data)
            if transform(b"D", snapshot.secret, name, packet) != snapshot.data:
                return 11
            win = Window(path,config=Path(temp)/"check.ini")
            win.setAttribute(Qt.WA_DontShowOnScreen)
            win.show()
            for theme in (1,2,0):
                win.switch_auth(theme)
                if win.grab().isNull() or win.theme!=theme:
                    return 6
            if win.grab().isNull() or icon("logo").isNull():
                return 3
            win.master.setText(password)
            win.unlock()
            app.processEvents()
            if not win.vault or not win.selected or win.selected.password!=demo.password or win.grab().isNull():
                return 4
            preview=IconSearch(win)
            if preview.worker.manager is not None or preview.grab().isNull():
                return 9
            preview.reject()
            win.lock()
            win.close()
        return 0
    arg = Path(sys.argv[1]).resolve() if len(sys.argv)>1 and sys.argv[1].lower().endswith(".kdbx") else None
    window = Window(arg)
    window.show()
    return app.exec()


if __name__=="__main__":
    sys.exit(run())

