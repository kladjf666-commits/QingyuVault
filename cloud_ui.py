"""Windows integration. WebDAV only sees ciphertext and an app-specific credential."""
from datetime import datetime
from hashlib import sha256
import io
import json
from pathlib import Path
import secrets
import time

from PySide6.QtCore import QObject, QThreadPool, QTimer, Signal, Qt
from PySide6.QtWidgets import QApplication, QCheckBox, QDialog, QFileDialog, QInputDialog, QLineEdit, QMessageBox
from pykeepass import PyKeePass
from win32ctypes.pywin32 import win32cred

from design import label, field, layout, button, panel, INK, MUTED, TEAL
from dialogs import warn
from nutstore import Account, EncryptedSnapshot, SyncError, sync
from vault import Vault, write_file, read


def digest(value):
    return sha256(value.encode("utf-8")).hexdigest()


def target(v):
    return "QingyuVault/Nutstore/" + digest(str(v.path.resolve()).casefold()+"\n"+v.root_id)


def slot(v,a):
    return "nutstore/"+digest(target(v)+"\n"+a.user+"\n"+a.folder)


def saved(v):
    if not v:
        return None
    try:
        raw=win32cred.CredRead(target(v),win32cred.CRED_TYPE_GENERIC)["CredentialBlob"]
        return Account(*json.loads(raw.decode("utf-16-le")),auto=True)
    except Exception:
        return None


def forget(v):
    try:
        win32cred.CredDelete(target(v),win32cred.CRED_TYPE_GENERIC)
    except Exception as e:
        if not e.args or e.args[0]!=1168:
            raise


def remember(v,a):
    if not a.auto:
        forget(v)
        return
    win32cred.CredWrite(dict(Type=win32cred.CRED_TYPE_GENERIC,TargetName=target(v),
        CredentialBlob=json.dumps([a.user,a.password,a.name]),UserName="QingyuVault",
        Persist=win32cred.CRED_PERSIST_LOCAL_MACHINE))


def verify(data,path,master,expected=None):
    try:
        v=Vault(path,data,PyKeePass(io.BytesIO(data),password=master))
    except Exception:
        raise SyncError("无法验证云端库，请核对密码库主密码。") from None
    if expected and v.root_id!=expected:
        raise SyncError("这是另一个密码库。请锁定后从坚果云另存下载。")
    return v


def replace_with_backup(old,new):
    if read(old.path)!=old.data or old.root_id!=new.root_id:
        raise SyncError("本机文件已变更，已停止替换。")
    stamp=datetime.now().strftime("%Y%m%d-%H%M%S")
    backup=old.path.with_name(f"{old.path.stem}-同步前-{stamp}-{secrets.token_hex(2)}.kdbx")
    write_file(backup,old.data)
    write_file(old.path,new.data,old.data)
    return backup


class Cloud(QObject):
    finished=Signal(object)

    def __init__(self,owner):
        super().__init__(owner)
        self.w=owner
        self.session=0
        self.running=False
        self.download_started=0
        self.last=""
        self.btn=None
        self.delay=QTimer(self,singleShot=True,interval=4500)
        self.delay.timeout.connect(self.automatic)
        self.finished.connect(self.receive,Qt.QueuedConnection)

    def reset(self):
        self.session+=1
        self.running=False
        self.delay.stop()
        self.btn=None
        self.last=""

    def status(self,text,short):
        self.last=text
        if self.btn and self.w.vault:
            self.btn.setText("  "+short)
            self.btn.setToolTip(text)
        self.w.notice(text)

    def changed(self):
        if saved(self.w.vault):
            self.delay.start()
        elif self.btn:
            self.btn.setText("  坚果云同步")
            self.last="本机已修改，点击「立即同步」更新云端。"

    def automatic(self):
        v=self.w.vault
        account=saved(v)
        if account:
            if self.running or QApplication.activeModalWidget():
                self.delay.start()
            else:
                self.start(account,automatic=True)

    def show(self,download=False):
        if self.running:
            return self.w.notice("正在与坚果云同步，请稍候")
        w=self.w
        v=w.vault
        if download!=(v is None):
            return
        cached=saved(v)
        dialog=QDialog(w)
        dialog.setWindowTitle("坚果云同步")
        dialog.setFixedWidth(468)
        box=layout(dialog,margin=24,gap=10)
        box.addWidget(label("从坚果云下载" if download else "坚果云同步",22,INK,True))
        box.addWidget(label("后量子同步    /    ML-KEM-768 + X25519",12,TEAL,True))
        box.addWidget(label(self.last or "同步密钥由主密码自动解锁。每次上传都保留历史版本。",13,MUTED,wrap=True))
        box.addWidget(panel("line"))
        box.addWidget(label("请先升级所有设备。手动同步或下载会为旧版本创建加密副本，保留原件，旧客户端将无法继续同步。",13,MUTED,wrap=True))
        user=field("坚果云账号")
        token=field("留空使用已保存的应用密码" if cached else "坚果云应用密码",True)
        name=field("同步名")
        user.setText(cached.user if cached else "")
        name.setText(cached.name if cached else "main")
        box.addWidget(user)
        box.addWidget(token)
        box.addWidget(label("请在坚果云网页的「账户信息 → 安全选项 → 第三方应用管理」生成应用密码。请勿使用网页登录密码。",13,MUTED,wrap=True))
        box.addWidget(label("同步名  ·  请在两台设备上填写相同名称",13,INK,True))
        box.addWidget(name)
        master=field("密码库主密码，仅用于本机验证",True)
        if download:
            box.addWidget(master)
        else:
            box.addWidget(label("首次同步将上传加密库。新设备请在锁定页点「从坚果云下载」。",13,MUTED,wrap=True))
        auto=QCheckBox("在系统凭据管理器记住授权，解锁和保存时同步")
        auto.setChecked(bool(cached))
        box.addWidget(auto)
        error=label("",13,"#b04b34",wrap=True)
        box.addWidget(error)

        def go():
            uid=user.text().strip()
            secret=token.text() or (cached.password if cached and uid==cached.user else "")
            try:
                a=Account(uid,secret,name.text().strip(),auto.isChecked())
            except SyncError as exc:
                error.setText(str(exc))
                return
            dest=None
            if download:
                if not master.text():
                    return error.setText("请填写云端密码库主密码。")
                path,_=QFileDialog.getSaveFileName(dialog,"将加密库保存为新文件",
                    str(w.path.parent/"青屿-坚果云.kdbx"),"KDBX (*.kdbx)",options=QFileDialog.DontConfirmOverwrite)
                if not path:
                    return
                dest=Path(path)
                if dest.exists():
                    return error.setText("请选择新文件名，已有文件不会被覆盖。")
            if w.vault is not v or not dialog.isVisible():
                return
            dialog.accept()
            self.start(a,master=master.text(),dest=dest)

        def disconnect():
            if w.vault is v:
                try:
                    forget(v)
                except Exception:
                    return error.setText("未能删除授权，请检查 Windows 凭据管理器。")
                self.delay.stop()
                dialog.accept()
                self.status("本机授权已清除，云端文件保留","坚果云同步")
        row=layout(horizontal=True)
        if cached:
            row.addWidget(button("清除授权",callback=disconnect,mode="outline"))
        row.addStretch()
        row.addWidget(button("取消",callback=dialog.reject))
        row.addWidget(button("下载新库" if download else "立即同步","refresh",go,"primary"))
        box.addLayout(row)
        dialog.exec()
        master.clear()
        token.clear()
        dialog.deleteLater()

    def start(self,a,master="",dest=None,automatic=False,force=(),take=()):
        v=self.w.vault
        if self.running or (v is None)!=(dest is not None):
            return
        self.delay.stop()
        self.running=True
        if dest:
            self.download_started=time.monotonic()
        self.status("正在同步坚果云…","正在同步…")
        base=self.w.settings.value(slot(v,a),"") if v else ""
        generation=self.session
        def work():
            result=loaded=None
            error=""
            try:
                if v and read(v.path)!=v.data:
                    raise SyncError("本机文件已变更，请重新打开后再同步。")
                result=sync(a,EncryptedSnapshot(v) if v else None,base,force=force,take=take,
                            automatic=automatic,master=master,active=lambda: generation==self.session and self.w.vault is v)
                if result.data and generation==self.session:
                    password=master or (v.session.get() if v and v.session else None)
                    if password:
                        loaded=verify(result.data,dest or v.path,password,v.root_id if v else None)
            except SyncError as exc:
                error=str(exc)
            except Exception:
                error="同步未完成，请检查网络、应用密码和可用空间。"
            self.finished.emit((generation,v,a,dest,automatic,base,result,loaded,error))
        QThreadPool.globalInstance().start(work)

    def receive(self,info):
        generation,v,a,dest,automatic,base,result,loaded,error=info
        w=self.w
        if generation!=self.session:
            return
        self.running=False
        if error:
            return self.status(error,"同步暂停")
        if w.vault is not v or QApplication.activeModalWidget():
            if v and w.vault and result.action in ("push","same"):
                w.settings.setValue(slot(v,a),result.name)
            self.status("本机正在编辑，请稍后再次同步。","待同步")
            return
        if result.action=="conflict":
            if not base or not v:
                return self.status("云端已有不同版本，请从锁定页下载或在原设备处理冲突。","版本不同")
            self.status("本机和云端均有修改，已保留各版本。","处理冲突")
            if automatic:
                return
            box=QMessageBox(w)
            box.setWindowTitle("处理同步冲突")
            box.setText("请选择要继续使用的版本。发布本机会保留云端旧版，使用云端会先在本机保存备份。")
            keep=box.addButton("本机作为新版",QMessageBox.ActionRole)
            pull=box.addButton("使用云端",QMessageBox.ActionRole) if len(result.heads)==1 else None
            cancel=box.addButton("稍后处理",QMessageBox.RejectRole)
            box.setDefaultButton(cancel)
            box.exec()
            if generation==self.session and w.vault is v:
                if box.clickedButton()==keep:
                    self.start(a,force=result.heads)
                elif pull and box.clickedButton()==pull:
                    self.start(a,take=result.heads)
            return
        try:
            if result.action=="pull":
                if loaded is None:
                    if automatic:
                        return self.status("云端有更新，请点击同步或重新解锁。","有新版本")
                    key,ok=QInputDialog.getText(w,"验证云端版本","密码库主密码（仅在本机使用）",QLineEdit.Password)
                    if not ok or w.vault is not v or generation!=self.session:
                        return self.status("未替换本机版本","待同步")
                    loaded=verify(result.data,v.path,key,v.root_id)
                if dest:
                    write_file(dest,result.data)
                    active = w.isActiveWindow() and time.monotonic()-self.download_started < w.timeout*60
                    w.open_verified(loaded, enter=active)
                else:
                    replace_with_backup(v,loaded)
                    v.end_session()
                    w.vault=loaded
                    w.navigate("all")
                    w.refresh()
                v=loaded
            w.settings.setValue(slot(v,a),result.name)
            w.settings.sync()
        except SyncError as exc:
            return self.status(str(exc),"同步暂停")
        except Exception:
            return self.status("保存失败，请检查文件是否已被修改及目录权限。","同步暂停")
        try:
            remember(v,a)
        except Exception:
            return self.status("已同步，请检查 Windows 凭据管理器中的授权。","检查授权")
        download = "已下载并打开" if w.vault else "已下载，请解锁"
        text={"same":"两端版本一致","push":"已上传加密库","pull":"已下载，原文件已备份" if not dest else download}[result.action]
        self.status("坚果云 · "+text,"已同步")
