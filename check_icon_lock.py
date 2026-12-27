"""Offline regression tests for locking, in-flight icon jobs and review recovery."""
from pathlib import Path
import tempfile
import time
from unittest.mock import patch

from PySide6.QtCore import Qt, QTimer, QEventLoop, QBuffer, QIODevice
from PySide6.QtWidgets import QApplication

from app import Window
from brands import tile
from icon_search import BatchIcons, IconSearch, Lookup, standard_png
from vault import Entry, Vault

app=QApplication([])
app.setQuitOnLastWindowClosed(False)
app.setStyle("Fusion")
key="example-test-only"
buf=QBuffer()
buf.open(QIODevice.WriteOnly)
tile("google").save(buf,"PNG")
png=standard_png(bytes(buf.data()))
assert png
requests=[]

def reply(worker,term,mode,limit=8):
    requests.append((term,mode))
    def send():
        worker.finished.emit([(term,"sample",png),("Other","sample",png)],"")
    QTimer.singleShot(15,worker,send)

def expire():
    w.last_input=time.monotonic()-w.timeout*60-1
    w.check_lock()

def unlock():
    w.master.setText(key)
    w.unlock()
    assert w.vault

def modal(open_dialog,action):
    errors=[]
    visited=[]
    def run():
        dialog=app.activeModalWidget()
        try:
            assert dialog is not None
            action(dialog)
            visited.append(True)
        except BaseException as exc:
            errors.append(exc)
            if dialog:
                dialog.reject()
    QTimer.singleShot(5,run)
    open_dialog()
    if errors:
        raise errors[0]
    assert visited

def resume(action):
    # Return via the same queued event as the real unlock action.
    loop=QEventLoop()
    errors=[]
    def run():
        dialog=app.activeModalWidget()
        try:
            assert dialog is not None
            action(dialog)
        except BaseException as exc:
            errors.append(exc)
            if dialog:
                dialog.reject()
        loop.quit()
    unlock()
    QTimer.singleShot(35,run)
    loop.exec()
    if errors:
        raise errors[0]

def await_finish(job):
    if job.finished:
        return
    loop=QEventLoop()
    def done():
        if job.finished:
            loop.quit()
    job.changed.connect(done)
    QTimer.singleShot(3000,loop,loop.quit)
    loop.exec()
    job.changed.disconnect(done)
    assert job.finished

def start(d):
    assert isinstance(d,BatchIcons)
    d.go.click()
    assert d.running
    expire()

with tempfile.TemporaryDirectory() as tmp,patch.object(Lookup,"start",reply):
    path=Path(tmp)/"icons.kdbx"
    items=[Entry("sample-"+str(n),"demo","not-for-search",url="https://"+host+"/local")
           for n,host in enumerate(["one.org","one.org","two.org"])]
    Vault.new(path,key).change(items)
    w=Window(path,config=Path(tmp)/"settings.ini")
    w.setAttribute(Qt.WA_DontShowOnScreen)
    w.show()
    unlock()
    original=path.read_bytes()
    modal(w.batch_icons,start)
    assert w.vault is None and w.icon_job and not w.icon_job.paused
    assert not any(isinstance(x,Entry) for x in vars(w.icon_job).values())
    assert not any(term in w.auth_hint.text() for term in ("one.org","two.org","sample"))
    await_finish(w.icon_job)
    assert requests==[("one.org",2),("two.org",2)]
    assert path.read_bytes()==original
    w.master.setText("wrong")
    w.unlock()
    assert w.vault is None and w.icon_job.finished
    def mark(d):
        assert d.review and len(d.results)==3
        d.check_all(False)
        d.table.cellWidget(0,3).setCurrentIndex(1)
        d.table.item(0,0).setCheckState(Qt.Checked)
        expire()
    resume(mark)
    assert not w.vault and w.icon_job
    def apply(d):
        assert d.review and d.selected()==[0]
        assert d.table.cellWidget(0,3).currentIndex()==1
        d.go.click()
    resume(apply)
    assert w.vault and not w.icon_job and len(requests)==2
    assert [x.uid for x in w.vault.entries if x.brand]==[items[0].uid]

    # Lock during a live request, then explicitly discard it on the lock screen.
    def manual(d):
        d.go.click()
        w.lock()
    modal(w.batch_icons,manual)
    assert w.icon_job.paused
    w.cancel_icons.click()
    assert w.icon_job is None
    unlock()
    def single():
        single=IconSearch(w,"Example",uid=items[1].uid)
        single.exec()
        single.deleteLater()
    modal(single,lambda d:(d.go.click(),expire()))
    await_finish(w.icon_job)
    def inspect(d):
        assert isinstance(d,IconSearch) and d.list.count()==2
        d.reject()
    resume(inspect)
    assert requests.count(("Example",0))==1

    # Resume while more queries are queued. A manual lock must pause before the next one.
    def pause_after_first(d):
        d.go.click()
        def hold():
            if d.job.done==1:
                d.job.changed.disconnect(hold)
                w.lock()
        d.job.changed.connect(hold)
    requests.clear()
    modal(w.batch_icons,pause_after_first)
    assert w.icon_job.paused and w.icon_job.done==1 and len(requests)==1
    def continue_job(d):
        if not d.review:
            await_finish(d.job)
        assert d.review and len(d.results)==2
        d.reject()
    resume(continue_job)
    assert requests==[("one.org",2),("two.org",2)]

    # Unlock with an idle-lock search still running, without restarting the request.
    requests.clear()
    modal(w.batch_icons,start)
    resume(continue_job)
    assert requests==[("one.org",2),("two.org",2)]

    # A different vault must never inherit the pending search.
    modal(w.batch_icons,start)
    other=Path(tmp)/"other.kdbx"
    Vault.new(other,key)
    w.path=other
    unlock()
    app.processEvents()
    assert not w.icon_job and not app.activeModalWidget()
    w.close()
print("Icon lock/review recovery PASS")
