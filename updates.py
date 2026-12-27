"""Opt-in, asynchronous Windows updates. No vault data or telemetry is sent."""
import os
from pathlib import Path
import sys
import tempfile
import time

from PySide6.QtCore import QObject, QTimer, QUrl, Signal
from PySide6.QtNetwork import QNetworkAccessManager, QNetworkRequest, QNetworkReply
from release_info import ASSET, BASE, VERSION, verify_binary, verify_manifest, version_parts

HOSTS={"github.com","objects.githubusercontent.com","release-assets.githubusercontent.com"}


def install(target,manifest,binary):
    """Use only the path of the running application. Never execute downloaded scripts."""
    verify_binary(manifest,binary)
    if target.is_symlink() or target.suffix.lower()!=".exe":
        raise ValueError("Not a portable executable")
    backup=target.with_name(f"{target.name}.{VERSION}.bak")
    if backup.exists():
        raise FileExistsError(backup)
    with tempfile.NamedTemporaryFile(dir=target.parent,delete=False,suffix=".tmp") as tmp:
        staged=Path(tmp.name)
    try:
        with staged.open("wb") as f:
            f.write(binary)
            f.flush()
            os.fsync(f.fileno())
        verify_binary(manifest,staged.read_bytes())
        target.rename(backup)
        try:
            staged.rename(target)
        except OSError:
            backup.rename(target)
            raise
    finally:
        staged.unlink(missing_ok=True)


class Updates(QObject):
    changed=Signal(str)

    def __init__(self,owner,settings):
        super().__init__(owner)
        self.settings=settings
        self.ready=None
        self.manager=None
        self.active=None
        self.status="当前版本 "+VERSION
        self.enabled=settings.value("autoUpdate",False,type=bool)
        self.portable=bool(getattr(sys,"frozen",False)) and sys.platform=="win32"
        self.timer=QTimer(self,interval=3600000)
        self.timer.timeout.connect(self.schedule)
        self.timer.start()
        QTimer.singleShot(2000,self.schedule)

    def show_status(self,message):
        self.status=message
        self.changed.emit(message)

    def enable(self,value):
        self.enabled=value
        self.settings.setValue("autoUpdate",value)
        if value:
            self.schedule()
        else:
            self.stop()
            self.show_status("自动更新已关闭")

    def schedule(self):
        if self.enabled and self.portable:
            last=self.settings.value("updateCheck",0,type=int)
            if not 0<=time.time()-last<86400:
                self.check()

    def check(self):
        if self.active is not None or self.ready:
            return
        self.show_status("正在检查更新…")
        self.settings.setValue("updateCheck",int(time.time()))
        if self.manager is None:
            self.manager=QNetworkAccessManager(self)
        self.fetch(QUrl(BASE+"/latest/download/update.json"),4096,self.inspect)

    def fetch(self,url,limit,complete,redirects=4):
        if (url.scheme()!="https" or url.host() not in HOSTS or url.userInfo()
                or url.port(-1) not in (-1,443) or redirects<0):
            self.show_status("更新地址无效，已停止")
            return
        req=QNetworkRequest(url)
        attr=QNetworkRequest.Attribute
        req.setAttribute(attr.RedirectPolicyAttribute,QNetworkRequest.RedirectPolicy.ManualRedirectPolicy)
        for name in (attr.CookieLoadControlAttribute,attr.CookieSaveControlAttribute,attr.AuthenticationReuseAttribute):
            req.setAttribute(name,QNetworkRequest.LoadControl.Manual)
        req.setTransferTimeout(30000)
        req.setRawHeader(b"User-Agent",b"QingyuVault-Updates")
        reply=self.manager.get(req)
        self.active=reply
        reply.setReadBufferSize(limit+1)
        def on_data():
            if reply.bytesAvailable()>limit:
                reply.abort()
        def on_done():
            reply.deleteLater()
            if self.active is not reply:
                return
            self.active=None
            location=reply.attribute(attr.RedirectionTargetAttribute)
            if location:
                self.fetch(url.resolved(location),limit,complete,redirects-1)
                return
            if (reply.error()!=QNetworkReply.NetworkError.NoError or
                    reply.attribute(attr.HttpStatusCodeAttribute)!=200 or reply.bytesAvailable()>limit):
                self.show_status("未能获取更新，请检查网络或稍后再试")
                return
            try:
                complete(bytes(reply.readAll()))
            except Exception:
                self.ready=None
                self.show_status("更新验证失败，已保留当前版本")
        reply.readyRead.connect(on_data)
        reply.finished.connect(on_done)

    def inspect(self,raw):
        meta=verify_manifest(raw)
        version=meta["version"]
        if version_parts(version)<=version_parts(VERSION):
            self.show_status(f"已是最新版本 {VERSION}")
        elif not self.portable:
            self.show_status(f"发现版本 {version}，请从 GitHub Releases 下载")
        else:
            self.show_status(f"正在下载 {version}…")
            def downloaded(binary):
                verify_binary(raw,binary)
                self.ready=(raw,binary)
                self.show_status(f"{version} 已验证，正常退出时安装，下次启动生效")
            self.fetch(QUrl(f"{BASE}/download/v{version}/{ASSET}"),meta["size"],downloaded)

    def stop(self):
        reply,self.active=self.active,None
        if reply is not None:
            reply.abort()
        self.ready=None

    def finish(self):
        if self.portable and self.ready:
            install(Path(sys.executable),*self.ready)
        self.stop()

