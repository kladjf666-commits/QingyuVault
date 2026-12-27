"""Run offline by default. --online exercises public Notion / github.com lookups only."""
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch
from PySide6.QtWidgets import QApplication
from PySide6.QtCore import Qt,QTimer,QEventLoop
from PySide6.QtTest import QTest

import app
from vault import Entry, Vault, custom_icons, PyKeePass
from brands import tile, key_for, Picker
from icon_search import *
from dialogs import Editor


a=QApplication([])
a.setStyle("Fusion")
a.setQuitOnLastWindowClosed(False)
folder=Path("checks")
folder.mkdir(exist_ok=True)

def shot(w,name):
    w.setAttribute(Qt.WA_DontShowOnScreen)
    w.show()
    a.processEvents()
    assert w.grab().save(str(folder/(name+".png")))

def wait_until(function,ms=45000):
    if function():
        return
    timer=QTimer()
    timer.setInterval(60)
    loop=QEventLoop()
    timer.timeout.connect(lambda:loop.quit() if function() else None)
    timeout=QTimer(singleShot=True)
    timeout.timeout.connect(loop.quit)
    timeout.start(ms)
    timer.start()
    loop.exec()
    timer.stop()
    assert function(),"timeout"


def fake(worker,term,mode,limit=8):
    found.append((term,mode))
    response=[(term,"示例发布者",demo)] if term!="未命名应用" else [("其他","演示",demo)]
    QTimer.singleShot(0,lambda:worker.finished.emit(response,""))


assert domain("github.com")=="github.com" and not domain("github.com/login?token=private")
assert not domain("10.0.0.1") and not domain("127.0.0.1") and not domain("host.local")
assert not clean("name@example.com",0) and not clean("13500000000",0)
assert not suggestion(Entry("个人",notes="demo",private=True))[0]
assert not suggestion(Entry("demo@private.example"))[0]
assert not suggestion(Entry("secretword",password="secretword"))[0]
assert suggestion(Entry("示例",url="https://github.com/example/login?q=1#node"))==("github.com",2)
assert not safe_art_url(QUrl("https://cdn.mzstatic.com.other.com/art"),"app")
assert not safe_art_url(QUrl("http://cdn.mzstatic.com/art"),"app")
assert standard_png(b"fake")==None
buffer=QBuffer()
buffer.open(QIODevice.WriteOnly)
tile("google").save(buffer,"PNG")
demo=standard_png(bytes(buffer.data()))
assert demo
found=[]
with tempfile.TemporaryDirectory(dir=folder) as temp:
    app.HOME=Path(temp).resolve()
    app.DEFAULT=app.HOME/"test.kdbx"
    w=app.Window()
    w.setAttribute(Qt.WA_DontShowOnScreen)
    w.show()
    w.master.setText("mock_master_2026")
    w.confirmation.setText(w.master.text())
    w.unlock()
    assert w.vault
    items=[Entry("Notion","demo-a","value-a"),Entry("Notion","demo-b","value-b"),
           Entry("开发平台","demo-c","value-c",url="https://github.com/login?test=mock"),
           Entry("未命名应用","demo-d","value-d"),Entry("私人记录",notes="仅供测试",private=True)]
    assert w.commit(items)
    w.navigate("all")
    old=w.vault.data
    single=IconSearch(w,"Notion")
    batch=BatchIcons(w,items)
    shot(batch,"batch-before")
    assert single.worker.manager is None and batch.worker.manager is None
    assert batch.selected()==[0,1,2,3]
    assert batch.query(2)==("github.com",2)
    assert w.vault.data==old
    with patch.object(Lookup,"start",fake):
        single.go.click()
        wait_until(lambda: single.list.count()>0)
        single.use.click()
        assert single.result_png==demo
        batch.go.click()
        wait_until(lambda:batch.review)
    assert len(found)==4 and found[1:]==[("Notion",0),("github.com",2),("未命名应用",0)]
    assert batch.selected()==[0,1,2]
    assert batch.table.cellWidget(0,1) is None and batch.table.cellWidget(0,3) is None
    assert w.vault.data==old
    shot(batch,"batch-after")
    batch.go.click()
    assert batch.count==3
    db=Vault.open(w.path,"mock_master_2026")
    assert len(custom_icons(PyKeePass(str(w.path),password="mock_master_2026")))==1
    for e in db.entries:
        assert e.identity()==next(i.identity() for i in items if i.uid==e.uid)
        assert (e.brand==demo)==(e.uid in {i.uid for i in items[:3]})
    w.refresh()
    e=next(e for e in db.entries if e.uid==items[1].uid)
    assert key_for(e)==demo
    edit=Editor(w,e)
    with patch.object(Picker,"exec",lambda picker:(picker.choose(""),True)[1]):
        edit.pick_icon()
        edit.save()
    assert next(v for v in w.vault.entries if v.uid==e.uid).brand==""
    assert next(v for v in w.vault.entries if v.uid==items[0].uid).brand==demo
    cancel=BatchIcons(w,items)
    with patch.object(Lookup,"start",lambda *args,**kwargs:None):
        cancel.go.click()
        assert cancel.running
        cancel.reject()
        assert not cancel.running
    if "--online" in sys.argv:
        online=IconSearch(w,"Notion")
        online.setAttribute(Qt.WA_DontShowOnScreen)
        online.show()
        online.go.click()
        wait_until(lambda: online.go.isEnabled())
        assert online.list.count()>0,online.info.text()
        shot(online,"online")
        print("App candidates",online.list.count())
        online.use.click()
        real=BatchIcons(w,items[:3])
        real.setAttribute(Qt.WA_DontShowOnScreen)
        real.show()
        real.go.click()
        wait_until(lambda:real.review)
        print("Batch results",len(real.results),"selected",real.selected())
        assert len(real.results)==3
        assert real.table.cellWidget(2,3) is None
        options=real.table.cellWidget(0,3)
        if options and options.count()>1:
            before=options.currentIndex()
            QTest.keyClick(options,Qt.Key_Down if before==0 else Qt.Key_Up)
            assert options.currentIndex()!=before
            options.setCurrentIndex(before)
        shot(real,"online-batch")
        real.check_all(True)
        real.go.click()
        assert real.count==3
        db=Vault.open(w.path,"mock_master_2026")
        assert all(isinstance(e.brand,bytes) for e in db.entries if e.uid in {i.uid for i in items[:3]})
        w.refresh()
        shot(w,"with-icons")
    w.close()
print("Icons PASS")

