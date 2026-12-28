import sys
from pathlib import Path
import tempfile
import os
import app
import dialogs
from brands import BRANDS, Picker, key_for, match, tile
from unittest.mock import patch
from PySide6.QtWidgets import QApplication, QDialog, QPushButton, QComboBox
from PySide6.QtGui import QPixmap, QPainter, QColor, QFont
from PySide6.QtCore import QTimer, QEvent, Qt
from PySide6.QtTest import QTest
from dialogs import Review, Editor
from importer import parse
from vault import Entry, Vault
from pq_ui import BackupDialog, RestoreDialog

application=QApplication([])
application.setStyle("Fusion")
application.setStyleSheet(app.STYLE)
application.setQuitOnLastWindowClosed(False)
folder=Path("checks")
folder.mkdir(exist_ok=True)
def snap(w,name):
    application.processEvents()
    assert w.grab().save(str(folder/(name+".png")))

with tempfile.TemporaryDirectory(dir=folder) as tmp:
    app.HOME = Path(tmp).resolve()
    app.DEFAULT = app.HOME / "青屿.kdbx"
    w=app.Window()
    w.setAttribute(Qt.WA_DontShowOnScreen); w.show()
    snap(w,"create")
    w.master.setText("mock_master_2026")
    w.confirmation.setText(w.master.text())
    for i in (1,2,0):
        w.switch_auth(i)
        assert w.master.text()==w.confirmation.text()=="mock_master_2026"
        if w.confirmation.echoMode().name!="Password":
            raise AssertionError
    w.unlock()
    assert w.vault, w.auth_error.text()
    snap(w,"empty")
    pq = BackupDialog(w, w)
    pq.show()
    assert not pq.save.isEnabled()
    with patch("pq_ui.QFileDialog.getOpenFileName", return_value=("", "")):
        pq.select()
    assert not pq.save.isEnabled()
    def generate_keys():
        dlg=application.activeModalWidget()
        for edit in dlg.findChildren(app.QLineEdit):
            edit.setText("synthetic recovery example")
        next(b for b in dlg.findChildren(QPushButton) if "选择目录" in b.text()).click()
    with patch("pq_ui.QFileDialog.getExistingDirectory", return_value=str(app.HOME)):
        QTimer.singleShot(0,generate_keys)
        pq.generate()
    assert pq.save.isEnabled()
    backup=app.HOME/"example.kdbx.age"
    with patch("pq_ui.QFileDialog.getSaveFileName", return_value=("", "")):
        pq.export()
    assert pq.isVisible() and not backup.exists()
    with patch("pq_ui.QFileDialog.getSaveFileName", return_value=(str(backup), "")):
        pq.export()
    assert backup.exists() and not pq.isVisible()
    restored=app.HOME/"recovered.kdbx"
    w.lock()
    def restore_keys():
        dlg=application.activeModalWidget()
        assert isinstance(dlg,RestoreDialog)
        with patch("pq_ui.QFileDialog.getOpenFileName", side_effect=[
                (str(backup), ""), (str(next(app.HOME.glob("*.agekey.age"))), "")]):
            dlg.select_backup()
            dlg.select_key()
        dlg.phrase.setText("synthetic recovery example")
        dlg.master.setText("mock_master_2026")
        with patch("pq_ui.QFileDialog.getSaveFileName", return_value=(str(restored), "")):
            QTest.keyClick(dlg.master, Qt.Key_Return)
        assert not dlg.phrase.text() and not dlg.master.text()
    QTimer.singleShot(0,restore_keys)
    w.restore_pq()
    assert w.vault and w.path==restored and w.file_lock.isLocked()
    assert restored.read_bytes()==w.vault.data
    w.close()
    w=app.Window()
    w.setAttribute(Qt.WA_DontShowOnScreen); w.show()
    assert w.path==restored and not w.creating and not w.master.text()
    if w.cloud:
        import cloud_ui
        from nutstore import Account, Result
        import time
        account=Account("test","synthetic")
        with patch.object(cloud_ui,"remember"), patch.object(cloud_ui,"saved",return_value=None):
            for case in ("background","expired","locked","active"):
                dest=app.HOME/(case+".kdbx")
                data=restored.read_bytes()
                loaded=cloud_ui.verify(data,dest,"mock_master_2026")
                result=Result("pull","synthetic",data)
                w.cloud.download_started=time.monotonic()-(3600 if case=="expired" else 0)
                generation=w.cloud.session
                w.cloud.running=True
                if case=="locked":
                    w.lock()
                with patch.object(w,"isActiveWindow",return_value=case!="background"):
                    w.cloud.receive((generation,None,account,dest,False,"",result,loaded,""))
                assert (w.vault is not None)==(case=="active")
                assert dest.exists()==(case!="locked")
            assert w.vault is loaded and w.file_lock.isLocked()
            w.lock()
    w.master.setText("wrong")
    QTest.keyClick(w.master,Qt.Key_Return)
    assert not w.vault
    w.master.setText("mock_master_2026")
    QTest.keyClick(w.master,Qt.Key_Return)
    assert w.vault and w.file_lock.isLocked()
    source = """视频网站账号：tester@example.com
视频网站密码：Mock:password
谷歌日区账号：example@gmail.com
谷歌密码：Abcd！

电脑密码：demo
Steam账号：mock_gamer
Steam密码：hello
随手记下的文本
GitHub账号：example
GitHub密码：GitDemo"""
    review=Review(w,parse(source))
    review.setAttribute(Qt.WA_DontShowOnScreen); review.show()
    snap(review,"review")
    review.confirm()
    review.assign_to("备注")
    review.form.title.setText("临时备注")
    review.confirm()
    review.finish()
    assert review.count == 6
    assert w.commit([Entry("Apple ID","example@test.com","test",notes="个人账号，用于登录平板电脑和手机。",category="网络服务",favorite=True)])
    w.refresh()
    snap(w,"main")
    w.star()
    w.search.setText("日区")
    assert len(w.items)==1 and w.selected.password=="Abcd！"
    if application.platformName()=="offscreen":
        # Never touch a user's system clipboard in tests.
        cb=application.clipboard()
        w.copy_current(True)
        assert cb.text()=="Abcd！" and w.clip_timer.interval()==30000
        w.clip_timer.timeout.emit()
        assert not cb.text()
        w.copy_current(False)
        assert cb.text()=="example@gmail.com"
        cb.setText("other app")
        w.clear_clipboard()
        assert cb.text()=="other app"
        cb.clear()
        w.toast.hide()
    w.reveal()
    w.hide_secret()
    w.search.clear()
    editor=Editor(w,w.selected)
    editor.setAttribute(Qt.WA_DontShowOnScreen); editor.show()
    snap(editor,"edit")
    editor.form.account.setText("updated")
    editor.save()
    w.refresh()
    assert w.selected.account=="updated"
    w.last_input-=301
    w.check_lock()
    assert not w.vault
    snap(w,"locked")
    for width,height in [(1366,768),(900,980),(900,620)]:
        w.resize(width,height)
        application.processEvents()
        assert w.master.width()>300 and w.master.isVisible()
        assert w.centralWidget().card.geometry().right()<width
        assert not w.grab().isNull()
    for i in (1,2,0):
        w.switch_auth(i)
        snap(w,"lock"+str(i))
        w.resize(900,620)
        application.processEvents()
        assert w.master.isVisible() and w.master.width()>290
        assert w.width()==900 and w.height()==620
    w.master.setText("mock_master_2026")
    w.unlock()
    assert w.vault and len(w.vault.entries)==7
    assert match("谷歌日区")=="google" and match("１６３ 邮箱")=="mail163"
    assert match("360安全卫士")=="qihoo" and match("4399游戏盒")=="games4399"
    assert match("测试","https://mail.google.com/inbox")=="gmail"
    assert match("谷歌","https://google.com.example.invalid/")==""
    assert match("123060")=="" and match("QQ邮箱")=="qqmail"
    assert all(not tile(k).isNull() for k in BRANDS)
    picker=Picker(w,"","rail")
    picker.setAttribute(Qt.WA_DontShowOnScreen)
    picker.show()
    snap(picker,"picker")
    picker.search.setText("12306")
    assert picker.grid.count()==1
    picker.choose(picker.grid.item(0).data(Qt.UserRole))
    assert picker.choice=="rail"
    demos=[Entry(t,"demo@example.org","fake",category="图标示例") for t in
           ("12306","163邮箱","360安全卫士","4399","Adobe ID","B站","QQ邮箱","微信")]
    assert w.commit(demos)
    w.navigate("group","图标示例")
    snap(w,"examples")
    for i in (1,2,0):
        def settings():
            dlg=application.activeModalWidget()
            combo=next(c for c in dlg.findChildren(QComboBox) if c.findText("指纹纹理")>=0)
            combo.setCurrentIndex(i)
            dlg.accept()
        QTimer.singleShot(0,settings)
        w.options()
        assert w.theme==i and w.category=="图标示例"
        assert w.settings.value("theme")==app.THEMES[i]
        snap(w,"library"+str(i))
    target=w.selected
    with patch.object(Picker,"exec",lambda dlg: (dlg.choose("github"),True)[1]):
        change=Editor(w,target)
        change.pick_icon()
        change.save()
    disk=Vault.open(w.path,"mock_master_2026")
    saved=next(e for e in disk.entries if e.uid==target.uid)
    assert saved.brand=="github" and key_for(saved)=="github"
    assert saved.identity()==target.identity()
    change=Editor(w,saved)
    change.brand=""
    change.save()
    assert key_for(next(e for e in w.vault.entries if e.uid==target.uid))=="rail"
    w.navigate("all")
    sample = """谷歌账号备用码（demo@example.org）
1234 5678
9876 5432
自定义第一行
自定义第二行
Google PIN：demo
笔记以外的内容
另一个账号：demo
另一个密码：demo"""
    r=Review(w,parse(sample))
    r.setAttribute(Qt.WA_DontShowOnScreen)
    r.show()
    with patch.object(dialogs,"ask",return_value=True) as ask, patch.object(dialogs,"warn",side_effect=AssertionError):
        assert len(r.drafts)==6 and r.drafts[0].entry.private
        assert len(r.drafts[0].lines)==3
        r.select_btn.click()
        assert r.checked_rows()==[1,2,4]
        snap(r,"selected")
        ask.return_value=False
        r.delete_btn.click()
        assert len(r.drafts)==6
        ask.return_value=True
        r.delete_btn.click()
        assert len(r.drafts)==3 and r.drafts[1].entry.title=="Google PIN"
        snap(r,"deleted")
        r.undo_btn.click()
        assert len(r.drafts)==6
        r.remove_rows([4])
        r.select_btn.click()
        assert r.checked_rows()==[1,2]
        r.note_btn.click()
        assert len(r.drafts)==4 and r.drafts[1].entry.notes=="自定义第一行\n自定义第二行"
        r.split()
        assert len(r.drafts)==5
        r.select_btn.click()
        r.make_note()
        r.form.title.setText("我的笔记")
        r.confirm()
        r.confirm()
        r.confirm()
        assert not any(d.reason for d in r.drafts)
        r.finish()
        assert r.count==4
        w.navigate("notes")
        assert len(w.items)==2
        w.search.setText("备用码")
        assert len(w.items)==1 and w.selected.title=="谷歌备用码"
        assert "1234" not in w.note_rows.item(1).text()
        w.toggle_note()
        assert "1234" in w.note_rows.item(1).text()
        w.hide_secret()
        assert "1234" not in w.note_rows.item(1).text()
        w.note_rows.setCurrentRow(1)
        with patch.object(w,"copy") as copy:
            w.copy_note_line()
            assert copy.call_args.args[0]=="1234 5678"
        w.search.clear()
        snap(w,"notes")
        w.search.setText("1234")
        assert not w.items
        w.search.clear()
        note_editor=Editor(w,Entry(private=True))
        note_editor.form.title.setText("测试笔记")
        note_editor.form.notes.setPlainText("第一行\n第二行")
        note_editor.save()
        assert sum(e.private for e in Vault.open(w.path,"mock_master_2026").entries)==3
        empty=Review(w,parse("未识别"))
        empty.remove_rows([0])
        assert not empty.drafts and not empty.import_btn.isEnabled()
        empty.undo_delete()
        assert len(empty.drafts)==1 and empty.current==0
    w.close()
    application.processEvents()
    print("UI PASS")

preview=QPixmap(1600,788)
preview.fill(QColor("#eef1f6"))
p=QPainter(preview)
p.setRenderHint(QPainter.SmoothPixmapTransform)
font=QFont("Microsoft YaHei UI")
font.setPixelSize(21)
font.setBold(True)
p.setFont(font)
for i,text in enumerate(app.THEMES):
    x=20+527*i
    p.setPen(QColor("#1c2b42"))
    p.drawText(x,40,f"0{i+1}    {text}")
    for prefix,y in [("lock",62),("library",420)]:
        pic=QPixmap(str(folder/(prefix+str(i)+".png")))
        p.drawPixmap(x,y,pic.scaledToWidth(506,Qt.SmoothTransformation))
p.end()
preview.save(str(folder/"themes.png"))


