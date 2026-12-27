"""User-approved icon lookups. Only public queries and results survive a vault lock."""
import json
import re
import unicodedata
from urllib.parse import urlsplit, urlencode
from dataclasses import replace
from collections import deque
import time

from PySide6.QtCore import (QObject, QTimer, QUrl, QBuffer, QIODevice, Qt, QSize, Signal)
from PySide6.QtGui import QIcon, QImageReader, QPixmap, QColor
from PySide6.QtNetwork import QNetworkAccessManager, QNetworkRequest, QNetworkReply
from PySide6.QtWidgets import (QDialog, QComboBox, QListWidget, QListWidgetItem, QLineEdit,
    QTableWidget, QTableWidgetItem, QHeaderView, QAbstractItemView, QProgressBar)
from design import layout, button, label, field, icon, MUTED, TEAL, ComboBox, tone

DOMAINS = re.compile(r"(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,24}")
NAME = re.compile(r"[\w\u3400-\u9fff][\w\u3400-\u9fff .+&'-]{0,47}")
MODES = ("应用 · 中国区", "应用 · 美国区", "网站域名")
TIP = "只发送下方确认的搜索词。应用名会发给 Apple，网站域名会发给 Google。请勿输入账号、密码或私人信息。"


def domain(value):
    host = value.strip().lower().rstrip(".")
    if (len(host)>180 or not DOMAINS.fullmatch(host)
            or host.endswith((".local",".home",".lan",".internal",".localhost",".test",".invalid",".example",".onion",".corp",".arpa"))):
        return ""
    return host


def clean(value,mode):
    value = unicodedata.normalize("NFKC",value).strip()
    if mode==2:
        return domain(value)
    if not NAME.fullmatch(value) or re.search(r"\d{7,}",value):
        return ""
    return value


def suggestion(entry):
    term,mode=propose(entry)
    if term and any(s and len(s)>=3 and s.casefold() in term.casefold() for s in (entry.account,entry.password)):
        return "",0
    return term,mode


def propose(entry):
    # Draw from the title or public host only. Never pass the entry to networking code.
    if entry.private:
        return "",0
    raw = entry.url.strip()
    if raw:
        try:
            parts = urlsplit(raw if "://" in raw else "//"+raw)
            host = domain(parts.hostname or "")
            if host and not parts.username and not parts.password and not re.search(r"\d{7}",host):
                return host,2
        except ValueError:
            pass
    name = unicodedata.normalize("NFKC",entry.title).strip()
    if domain(name) and not re.search(r"\d{7}",name):
        return domain(name),2
    name = re.sub(r"(?:登录)?(?:账号|帐号|账户|密码|主号|小号|备用号|日区|美区|港区|国区)$","",name).strip()
    if (len(name)>28 or re.search(r"密钥|口令|验证码|恢复码|备用码|银行卡|身份证|私钥|助记词|序列号|卡号|密码|secret|password|token|api.?key",name,re.I)
            or re.fullmatch(r"[A-Za-z0-9_-]{19,}",name)):
        return "",0
    return clean(name,0),0


def safe_art_url(url,kind):
    if not url.isValid() or url.scheme()!="https" or url.userInfo() or url.port(-1) not in (-1,443):
        return False
    host = url.host().lower()
    if kind=="site":
        return bool(re.fullmatch(r"t[0-9]+\.gstatic\.com",host)) and url.path()=="/faviconV2"
    return host.endswith(".mzstatic.com")


def standard_png(data):
    if not (data.startswith(b"\x89PNG\r\n\x1a\n") or data.startswith(b"\xff\xd8\xff") or data.startswith(b"\x00\x00\x01\x00")):
        return None
    buf = QBuffer()
    buf.setData(data)
    buf.open(QIODevice.ReadOnly)
    reader = QImageReader(buf)
    size = reader.size()
    if not (8<=size.width()<=1024 and 8<=size.height()<=1024):
        return None
    image = reader.read()
    if image.isNull():
        return None
    if max(image.width(),image.height())>128:
        image=image.scaled(128,128,Qt.KeepAspectRatio,Qt.SmoothTransformation)
    out=QBuffer()
    out.open(QIODevice.WriteOnly)
    if image.save(out,"PNG"):
        return bytes(out.data())
    return None


def png_icon(data):
    pix=QPixmap()
    pix.loadFromData(data,"PNG")
    return QIcon(pix)


class Lookup(QObject):
    finished = Signal(list,str)

    def __init__(self,parent):
        super().__init__(parent)
        self.manager=None
        self.active=set()
        self.deadline=QTimer(self,singleShot=True)
        self.deadline.timeout.connect(self.timeout)
        self.results=[]

    def cancel(self):
        self.deadline.stop()
        replies,self.active=self.active,set()
        for reply in replies:
            reply.abort()
            reply.deleteLater()

    def timeout(self):
        self.cancel()
        self.finish("连接超时，请稍后重试")

    def finish(self,error=""):
        self.deadline.stop()
        self.finished.emit([v for v in self.results if v],error)

    def get(self,url,callback,limit,redirect=None):
        request=QNetworkRequest(url)
        attr=QNetworkRequest.Attribute
        for key in (attr.CookieLoadControlAttribute,attr.CookieSaveControlAttribute,attr.AuthenticationReuseAttribute):
            request.setAttribute(key,QNetworkRequest.LoadControl.Manual)
        request.setAttribute(attr.RedirectPolicyAttribute,QNetworkRequest.RedirectPolicy.ManualRedirectPolicy)
        request.setRawHeader(b"User-Agent",b"QingyuIconPicker/1.0")
        request.setTransferTimeout(9000)
        reply=self.manager.get(request)
        self.active.add(reply)
        reply.setReadBufferSize(limit+1)

        def ready():
            if reply in self.active and reply.bytesAvailable()>limit:
                reply.abort()

        def done():
            if reply not in self.active:
                return
            self.active.remove(reply)
            reply.deleteLater()
            code=reply.attribute(attr.HttpStatusCodeAttribute)
            location=reply.attribute(attr.RedirectionTargetAttribute)
            if redirect and location and safe_art_url(location,redirect):
                self.get(location,callback,limit)
                return
            if (code!=200 or reply.error()!=QNetworkReply.NetworkError.NoError
                    or reply.bytesAvailable()>limit):
                callback(b"")
                return
            callback(bytes(reply.readAll()))
        reply.readyRead.connect(ready)
        reply.finished.connect(done)

    def start(self,term,mode,limit=8):
        self.cancel()
        self.results=[]
        term=clean(term,mode)
        if not term:
            self.finish("搜索词格式有误")
            return
        if not self.manager:
            self.manager=QNetworkAccessManager(self)
        self.deadline.start(18000)
        if mode==2:
            url=QUrl("https://www.google.com/s2/favicons?"+urlencode({"domain":term,"sz":128}))
            def site(data):
                png=standard_png(data)
                if png:
                    self.results=[(term,"网站图标",png)]
                self.finish("" if png else "未获取到网站图标，请检查域名或网络")
            self.get(url,site,400000,"site")
        else:
            query=urlencode(dict(term=term,country=("cn","us")[mode],entity="software",limit=limit))
            self.get(QUrl("https://itunes.apple.com/search?"+query),lambda data:self.apps(data,limit),2000000)

    def apps(self,data,limit):
        try:
            items=json.loads(data)["results"]
            if not isinstance(items,list):
                raise ValueError
        except (ValueError,KeyError,TypeError,RecursionError):
            self.finish("无法连接 App Store，请检查网络或稍后重试")
            return
        candidates=[]
        for item in items[:limit]:
            if not isinstance(item,dict) or not isinstance(item.get("artworkUrl100"),str):
                continue
            url=QUrl(item["artworkUrl100"])
            if safe_art_url(url,"app"):
                name=str(item.get("trackName",""))[:88].replace("\n"," ")
                vendor=str(item.get("sellerName",""))[:72].replace("\n"," ")
                candidates.append((name,vendor,url))
        if not candidates:
            self.finish("没有匹配，试试其他名称或地区")
            return
        self.results=[None]*len(candidates)
        def art(idx,data):
            png=standard_png(data)
            if png:
                self.results[idx]=(*candidates[idx][:2],png)
            if not self.active:
                self.finish("" if any(self.results) else "图标加载失败，请检查网络")
        for idx,(_,_,url) in enumerate(candidates):
            self.get(url,lambda data,i=idx:art(i,data),400000)


class IconJob(QObject):
    """An in-memory queue of approved public queries. Never retain Entry objects or a vault."""
    changed=Signal()

    def __init__(self,parent,single=False):
        super().__init__(parent)
        self.single=single
        self.worker=Lookup(self)
        self.worker.finished.connect(self.received)
        self.timer=QTimer(self,singleShot=True)
        self.timer.timeout.connect(self.advance)
        self.queries={}
        self.outcomes={}
        self.choices={}
        self.queue=deque()
        self.current=None
        self.total=self.done=0
        self.last_apple=0
        self.finished=self.paused=False

    def begin(self,queries):
        self.stop()
        self.queries=queries
        self.outcomes.clear()
        self.choices.clear()
        groups={}
        for uid,(term,mode) in queries.items():
            groups.setdefault((term.casefold(),mode),[]).append(uid)
        self.queue=deque(groups.values())
        self.total=len(self.queue)
        self.done=0
        self.finished=self.paused=False
        self.advance()

    def advance(self):
        if self.finished or self.paused or self.current is not None:
            return
        if not self.queue:
            self.finish()
            return
        term,mode=self.queries[self.queue[0][0]]
        if mode!=2 and not self.single:
            wait=self.last_apple+3.2-time.monotonic()
            if wait>0:
                self.timer.start(int(wait*1000)+1)
                return
            self.last_apple=time.monotonic()
        self.current=self.queue.popleft()
        self.changed.emit()
        self.worker.start(term,mode,limit=8 if self.single else 4)

    def received(self,results,error):
        if self.current is None or self.finished or self.paused:
            return
        for uid in self.current:
            self.outcomes[uid]=(results,error)
        self.current=None
        self.done+=1
        if self.queue:
            self.changed.emit()
            self.timer.start(120)
        else:
            self.finish()

    def pause(self):
        if not self.finished and not self.paused:
            self.paused=True
            self.timer.stop()
            if self.current is not None:
                self.queue.appendleft(self.current)
                self.current=None
            self.worker.cancel()
            self.changed.emit()

    def resume(self):
        if self.paused:
            self.paused=False
            self.advance()

    def keep_rows(self,valid):
        self.queue=deque(group for group in self.queue if any(uid in valid for uid in group))
        self.total=self.done+len(self.queue)+int(self.current is not None)

    def stop(self):
        self.timer.stop()
        self.current=None
        self.queue.clear()
        self.worker.cancel()
        self.finished=True
        self.paused=False

    def finish(self):
        self.stop()
        self.changed.emit()


class IconSearch(QDialog):
    def __init__(self,parent,suggestion="",mode=0,*,uid="",job=None):
        super().__init__(parent)
        self.setWindowTitle("为当前条目联网搜索图标")
        self.resize(630,544)
        self.result_png=None
        self.uid=uid
        self.detached=False
        self.job=job or IconJob(self,single=True)
        if job:
            job.setParent(self)
            suggestion,mode=job.queries[uid]
        self.worker=self.job.worker
        self.job.changed.connect(self.update_job)
        self.finished.connect(self.shutdown)
        box=layout(self,margin=22,gap=12)
        box.addWidget(label("联网搜索图标",21,bold=True))
        box.addWidget(label(TIP,13,MUTED,wrap=True))
        row=layout(horizontal=True,gap=7)
        self.mode=ComboBox()
        self.mode.addItems(MODES)
        self.mode.setCurrentIndex(mode)
        self.term=field("输入纯域名，例如 example.org" if mode==2 else "输入应用名称")
        self.term.setClearButtonEnabled(True)
        self.term.setText(suggestion)
        self.go=button("联网搜索","search",self.search,"primary")
        row.addWidget(self.mode)
        row.addWidget(self.term,1)
        row.addWidget(self.go)
        box.addLayout(row)
        self.info=label("尚未联网。请核对搜索词后点击「联网搜索」。",13,TEAL,wrap=True)
        box.addWidget(self.info)
        self.list=QListWidget()
        self.list.setIconSize(QSize(44,44))
        self.list.setStyleSheet("QListWidget::item{padding:9px;}")
        self.list.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        box.addWidget(self.list,1)
        bottom=layout(horizontal=True)
        bottom.addWidget(label("只对当前条目生效，保存后可离线显示。",12,MUTED))
        bottom.addStretch()
        bottom.addWidget(button("取消",callback=self.reject))
        self.use=button("使用所选","check",self.select,"primary")
        self.use.setEnabled(False)
        bottom.addWidget(self.use)
        box.addLayout(bottom)
        self.list.currentRowChanged.connect(lambda i:self.use.setEnabled(i>=0))
        self.list.itemDoubleClicked.connect(self.select)
        self.mode.currentIndexChanged.connect(self.mode_changed)
        self.term.returnPressed.connect(self.search)
        self.term.textChanged.connect(self.reset)
        self.term.setFocus()
        self.term.selectAll()
        if job:
            self.update_job()
            job.resume()

    def shutdown(self):
        if not self.detached:
            self.job.stop()

    def detach(self,owner):
        if not self.uid or self.uid not in self.job.queries:
            return None
        self.job.choices[self.uid]=self.list.currentRow()
        self.job.changed.disconnect(self.update_job)
        self.job.setParent(owner)
        self.detached=True
        return self.job

    def update_job(self):
        if not self.job.finished:
            for w in (self.term,self.mode,self.go):
                w.setEnabled(False)
            self.info.setText("正在搜索，可随时取消…")
        elif self.uid in self.job.outcomes:
            self.show_results(*self.job.outcomes[self.uid])
            row=self.job.choices.get(self.uid,-1)
            if 0<=row<self.list.count():
                self.list.setCurrentRow(row)

    def reset(self):
        self.job.queries.clear()
        self.job.outcomes.clear()
        self.list.clear()
        self.use.setEnabled(False)
        self.info.setText("尚未联网。请核对搜索词后点击「联网搜索」。")

    def mode_changed(self,index):
        self.reset()
        self.term.setPlaceholderText("输入纯域名，例如 example.org" if index==2 else "输入应用名称")
        if index==2 or domain(self.term.text()):
            self.term.clear()
        self.term.setFocus()

    def search(self):
        mode=self.mode.currentIndex()
        value=clean(self.term.text(),mode)
        self.reset()
        if not value:
            self.info.setText("请输入公开域名，不含协议、路径、参数或 IP 地址。" if mode==2 else "请输入简短的应用名称，请勿填写邮箱、手机号或链接。")
            return
        for w in (self.term,self.mode,self.go):
            w.setEnabled(False)
        self.info.setText("正在搜索，可随时取消…")
        self.job.begin({self.uid:(value,mode)})

    def show_results(self,results,error):
        for w in (self.term,self.mode,self.go):
            w.setEnabled(True)
        self.info.setText(f"找到 {len(results)} 个图标，请核对名称和发布者。" if results else error)
        for name,vendor,png in results:
            item=QListWidgetItem(png_icon(png),f"{name}\n{vendor}")
            item.setData(Qt.UserRole,png)
            self.list.addItem(item)
        if results:
            self.list.setCurrentRow(0)

    def select(self):
        if self.list.currentItem():
            self.result_png=self.list.currentItem().data(Qt.UserRole)
            self.accept()



def strong_match(term,name):
    normalize=lambda s: re.sub(r"\s+","",unicodedata.normalize("NFKC",s).casefold())
    a,b=normalize(term),normalize(name)
    return a==b or (len(a)>=2 and b.startswith(a) and b[len(a):len(a)+1] in "-—:·,，|（(")


class BatchIcons(QDialog):
    """Preview outgoing queries, group repeat platforms, then commit in one save."""
    def __init__(self,parent,entries,job=None):
        super().__init__(parent)
        self.setWindowTitle("批量补齐图标")
        self.resize(938,646)
        self.setMinimumSize(825,485)
        self.entries=entries
        self.count=0
        self.rows={e.uid:i for i,e in enumerate(entries)}
        self.shown=set()
        self.detached=False
        self.running=False
        self.review=False
        self.results={}
        self.job=job or IconJob(self)
        self.job.setParent(self)
        self.worker=self.job.worker
        self.job.changed.connect(self.update_job)
        self.finished.connect(self.shutdown)
        box=layout(self,margin=22,gap=12)
        header=layout(horizontal=True)
        self.title=label("批量补齐图标",21,bold=True)
        header.addWidget(self.title)
        header.addStretch()
        self.all_btn=button("全选",callback=lambda:self.check_all(True))
        self.none_btn=button("全不选",callback=lambda:self.check_all(False))
        header.addWidget(self.all_btn)
        header.addWidget(self.none_btn)
        box.addLayout(header)
        self.tip=label(TIP+" 自动锁定后继续查找，解锁后核对。",13,MUTED,wrap=True)
        box.addWidget(self.tip)
        self.table=QTableWidget(len(entries),4)
        t=self.table
        t.setIconSize(QSize(26,26))
        t.horizontalHeader().setDefaultAlignment(Qt.AlignVCenter|Qt.AlignLeft)
        t.setHorizontalHeaderLabels(["条目 · 仅本机可见","来源","将发送的搜索词","搜索结果"])
        t.horizontalHeader().setSectionResizeMode(0,QHeaderView.Stretch)
        t.horizontalHeader().setSectionResizeMode(2,QHeaderView.Stretch)
        t.horizontalHeader().setSectionResizeMode(3,QHeaderView.Stretch)
        t.setColumnWidth(1,158)
        t.verticalHeader().hide()
        t.verticalHeader().setDefaultSectionSize(52)
        t.setEditTriggers(QAbstractItemView.NoEditTriggers)
        t.setSelectionMode(QAbstractItemView.NoSelection)
        t.setShowGrid(False)
        t.setStyleSheet("""
            QTableWidget {border:1px solid #deebe7;background:white;border-radius:8px;}
            QHeaderView::section {border:0;background:#eff6f3;color:#425f59;padding:11px 10px;}
            QTableWidget::item {padding:6px;border-bottom:1px solid #eff3f2;}
            QLineEdit {padding:6px 9px;margin:4px;}
            QComboBox {padding:6px 5px 6px 8px;margin:4px;}
        """)
        box.addWidget(t,1)
        for i,e in enumerate(entries):
            query,mode=suggestion(e)
            name=QTableWidgetItem(e.title or "未命名")
            name.setCheckState(Qt.Checked if query else Qt.Unchecked)
            t.setItem(i,0,name)
            combo=ComboBox()
            combo.addItems(MODES)
            combo.setCurrentIndex(mode)
            t.setCellWidget(i,1,combo)
            term=field("手动填公开名称")
            term.setText(query)
            t.setCellWidget(i,2,term)
            t.setItem(i,3,QTableWidgetItem("待搜索" if query else "请手动填写"))
            term.textEdited.connect(lambda _,row=i:self.changed(row))
            combo.currentIndexChanged.connect(lambda _,row=i:self.changed(row))
        self.progress=QProgressBar()
        self.progress.setFixedHeight(6)
        self.progress.setTextVisible(False)
        self.progress.setStyleSheet("QProgressBar{background:#e4efec;border:0;}QProgressBar::chunk{background:#07947e;}")
        self.progress.hide()
        box.addWidget(self.progress)
        bottom=layout(horizontal=True)
        self.info=label("",13,TEAL,wrap=True)
        bottom.addWidget(self.info,1)
        bottom.addWidget(button("取消",callback=self.reject))
        self.go=button("开始联网搜索","globe",self.action,"primary")
        bottom.addWidget(self.go)
        box.addLayout(bottom)
        t.itemChanged.connect(self.summary)
        self.summary()
        if job:
            self.restore()

    def changed(self,i):
        self.table.item(i,0).setCheckState(Qt.Checked if self.query(i)[0] else Qt.Unchecked)
        self.summary()

    def query(self,i):
        mode=self.table.cellWidget(i,1).currentIndex()
        return clean(self.table.cellWidget(i,2).text(),mode),mode

    def check_all(self,checked):
        self.table.blockSignals(True)
        for i in range(len(self.entries)):
            usable=i in self.results if self.review else bool(self.query(i)[0])
            self.table.item(i,0).setCheckState(Qt.Checked if checked and usable else Qt.Unchecked)
        self.table.blockSignals(False)
        self.summary()

    def selected(self):
        return [i for i in range(len(self.entries)) if self.table.item(i,0).checkState()==Qt.Checked]

    def summary(self):
        if self.running:
            return
        selected=self.selected()
        if self.review:
            count=sum(i in self.results for i in selected)
            self.info.setText(f"找到 {len(self.results)} 项候选图标，已选 {count} 项。保存后才会修改密码库。")
            self.go.setEnabled(bool(count))
            return
        self.info.setText(f"共 {len(self.entries)} 项，已勾选 {len(selected)} 项。重复搜索词会合并查询。")
        self.go.setEnabled(bool(selected))

    def action(self):
        if self.running:
            self.job.finish()
        elif self.review:
            edits=[]
            for i in self.selected():
                if i in self.results:
                    choices=self.table.cellWidget(i,3)
                    data=self.results[i][choices.currentIndex() if choices else 0][2]
                    if data:
                        edits.append(replace(self.entries[i],brand=data))
            if edits and self.parent().commit(edits):
                self.count=len(edits)
                self.accept()
        else:
            self.begin()

    def begin(self):
        queries={}
        for i in self.selected():
            term,mode=self.query(i)
            if not term:
                self.table.scrollToItem(self.table.item(i,0))
                self.table.cellWidget(i,2).setFocus()
                self.info.setText("请修改无效搜索词或取消勾选。网站只填域名，应用名请勿含个人信息。")
                return
            queries[self.entries[i].uid]=(term,mode)
        if queries:
            self.search_mode()
            self.job.begin(queries)

    def search_mode(self):
        self.running=True
        self.all_btn.hide()
        self.none_btn.hide()
        self.table.setEnabled(False)
        self.progress.show()
        self.go.setText("停止并核对")
        self.go.setIcon(icon("close","white"))
        self.title.setText("正在查找图标")
        self.tip.setText("自动锁定后继续搜索，解锁后可核对结果。退出程序或取消搜索将清除进度。")

    def restore(self):
        self.search_mode()
        for i,e in enumerate(self.entries):
            term,mode=self.job.queries[e.uid]
            self.table.cellWidget(i,1).setCurrentIndex(mode)
            self.table.cellWidget(i,2).setText(term)
            self.table.item(i,0).setCheckState(Qt.Checked)
        self.update_job()
        self.job.resume()

    def update_job(self):
        if not self.running:
            return
        job=self.job
        self.progress.setRange(0,job.total)
        self.progress.setValue(job.done)
        if job.current:
            term,_=job.queries[job.current[0]]
            self.info.setText(f"正在查询 {job.done+1} / {job.total}    {term}")
        for uid in job.outcomes.keys()-self.shown:
            self.shown.add(uid)
            if uid not in self.rows:
                continue
            i=self.rows[uid]
            results,error=job.outcomes[uid]
            if results:
                self.results[i]=results
                self.table.item(i,3).setText(f"找到 {len(results)} 个候选")
            else:
                self.table.item(i,3).setText(error or "没有结果")
        if job.finished:
            self.complete()

    def detach(self,owner):
        if not (self.running or self.review):
            return None
        if self.review:
            for i in self.results:
                combo=self.table.cellWidget(i,3)
                self.job.choices[self.entries[i].uid]=(
                    self.table.item(i,0).checkState()==Qt.Checked,
                    combo.currentIndex() if combo else 0)
        self.job.changed.disconnect(self.update_job)
        self.job.setParent(owner)
        self.detached=True
        self.entries=[]
        return self.job

    def shutdown(self):
        self.running=False
        if not self.detached:
            self.job.stop()

    def complete(self):
        self.shutdown()
        self.review=True
        self.table.setEnabled(True)
        self.table.blockSignals(True)
        self.table.setHorizontalHeaderLabels(["选择要保存的条目","来源","搜索词","候选图标 · 可更换"])
        self.table.setColumnWidth(1,130)
        self.table.horizontalHeader().setSectionResizeMode(3,QHeaderView.Fixed)
        self.table.setColumnWidth(3,322)
        for i in range(len(self.entries)):
            name=self.table.item(i,0)
            was_checked=name.checkState()==Qt.Checked
            term,mode=self.query(i)
            for column,text in ((1,MODES[mode]),(2,term)):
                self.table.removeCellWidget(i,column)
                fixed=QTableWidgetItem(text or "—")
                fixed.setForeground(QColor(tone(MUTED)))
                self.table.setItem(i,column,fixed)
            name.setCheckState(Qt.Unchecked)
            if i not in self.results:
                name.setFlags(name.flags() & ~Qt.ItemIsUserCheckable)
                if not was_checked:
                    self.table.item(i,3).setText("已跳过")
                elif self.table.item(i,3).text() in ("待搜索","请手动填写"):
                    self.table.item(i,3).setText("未完成")
                continue
            if len(self.results[i])==1:
                title,vendor,png=self.results[i][0]
                result=QTableWidgetItem(png_icon(png),title)
                self.table.setItem(i,3,result)
                if mode==2 or strong_match(term,title):
                    name.setCheckState(Qt.Checked)
                continue
            self.table.item(i,3).setText("")
            box=ComboBox()
            box.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
            box.setMinimumContentsLength(4)
            box.setIconSize(QSize(28,28))
            sure=[]
            for idx,(title,vendor,png) in enumerate(self.results[i]):
                display=box.fontMetrics().elidedText(title,Qt.ElideRight,218)
                box.addItem(png_icon(png),display)
                box.setItemData(idx,title+"\n"+vendor,Qt.ToolTipRole)
                if mode==2 or strong_match(term,title):
                    sure.append(idx)
            box.setCurrentIndex(sure[0] if sure else 0)
            name.setCheckState(Qt.Checked if len(sure)==1 else Qt.Unchecked)
            box.activated.connect(lambda _,item=name:item.setCheckState(Qt.Checked))
            self.table.setCellWidget(i,3,box)
        for uid,(checked,choice) in self.job.choices.items():
            if uid not in self.rows or self.rows[uid] not in self.results:
                continue
            i=self.rows[uid]
            combo=self.table.cellWidget(i,3)
            if combo:
                combo.setCurrentIndex(choice)
            self.table.item(i,0).setCheckState(Qt.Checked if checked else Qt.Unchecked)
        self.table.blockSignals(False)
        self.title.setText("核对图标")
        self.tip.setText("名称吻合或按域名找到的结果已勾选。其他结果请手动核对，点候选图标可切换。未勾选的条目保持原样。")
        self.go.setText("保存所选图标")
        self.go.setIcon(icon("check","white"))
        self.progress.hide()
        self.all_btn.show()
        self.none_btn.show()
        self.summary()


