from dataclasses import replace
from pathlib import Path
from PySide6.QtCore import Qt, QSize, QSignalBlocker
from PySide6.QtWidgets import (QDialog, QFileDialog, QComboBox, QPlainTextEdit, QCheckBox,
                               QStyledItemDelegate, QStyle, QStyleOptionViewItem,
                               QListWidget, QListWidgetItem, QMessageBox, QInputDialog, QLineEdit)
from PySide6.QtGui import QColor, QIcon
from brands import Picker, key_for, tile
from icon_search import suggestion
from design import label, field, layout, button, panel, TEAL, MUTED, icon, ComboBox
from vault import classify, generate, RULES, ROOT, Entry
from importer import parse, decode, draft, combine, as_note


def warn(parent, message):
    QMessageBox.warning(parent, "青屿密码库", message)


def ask(parent, message):
    q = QMessageBox(parent)
    q.setWindowTitle("青屿密码库")
    q.setTextFormat(Qt.PlainText)
    q.setText(message)
    yes = q.addButton("确定", QMessageBox.AcceptRole)
    q.addButton("取消", QMessageBox.RejectRole)
    q.exec()
    return q.clickedButton() == yes


class Form:
    def __init__(self, area, categories, importing=False):
        self.categories = list(categories)
        self.automatic = True
        self.title = field("平台或用途")
        self.group = ComboBox()
        self.group.setEditable(True)
        self.group.setInsertPolicy(QComboBox.NoInsert)
        self.group.addItems(list(dict.fromkeys([*categories, *RULES])))
        self.group.setMinimumWidth(118)
        self.group.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.group.lineEdit().setPlaceholderText("输入新分类")
        self.group.currentTextChanged.connect(self.manual)
        self.title.textEdited.connect(self.suggest)
        self.account = field("可留空")
        self.pwd = field("可留空", True)
        self.url = field("https://")
        self.notes = QPlainTextEdit()
        self.notes.setPlaceholderText("补充信息（可选）")
        self.notes.setMaximumHeight(78)
        row = layout(horizontal=True)
        for text, widget in (("名称", self.title), ("分类 · 可直接输入新名称", self.group)):
            col = layout(gap=6)
            col.addWidget(label(text, 13, MUTED))
            col.addWidget(widget)
            row.addLayout(col, 1)
        area.addLayout(row)
        for text, widget in (("账号", self.account), ("密码 / 卡号", self.pwd), ("网址", self.url)):
            if importing and widget is self.url:
                continue
            area.addWidget(label(text, 13, MUTED))
            row = layout(horizontal=True, gap=6)
            row.addWidget(widget, 1)
            if widget is self.pwd and not importing:
                row.addWidget(button("生成", "refresh", self.random, "outline"))
            area.addLayout(row)
        area.addWidget(label("备注", 13, MUTED))
        area.addWidget(self.notes)

    def random(self):
        if not self.pwd.text() or ask(self.pwd, "使用新生成的 20 位随机密码替换当前输入？"):
            self.pwd.setText(generate())

    def manual(self):
        self.automatic = False

    def suggest(self, name):
        if self.automatic:
            self.group.setCurrentText(classify(name, self.categories))
            self.automatic = True

    def load(self, item):
        self.base = item
        self.title.setText(item.title)
        self.group.setCurrentText(item.category)
        self.account.setText(item.account)
        self.pwd.setText(item.password)
        if self.pwd.echoMode() != QLineEdit.Password:
            self.pwd.actions()[0].trigger()
        self.url.setText(item.url)
        self.notes.setPlainText(item.notes)
        self.automatic = not item.uid and item.category in (ROOT, classify(item.title, self.categories))

    def value(self):
        return replace(self.base, title=self.title.text().strip(), account=self.account.text(),
                       password=self.pwd.text(), notes=self.notes.toPlainText(),
                       category=self.group.currentText().strip() or ROOT, url=self.url.text().strip())


def valid(e):
    if e.private:
        return bool(e.title and e.notes.strip())
    return bool(e.title and (e.account or e.password or e.notes.strip() or e.url))


class NoteForm:
    def __init__(self, area, categories):
        self.title = field("例如：备用码、授权信息、个人备忘")
        self.group = ComboBox()
        self.group.setEditable(True)
        self.group.setInsertPolicy(QComboBox.NoInsert)
        self.group.addItems(list(dict.fromkeys([*categories, *RULES])))
        self.group.setMinimumWidth(130)
        self.group.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        row = layout(horizontal=True)
        for text, widget, stretch in (("笔记标题",self.title,3), ("分类",self.group,2)):
            col = layout(gap=6)
            col.addWidget(label(text,13,MUTED))
            col.addWidget(widget)
            row.addLayout(col,stretch)
        area.addLayout(row)
        top = layout(horizontal=True)
        top.addWidget(label("私密内容",14,TEAL,True))
        top.addStretch()
        self.toggle_btn = button("查看和编辑","eye",self.toggle)
        top.addWidget(self.toggle_btn)
        area.addLayout(top)
        self.cover = panel("card")
        self.cover.setMinimumHeight(184)
        cover = layout(self.cover, margin=12)
        cover.addStretch()
        cover.addWidget(label("••••   ••••   ••••",20,TEAL,True),0,Qt.AlignCenter)
        self.info = label("",13,MUTED)
        cover.addWidget(self.info,0,Qt.AlignCenter)
        cover.addStretch()
        area.addWidget(self.cover,1)
        self.notes = QPlainTextEdit()
        self.notes.setMinimumHeight(184)
        self.notes.setPlaceholderText("输入任意格式的文字。备用码建议每行一条，方便单独复制。")
        area.addWidget(self.notes,1)
        area.addWidget(label("正文不会出现在搜索结果中。标题可见，请勿把密钥填入标题。",12,MUTED,wrap=True))

    def show_content(self, visible):
        self.notes.setVisible(visible)
        self.cover.setVisible(not visible)
        self.info.setText(f"已隐藏 {self.notes.blockCount()} 行内容")
        self.toggle_btn.setText("隐藏内容" if visible else "查看和编辑")
        self.toggle_btn.setIcon(icon("hide" if visible else "eye"))

    def toggle(self):
        self.show_content(self.notes.isHidden())

    def load(self,item):
        self.base = item
        self.title.setText(item.title)
        self.group.setCurrentText(item.category)
        self.notes.setPlainText(item.notes)
        self.show_content(not item.notes)

    def value(self):
        return replace(self.base, title=self.title.text().strip(), notes=self.notes.toPlainText(),
                       category=self.group.currentText().strip() or ROOT)


class Editor(QDialog):
    def __init__(self, parent, item):
        super().__init__(parent)
        self.source_uid=item.uid
        self.setWindowTitle(("编辑" if item.uid else "新建")+("私密笔记" if item.private else "条目"))
        self.setMinimumWidth(500)
        box = layout(self, margin=26, gap=9)
        header = layout(horizontal=True)
        header.addWidget(label(self.windowTitle(), 21, bold=True))
        header.addStretch()
        self.brand = item.brand
        self.icon_btn = button("更换图标", callback=self.pick_icon, mode="outline")
        self.icon_btn.setIconSize(QSize(30,30))
        header.addWidget(self.icon_btn)
        box.addLayout(header)
        box.addSpacing(7)
        self.form = (NoteForm if item.private else Form)(box, parent.vault.categories)
        self.form.load(item)
        self.form.title.textChanged.connect(self.preview_icon)
        self.form.group.currentTextChanged.connect(self.preview_icon)
        if not item.private:
            self.form.url.textChanged.connect(self.preview_icon)
        self.preview_icon()
        self.star = QCheckBox("加入收藏")
        self.star.setChecked(item.favorite)
        row = layout(horizontal=True)
        row.addWidget(self.star)
        row.addStretch()
        row.addWidget(button("取消", callback=self.reject))
        row.addWidget(button("保存", "check", self.save, "primary"))
        box.addSpacing(6)
        box.addLayout(row)

    def preview_icon(self):
        self.icon_btn.setIcon(QIcon(tile(key_for(replace(self.form.value(),brand=self.brand)))))

    def pick_icon(self):
        auto = key_for(replace(self.form.value(),brand=""))
        picker = Picker(self,self.brand,auto,suggestion(self.form.value()))
        if picker.exec():
            self.brand = picker.choice
            self.preview_icon()
        picker.deleteLater()

    def save(self):
        e = replace(self.form.value(), favorite=self.star.isChecked(), brand=self.brand)
        if not valid(e):
            return warn(self, "请填写名称，并至少填写一项内容。")
        if self.parent().commit([e]):
            self.result_item = e
            self.accept()


class Source(QDialog):
    def __init__(self, parent):
        super().__init__(parent)
        self.setWindowTitle("从记事本导入")
        self.resize(635, 487)
        box = layout(self, margin=26, gap=14)
        box.addWidget(label("导入记事本", 22, bold=True))
        box.addWidget(label("选择 TXT 文件或粘贴文字。原文件保持不变，下一步可核对匹配结果。", 13, MUTED))
        self.text = QPlainTextEdit()
        self.text.setPlaceholderText("示例\n\n视频网站账号：example@sample.com\n视频网站密码：示例密码\n\n电脑密码：示例密码")
        box.addWidget(self.text)
        row = layout(horizontal=True)
        row.addWidget(button("读取 TXT", "folder", self.read, "outline"))
        row.addStretch()
        row.addWidget(button("取消", callback=self.reject))
        row.addWidget(button("识别并预览", "arrow", self.review, "primary"))
        box.addLayout(row)

    def read(self):
        path, _ = QFileDialog.getOpenFileName(self, "读取记事本", "", "文本文件 (*.txt *.log);;所有文件 (*)",
                                              options=QFileDialog.DontUseNativeDialog)
        if path and self.parent().vault:
            try:
                with Path(path).open("rb") as f:
                    data = f.read(2_000_001)
                if len(data) > 2_000_000:
                    return warn(self, "请将文本分成不超过 2 MB 的文件导入。")
                self.text.setPlainText(decode(data))
            except (OSError, UnicodeError):
                warn(self, "无法读取文件，请另存为 UTF-8 文本后重试。")

    def review(self):
        body = self.text.toPlainText()
        if not body.strip():
            return warn(self, "请先选择文件或粘贴文字。")
        if any(len(x) > 32000 for x in body.splitlines()) or len(body) > 2_000_000:
            return warn(self, "输入过长，请分批导入，每行最多 32,000 个字符。")
        self.drafts = parse(body, self.parent().vault.categories)
        self.accept()


class ReviewRow(QStyledItemDelegate):
    def paint(self, painter, option, index):
        super().paint(painter, option, index)
        opt = QStyleOptionViewItem(option)
        self.initStyleOption(opt, index)
        if opt.checkState == Qt.Checked:
            rect = opt.widget.style().subElementRect(QStyle.SE_ItemViewItemCheckIndicator,opt,opt.widget)
            icon("check","white").paint(painter,rect)


class Review(QDialog):
    def __init__(self, parent, drafts):
        super().__init__(parent)
        self.setWindowTitle("核对导入")
        self.resize(954, 705)
        self.drafts = drafts
        self.removals = []
        self.current = -1
        self.existing = {e.identity() for e in parent.vault.entries if not e.trash}
        self.categories = parent.vault.categories
        self.count = 0
        outer = layout(self, gap=0)
        head = layout(horizontal=True, margin=(24,17,24,14))
        head.addWidget(label("核对导入", 21, bold=True))
        head.addStretch()
        self.summary = label("", 14, TEAL, True)
        head.addWidget(self.summary)
        outer.addLayout(head)
        outer.addWidget(panel("line"))
        sides = layout(horizontal=True, gap=0)
        outer.addLayout(sides, 1)
        left = panel("mid")
        left.setFixedWidth(334)
        side = layout(left, margin=16, gap=6)
        self.next_btn = button("下一个待确认", "arrow", self.next_pending, "outline")
        side.addWidget(self.next_btn)
        actions = layout(horizontal=True, gap=2)
        self.select_btn = button("全选未识别", callback=self.select_unknown,
                                 tip="只勾选尚未填写的未识别行，不包括独立密码、卡号和已跳过项")
        actions.addWidget(self.select_btn)
        actions.addStretch()
        self.delete_btn = button("删除所选", "trash", self.delete_checked, "danger")
        actions.addWidget(self.delete_btn)
        side.addLayout(actions)
        self.list = QListWidget()
        self.list.setItemDelegate(ReviewRow(self.list))
        self.list.setStyleSheet("""
            QListWidget::indicator {width:14px;height:14px;border:1px solid #9abbb1;border-radius:4px;background:white;}
            QListWidget::indicator:checked {background:#08796b;border:1px solid #08796b;}
        """)
        self.list.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.list.currentRowChanged.connect(self.load)
        self.list.itemChanged.connect(self.update_selection)
        side.addWidget(self.list, 1)
        self.note_btn = button("转为私密笔记", "file", self.make_note, "outline",
                               "把勾选的多行原文按行号合并。未勾选时使用当前项。")
        side.addWidget(self.note_btn)
        self.undo_btn = button("撤销删除", "refresh", self.undo_delete, "outline")
        side.addWidget(self.undo_btn)
        self.skip_all = button("跳过剩余待确认项", callback=self.skip_pending)
        side.addWidget(self.skip_all)
        sides.addWidget(left)
        self.editor = panel()
        area = layout(self.editor, margin=(24,14,24,14), gap=7)
        sides.addWidget(self.editor, 1)
        self.empty = label("本次导入已清空，可撤销删除或取消导入。", 15, MUTED)
        self.empty.setAlignment(Qt.AlignCenter)
        sides.addWidget(self.empty, 1)
        bar = layout(horizontal=True, gap=4)
        self.reason = label("", 13, "#996022", True, True)
        bar.addWidget(self.reason, 1)
        self.reveal = button("", "eye", self.toggle, tip="显示或隐藏原文")
        self.reveal.setCheckable(True)
        bar.addWidget(self.reveal)
        self.split_btn = button("拆分", callback=self.split)
        bar.addWidget(self.split_btn)
        self.merge_btn = button("合并到…", callback=self.merge, mode="outline")
        bar.addWidget(self.merge_btn)
        area.addLayout(bar)
        self.normal_panel = panel()
        area.addWidget(self.normal_panel,1)
        area_normal = layout(self.normal_panel,gap=7)
        self.raw = QPlainTextEdit()
        self.raw.setReadOnly(True)
        self.raw.setFixedHeight(75)
        area_normal.addWidget(self.raw)
        self.assign = panel()
        row = layout(self.assign, horizontal=True, gap=4)
        row.addWidget(label("原文填入", 13, MUTED))
        for name in ["名称", "账号", "密码", "备注"]:
            row.addWidget(button(name, callback=lambda n=name: self.assign_to(n)))
        row.addStretch()
        area_normal.addWidget(self.assign)
        self.standard = Form(area_normal, self.categories, True)
        area_normal.addStretch()
        self.note_panel = panel()
        area.addWidget(self.note_panel,1)
        self.note_form = NoteForm(layout(self.note_panel, gap=10), self.categories)
        row = layout(horizontal=True)
        self.skip_btn = button("跳过此项", callback=self.skip)
        row.addWidget(self.skip_btn)
        row.addWidget(button("删除此项", "trash", lambda: self.remove_rows([self.current]), "danger"))
        row.addStretch()
        row.addWidget(button("确认此项", "check", self.confirm, "outline"))
        area.addLayout(row)
        outer.addWidget(panel("line"))
        footer = layout(horizontal=True, margin=(24,12,24,12))
        footer.addWidget(label("完全重复的条目会自动略过，同名不同内容会分别保留。", 12, MUTED))
        footer.addStretch()
        footer.addWidget(button("取消", callback=self.reject))
        self.import_btn = button("加密导入", "import", self.finish, "primary")
        footer.addWidget(self.import_btn)
        outer.addLayout(footer)
        self.rebuild(next((i for i,d in enumerate(drafts) if d.reason),0))

    def rebuild(self, idx):
        self.current = -1
        self.list.clear()
        self.editor.setVisible(bool(self.drafts))
        self.empty.setVisible(not self.drafts)
        self.import_btn.setEnabled(bool(self.drafts))
        self.note_btn.setEnabled(bool(self.drafts))
        self.undo_btn.setVisible(bool(self.removals))
        for d in self.drafts:
            item = QListWidgetItem()
            item.setCheckState(Qt.Unchecked)
            item.setSizeHint(QSize(262, 41))
            self.list.addItem(item)
        self.update_rows()
        self.update_selection()
        if self.drafts:
            self.list.setCurrentRow(min(idx, len(self.drafts)-1))
            self.list.scrollToItem(self.list.currentItem())

    def checked_rows(self):
        return [i for i in range(self.list.count()) if self.list.item(i).checkState()==Qt.Checked]

    def update_selection(self):
        count = len(self.checked_rows())
        self.select_btn.setText("清空勾选" if count else "全选未识别")
        self.select_btn.setToolTip("取消所有勾选" if count else "只选未填写的未识别行，保留独立密码、卡号和笔记。")
        self.delete_btn.setEnabled(bool(count))
        self.delete_btn.setText(f"删除所选 ({count})" if count else "删除所选")
        self.note_btn.setText(f"合为一条私密笔记 ({count} 项)" if count>1 else "转为私密笔记")

    def make_note(self):
        self.store()
        rows = self.checked_rows() or [self.current]
        chosen = [self.drafts[i] for i in rows]
        if len(rows)==1 and chosen[0].entry.private:
            self.list.setCurrentRow(rows[0])
            return
        if any(d.entry.account or d.entry.password or d.skip for d in chosen):
            return warn(self, "请只选择未识别的原文或已有笔记。账号、密码和已跳过项请先取消勾选。")
        lines = [line for d in chosen for line in d.lines]
        if not ask(self, f"按原始行号把 {len(lines)} 行原文整理为一条私密笔记？\n将重新读取这些行的原文，所选项的手动修改会重置。"):
            return
        title = next((d.entry.title for d in chosen if d.entry.private),"")
        self.drafts[rows[0]] = as_note(lines, self.categories, title)
        for i in reversed(rows[1:]):
            self.drafts.pop(i)
        self.removals.clear()
        self.rebuild(rows[0])

    def select_unknown(self):
        self.store()
        clear = bool(self.checked_rows())
        with QSignalBlocker(self.list):
            for i, d in enumerate(self.drafts):
                e = d.entry
                eligible = (d.reason and not d.skip and len(d.lines)==1 and d.lines[0].kind=="unknown"
                            and not e.private and not any((e.title, e.account, e.password, e.notes, e.category!=ROOT)))
                self.list.item(i).setCheckState(Qt.Checked if eligible and not clear else Qt.Unchecked)
        self.update_selection()
        if not clear and not self.checked_rows():
            warn(self, "没有未填写的未识别行。可直接勾选需要处理的条目。")

    def delete_checked(self):
        self.remove_rows(self.checked_rows())

    def remove_rows(self, rows):
        if not rows or self.current < 0:
            return
        self.store()
        selected = set(rows)
        ready = sum(not self.drafts[i].reason and not self.drafts[i].skip for i in rows)
        detail = f"其中含 {ready} 项已就绪的记录。\n" if ready else ""
        target = f"第 {self.drafts[rows[0]].lines[0].number} 行对应的条目" if len(rows)==1 else f"所选的 {len(rows)} 项"
        if not ask(self, f"从本次导入中删除{target}？\n{detail}原始文本和密码库不会改变。"):
            return
        self.removals.append(([(i,self.drafts[i]) for i in sorted(selected)], self.current))
        index = self.current - sum(i < self.current for i in selected)
        self.drafts[:] = [d for i,d in enumerate(self.drafts) if i not in selected]
        self.rebuild(index)

    def undo_delete(self):
        if self.removals:
            self.store()
            deleted, index = self.removals.pop()
            for i, d in deleted:
                self.drafts.insert(i, d)
            self.rebuild(index)

    def update_rows(self):
        blocker = QSignalBlocker(self.list)
        pending = 0
        for i, d in enumerate(self.drafts):
            if d.skip:
                state, color = "已跳过", MUTED
            elif d.reason:
                state, color = "待确认", "#b06619"
                pending += 1
            else:
                state, color = "已就绪", TEAL
            item = self.list.item(i)
            kind = "笔记 · " if d.entry.private else ""
            item.setText(f" {state}   {kind}{d.entry.title or '未识别'}  ·  第 {d.lines[0].number} 行")
            item.setForeground(QColor(color))
        self.summary.setText(f"共 {len(self.drafts)} 项     ·     {pending} 待确认     ·     {sum(d.skip for d in self.drafts)} 已跳过")
        self.next_btn.setEnabled(bool(pending))
        self.skip_all.setEnabled(bool(pending))
        self.select_btn.setEnabled(bool(self.drafts))

    def store(self):
        if self.current >= 0:
            d = self.drafts[self.current]
            d.entry = self.form.value()
            if not valid(d.entry) and not d.reason:
                d.reason = "请补全名称和内容"
            self.update_rows()

    def load(self, idx):
        if idx < 0:
            return
        self.store()
        self.current = idx
        d = self.drafts[idx]
        private = d.entry.private
        self.normal_panel.setVisible(not private)
        self.note_panel.setVisible(private)
        self.form = self.note_form if private else self.standard
        self.merge_btn.setVisible(not private)
        self.reveal.setVisible(not private)
        self.form.load(d.entry)
        ready = "已就绪 · 私密笔记" if private else "已就绪 · 请核对账号和密码"
        self.reason.setText("此项将跳过" if d.skip else d.reason or ready)
        self.reveal.setChecked(False)
        self.toggle()
        self.assign.setVisible(len(d.lines)==1 and d.lines[0].kind == "unknown")
        self.split_btn.setVisible(private or len(d.lines)>1)
        self.split_btn.setText("还原为普通行" if private else "拆分")
        self.skip_btn.setText("取消跳过" if d.skip else "跳过此项")

    def toggle(self):
        visible = self.reveal.isChecked()
        self.reveal.setIcon(icon("hide" if visible else "eye"))
        self.raw.setPlainText("\n".join(f"第 {x.number} 行    " + (x.raw if visible else "••••••••••    点击眼睛查看原文")
                                        for x in self.drafts[self.current].lines))

    def assign_to(self, name):
        raw = self.raw.textCursor().selectedText() if self.reveal.isChecked() else ""
        raw = raw or self.drafts[self.current].lines[0].raw
        if name == "备注":
            self.form.notes.appendPlainText(raw)
        else:
            w = {"名称":self.form.title,"账号":self.form.account,"密码":self.form.pwd}[name]
            w.setText(raw)
            if name == "名称":
                self.form.suggest(raw)

    def next_pending(self):
        self.store()
        for step in range(1,len(self.drafts)+1):
            i = (self.current+step)%len(self.drafts)
            d = self.drafts[i]
            if d.reason and not d.skip:
                self.list.setCurrentRow(i)
                return
        self.load(self.current)

    def confirm(self):
        self.store()
        d = self.drafts[self.current]
        if not valid(d.entry):
            if d.entry.private:
                return warn(self, "请填写笔记标题和正文。")
            return warn(self, "请填写名称，并至少填写账号、密码或备注中的一项。")
        d.reason, d.skip = "", False
        self.list.item(self.current).setCheckState(Qt.Unchecked)
        self.next_pending()

    def skip(self):
        d = self.drafts[self.current]
        d.skip = not d.skip
        self.list.item(self.current).setCheckState(Qt.Unchecked)
        if d.skip:
            self.next_pending()
        else:
            self.load(self.current)

    def skip_pending(self):
        self.store()
        if ask(self, "跳过所有尚未确认的内容？原始文本不会被修改。"):
            for i,d in enumerate(self.drafts):
                if d.reason:
                    d.skip = True
                    self.list.item(i).setCheckState(Qt.Unchecked)
            self.load(self.current)

    def split(self):
        if ask(self, "按原始行重新拆分此项？本项手动修改的内容会重置。"):
            self.removals.clear()
            i = self.current
            self.drafts[i:i+1] = [draft([x], self.categories) for x in self.drafts[i].lines]
            self.rebuild(i)

    def merge(self):
        self.store()
        i = self.current
        source = self.drafts[i]
        if not any((source.entry.account, source.entry.password, source.entry.notes)):
            return warn(self, "请先把原文填入账号、密码或备注。")
        choices = {f"第 {d.lines[0].number} 行    {d.entry.title or '未命名'}    {d.entry.account[:22]}":j
                   for j,d in enumerate(self.drafts) if j!=i and not d.skip and not d.entry.private}
        if not choices:
            return warn(self, "没有其他可合并的条目。")
        value, ok = QInputDialog.getItem(self, "手动匹配", "与哪个条目合并？将沿用目标条目的名称。", list(choices), 0, False)
        if ok:
            j = choices[value]
            try:
                self.drafts[j] = combine(self.drafts[j], source)
            except ValueError:
                return warn(self, "两个条目的账号或密码存在冲突。请先拆分或手动编辑。")
            self.removals.clear()
            self.drafts.pop(i)
            self.rebuild(j - (j>i))

    def finish(self):
        self.store()
        seen = self.existing.copy()
        batch = []
        for i,d in enumerate(self.drafts):
            if d.skip:
                continue
            if d.reason:
                self.list.setCurrentRow(i)
                return warn(self, "仍有待确认的内容，请手动匹配、确认单独保存或跳过。")
            if d.entry.identity() not in seen:
                batch.append(replace(d.entry))
                seen.add(d.entry.identity())
        if not batch:
            return warn(self, "没有新条目。所选内容已存在或已跳过。")
        if self.parent().commit(batch):
            self.count = len(batch)
            self.accept()


