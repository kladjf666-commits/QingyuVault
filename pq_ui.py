"""Optional desktop backup and recovery, independent of the sync account."""
from pathlib import Path
import time

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication, QDialog, QFileDialog

from design import INK, MUTED, TEAL, button, field, label, layout, panel
from dialogs import warn
import pq_backup as pq


def _pick(parent, title, pattern, name=""):
    picker = QFileDialog.getSaveFileName if name else QFileDialog.getOpenFileName
    path, _ = picker(parent, title, name, pattern, options=(
        QFileDialog.DontUseNativeDialog | QFileDialog.DontConfirmOverwrite))
    if not path or not parent.isVisible():
        return None
    if name:
        suffix = ".kdbx.age" if name.endswith(".age") else ".kdbx"
        if not path.lower().endswith(suffix):
            path += suffix
    return Path(path)


def _run(parent, action):
    QApplication.setOverrideCursor(Qt.WaitCursor)
    try:
        action()
        return True
    except pq.BackupError as exc:
        message = str(exc)
    except FileExistsError:
        message = "文件已存在，请另选新文件名。"
    except OSError:
        message = "文件无法读写，请检查所选位置和权限。"
    finally:
        QApplication.restoreOverrideCursor()
    warn(parent, message)
    return False


class BackupDialog(QDialog):
    def __init__(self, parent, window):
        super().__init__(parent)
        self.window = window
        self.public = None
        self.setWindowTitle("后量子备份")
        self.setFixedWidth(486)
        box = layout(self, margin=24, gap=12)
        box.addWidget(label("后量子备份", 22, INK, True))
        box.addWidget(label("ML-KEM-768  +  X25519    ·    age", 13, TEAL, True))
        box.addWidget(label("为当前加密库另存一份双层加密备份。原库和坚果云同步保持不变。", 14, MUTED, wrap=True))
        row = layout(horizontal=True)
        row.addWidget(button("首次生成密钥", "key", self.generate, "outline"))
        row.addWidget(button("选择已有公钥", "folder", self.select, "outline"))
        box.addLayout(row)
        self.status = label("首次使用请准备离线存储设备。以后只需保留公钥在电脑上。", 14, INK, wrap=True)
        self.status.setTextInteractionFlags(Qt.TextSelectableByMouse)
        box.addWidget(self.status)
        box.addWidget(panel("line"))
        box.addWidget(label("恢复需要加密私钥、独立恢复口令和备份时的主密码。缺少任何一项都无法恢复。请先试恢复，再长期保存。", 13, MUTED, wrap=True))
        self.save = button("另存后量子备份", "export", self.export, "primary")
        self.save.setEnabled(False)
        box.addWidget(self.save)

    def generate(self):
        dlg = QDialog(self)
        dlg.setWindowTitle("生成密钥")
        dlg.setFixedWidth(446)
        box = layout(dlg, margin=24, gap=12)
        box.addWidget(label("设置独立恢复口令", 20, INK, True))
        box.addWidget(label("不要复用主密码。将公钥和加密私钥保存到离线目录，只把 .agepub 公钥复制到电脑。私钥请与备份分开保管。", 14, MUTED, wrap=True))
        first = field("恢复口令，至少 12 个字符", True)
        second = field("确认恢复口令", True)
        for edit in (first, second):
            box.addWidget(edit)

        def create():
            if len(first.text().strip()) < 12 or first.text() != second.text():
                return warn(dlg, "恢复口令至少 12 个字符，两次输入需一致。")
            folder = QFileDialog.getExistingDirectory(dlg, "选择离线密钥目录", "",
                                                       QFileDialog.DontUseNativeDialog)
            if not folder or not dlg.isVisible() or not self.window.vault:
                return

            def generate_pair():
                public, _ = pq.generate(Path(folder), first.text())
                self.set_public(public, new=True)

            if _run(dlg, generate_pair):
                dlg.accept()

        box.addWidget(button("选择目录并生成", "folder", create, "primary"))
        dlg.exec()
        first.clear()
        second.clear()
        dlg.deleteLater()

    def select(self):
        path = _pick(self, "选择后量子公钥", "后量子公钥 (*.agepub)")
        if path:
            self.public = None
            self.save.setEnabled(False)
            self.status.setText("请选择可信的后量子公钥。")
            _run(self, lambda: self.set_public(path))

    def set_public(self, path, new=False):
        self.public = pq.read_public(path)
        message = ("两份密钥文件已保存。请单独留存公钥指纹。" if new else
                   "请对照首次生成时的记录核对指纹，确认是自己的公钥。")
        self.status.setText(message + "\n公钥指纹  " + pq.fingerprint(self.public))
        self.adjustSize()
        self.save.setEnabled(True)

    def export(self):
        name = time.strftime("青屿备份-%Y%m%d-%H%M%S.kdbx.age")
        path = _pick(self, "保存到与私钥分开的位置", "后量子备份 (*.kdbx.age)", name)
        if path and self.window.vault and self.public:
            if _run(self, lambda: pq.backup(self.window.vault, self.public, path)):
                self.accept()


class RestoreDialog(QDialog):
    def __init__(self, parent):
        super().__init__(parent)
        self.source = self.private = self.restored = None
        self.setWindowTitle("恢复后量子备份")
        self.setFixedWidth(472)
        box = layout(self, margin=24, gap=12)
        box.addWidget(label("恢复后量子备份", 22, INK, True))
        box.addWidget(label("只打开自己信任的备份。验证通过后将另存为加密的 KDBX 文件，已有文件不会被覆盖。", 14, MUTED, wrap=True))
        self.choose_backup = button("选择备份  .kdbx.age", "folder", self.select_backup, "outline")
        self.choose_key = button("选择加密私钥  .agekey.age", "key", self.select_key, "outline")
        self.phrase = field("私钥的恢复口令", True)
        self.master = field("创建这份备份时的主密码", True)
        for widget in (self.choose_backup, self.choose_key, self.phrase, self.master):
            box.addWidget(widget)
        self.phrase.returnPressed.connect(self.master.setFocus)
        self.master.returnPressed.connect(self.restore)
        box.addWidget(button("另存并进入密码本", "export", self.restore, "primary"))
        self.finished.connect(self.clear_inputs)

    def clear_inputs(self):
        self.phrase.clear()
        self.master.clear()

    def select_backup(self):
        path = _pick(self, "选择后量子备份", "后量子备份 (*.kdbx.age)")
        if path:
            self.source = path
            self.choose_backup.setText("已选择备份  ·  " + path.name[:28])
            self.choose_backup.setToolTip(str(path))

    def select_key(self):
        path = _pick(self, "选择加密私钥", "加密私钥 (*.agekey.age)")
        if path:
            self.private = path
            self.choose_key.setText("已选择私钥  ·  " + path.name[:28])
            self.choose_key.setToolTip(str(path))

    def restore(self):
        if not self.source or not self.private or not self.phrase.text() or not self.master.text():
            return warn(self, "请选好备份和私钥，并填写两项口令。")
        path = _pick(self, "另存恢复的密码库", "KeePass 数据库 (*.kdbx)",
                     time.strftime("青屿恢复-%Y%m%d-%H%M%S.kdbx"))
        def recover():
            self.restored = pq.restore(self.source, self.private, self.phrase.text(),
                                       self.master.text(), path)
        if path and _run(self, recover):
            self.accept()
