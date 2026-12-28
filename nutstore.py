"""Append-only synchronization of encrypted KDBX snapshots on Nutstore WebDAV."""
from dataclasses import dataclass
from hashlib import sha256
import io
import re
import subprocess

from pykeepass import PyKeePass
from webdav4.client import Client, ResourceNotFound, ResourceAlreadyExists, HTTPError
from vault import Vault, sync_secret
from pq_backup import HELPER

ENDPOINT = "https://dav.jianguoyun.com/dav/"
LIMIT = 16 * 1024 * 1024
MAGIC = bytes.fromhex("03d9a29a67fb4bb5")
PATTERN = re.compile(r"q[0-9a-f]{32}(?:-[0-9a-f]{32}){0,5}\.pqc")


LEGACY = re.compile(PATTERN.pattern.replace("pqc","kdbx"))
MAX_PACKET = LIMIT + 65536
PREFIX = b"QYPQ0001"


class SyncError(Exception):
    pass


@dataclass(frozen=True, repr=False)
class Account:
    user: str
    password: str
    name: str = "main"
    auto: bool = False

    def __post_init__(self):
        if not self.user or ":" in self.user or not self.password:
            raise SyncError("请填写坚果云账号和应用密码。")
        if not re.fullmatch("[a-zA-Z0-9_-]{1,32}", self.name):
            raise SyncError("同步名限 1 至 32 位英文字母、数字、横线或下划线。")

    @property
    def folder(self):
        return "QingyuVault-" + self.name.lower() + "/"


def check(data):
    if (not isinstance(data,bytes) or not 12 <= len(data) <= LIMIT or
            not data.startswith(MAGIC) or data[10:12]!=b"\x04\x00"):
        raise SyncError("仅同步 16 MiB 以内的加密 KDBX 4 文件。")


def check_envelope(data):
    """Reject public annotations and bytes outside KDBX 4. PyKeePass authenticates the contents."""
    check(data)
    pos=12
    seen=set()
    invalid="密码库有额外公开字段或不完整，已阻止上传。"
    while True:
        if pos+5>len(data):
            raise SyncError(invalid)
        tag=data[pos]
        size=int.from_bytes(data[pos+1:pos+5],"little")
        pos+=5
        if tag in seen or tag not in (0,2,3,4,7,11,12) or pos+size>len(data):
            raise SyncError(invalid)
        seen.add(tag)
        if tag==12 and data[pos:pos+size]!=b"\0\1\0":
            raise SyncError(invalid)
        if tag==0:
            if data[pos:pos+size]!=b"\r\n\r\n":
                raise SyncError(invalid)
            break
        pos+=size


@dataclass(frozen=True,repr=False,init=False)
class EncryptedSnapshot:
    data: bytes

    def __init__(self,vault):
        if not isinstance(vault,Vault):
            raise SyncError("只允许同步已解锁验证的加密密码库。")
        data=vault.data
        check_envelope(data)
        try:
            source=io.BytesIO(data)
            verified=PyKeePass(source,transformed_key=vault._key)
            if (source.tell()!=len(data) or verified.version[0]!=4 or
                    str(verified.root_group.uuid)!=vault.root_id or
                    verified.encryption_algorithm not in ("aes256","chacha20","twofish")):
                raise ValueError
        except Exception:
            raise SyncError("本机密码库未通过加密完整性验证，已阻止上传。") from None
        object.__setattr__(self,"data",data)
        object.__setattr__(self,"secret",vault._sync_secret)
        object.__setattr__(self,"root_id",vault.root_id)
        object.__setattr__(self,"key",vault._key)
        object.__setattr__(self,"session",vault.session)


def revision(data, parents):
    check(data)
    suffix = "".join("-" + p[1:33] for p in sorted(parents))
    digest = sha256(suffix.encode("ascii") + b"\0" + data).hexdigest()[:32]
    return "q" + digest + suffix + ".pqc"


def matches(name, data):
    return bool(PATTERN.fullmatch(name)) and revision(
        data, ["q"+s for s in name[:-4].split("-")[1:]]) == name


def tips(names):
    names = set(names)
    if len(names) >= 500:
        raise SyncError("同步目录已达安全上限，请在两端换用新的同步名。")
    if any(not PATTERN.fullmatch(n) for n in names):
        raise SyncError("同步目录含未知文件，请检查坚果云目录或换用其他同步名。")
    refs = {p for n in names for p in n[:-4].split("-")[1:]}
    ids = {n[1:33] for n in names}
    heads = tuple(sorted(n for n in names if n[1:33] not in refs))
    if not refs <= ids or len(ids) != len(names) or (names and not heads) or len(heads)>5:
        raise SyncError("云端历史不完整或分支过多，已暂停同步。请保留各版本。")
    return heads


class CollectionClient(Client):
    def __init__(self,base_url,**kwargs):
        if not str(base_url).startswith("https://"):
            raise SyncError("同步必须使用 HTTPS。")
        super().__init__(base_url,**kwargs)

    def join_url(self, path, add_trailing_slash=False):
        return super().join_url(path,add_trailing_slash or path.endswith("/"))


class Dav:
    def __init__(self, account, client=None):
        self.folder = account.folder
        self.client = client or CollectionClient(ENDPOINT, auth=(account.user, account.password),
            retry=False, timeout=25, trust_env=False, follow_redirects=False,
            headers={"Accept-Encoding":"identity","Cache-Control":"no-cache"})

    def list(self, create):
        def scan():
            listing = self.client.propfind(self.folder, headers={"Depth":"1"})
            rows = [path.rstrip("/").rsplit("/",1)[-1] for path in listing.responses]
            if self.folder[:-1] not in rows:
                raise SyncError("无法确认坚果云目录，请稍后重试。")
            return [n for n in rows if n != self.folder[:-1]]
        try:
            return scan()
        except ResourceNotFound:
            if not create:
                raise SyncError("云端没有这个同步目录，请检查账号和同步名。") from None
            try:
                self.client.mkdir(self.folder)
            except ResourceAlreadyExists:
                pass
            return scan()

    def get(self, name):
        if not (PATTERN.fullmatch(name) or LEGACY.fullmatch(name)):
            raise SyncError("版本名无效。")
        buf = bytearray()
        with self.client.http.stream("GET",self.client.join_url(self.folder+name)) as r:
            if r.status_code != 200:
                raise SyncError("云端读取失败，请重新同步。")
            for chunk in r.iter_bytes(65536):
                if len(buf)+len(chunk)>MAX_PACKET:
                    raise SyncError("云端密码库超过 16 MiB。")
                buf.extend(chunk)
        return bytes(buf)

    def put(self, name, packet):
        if not PATTERN.fullmatch(name) or not packet.startswith(PREFIX) or len(packet)>MAX_PACKET:
            raise SyncError("只允许上传后量子加密版本。")
        self.client.request("PUT", self.folder+name, content=packet,
            headers={"Content-Type":"application/octet-stream","If-None-Match":"*"})

    def close(self):
        self.client.http.close()


@dataclass(frozen=True)
class Result:
    action: str
    name: str = ""
    data: bytes | None = None
    heads: tuple = ()


def transform(op, secret, name, data):
    if not secret or len(secret)!=32 or not PATTERN.fullmatch(name) or len(data)>MAX_PACKET:
        raise SyncError("缺少同步密钥或版本格式错误，请重新解锁。")
    if op==b"E":
        if not matches(name,data):
            raise SyncError("同步版本不匹配。")
    elif op!=b"D" or not data.startswith(PREFIX):
        raise SyncError("云端版本未通过后量子格式检查。")
    try:
        proc=subprocess.run([str(HELPER),"--sync"],input=op+secret+name.encode()+b"\n"+data,
                            stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,timeout=90,
                            creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
    except (OSError,subprocess.TimeoutExpired):
        raise SyncError("后量子组件不可用，已暂停同步。") from None
    output=proc.stdout
    if proc.returncode or not output or len(output)>MAX_PACKET or (
            not output.startswith(PREFIX) if op==b"E" else not matches(name,output)):
        raise SyncError("后量子验证失败，请核对主密码与云端文件完整性。")
    return output


def publish(remote, secret, name, data, active=lambda: True):
    packet=transform(b"E",secret,name,data)
    if not active():
        raise SyncError("会话已结束，已暂停上传。")
    remote.put(name,packet)
    saved=remote.get(name)
    if saved!=packet or transform(b"D",secret,name,saved)!=data:
        raise SyncError("云端回读校验失败，请稍后重试。")


def upgraded(name):
    return name[:-5]+".pqc" if LEGACY.fullmatch(name) else name


def migrate(remote, names, snapshot, master, secret, automatic, active):
    pending=sorted(n for n in names if LEGACY.fullmatch(n) and upgraded(n) not in names)
    if not pending:
        return
    if automatic:
        raise SyncError("有旧版快照，请先在两端升级，再手动同步以迁移。")
    if len(names)+len(pending)>=500:
        raise SyncError("旧版历史过多，请保留原目录，换新同步名上传当前库。")
    root=snapshot.root_id if snapshot else None
    for old in pending:
        if not active():
            raise SyncError("会话已结束，已暂停迁移。")
        name=upgraded(old)
        data=remote.get(old)
        if not matches(name,data):
            raise SyncError("旧版文件校验失败，已停止迁移。")
        try:
            password=master or (snapshot.session.get() if snapshot and snapshot.session else None)
            credentials={"password":password} if password else {"transformed_key":snapshot.key}
            kp=PyKeePass(io.BytesIO(data),**credentials)
            vault=Vault(None,data,kp)
            EncryptedSnapshot(vault)
            if root and vault.root_id!=root:
                raise ValueError
            root=vault.root_id
        except Exception:
            raise SyncError("旧版本无法验证。可从登录页下载迁移，或保留历史并换新同步名。") from None
        publish(remote,secret,name,data,active)
        names.add(name)
    if set(remote.list(False))!=names:
        raise SyncError("迁移期间云端有变化，请重新同步。")


def exchange(remote, snapshot=None, base="", *, force=(), take=(), automatic=False, master="", active=lambda: True):
    """Never overwrite an object. Recheck the exact heads after conflict confirmation."""
    if snapshot is not None and not isinstance(snapshot,EncryptedSnapshot):
        raise SyncError("拒绝同步未经验证的文件。")
    data=snapshot.data if snapshot is not None else None
    secret=snapshot.secret if snapshot else sync_secret(master)
    if not secret:
        raise SyncError("请使用密码库主密码解锁后再同步。")
    names = set(remote.list(data is not None and not base and not automatic))
    if base and base not in names and upgraded(base) not in names:
        raise SyncError("找不到上次同步版本，请核对云端历史。")
    tips({upgraded(n) for n in names})
    migrate(remote,names,snapshot,master,secret,automatic,active)
    count=len(names)
    names={n for n in names if PATTERN.fullmatch(n)}
    base=upgraded(base)
    heads = tips(names)
    if (force or take) and (force or take) != heads:
        raise SyncError("确认期间云端又有更新，请重新同步。")
    if base and base not in names:
        raise SyncError("找不到上次同步版本，请核对云端历史。")
    if not heads and (base or data is None or automatic):
        raise SyncError("没有可下载的云端版本。")
    if len(heads)==1:
        top = heads[0]
        if data is not None and matches(top,data):
            if not automatic and transform(b"D",secret,top,remote.get(top))!=data:
                raise SyncError("云端回读校验失败，本机文件未替换。")
            return Result("same",top)
        if data is None or take or (not force and base and matches(base,data)):
            return Result("pull",top,transform(b"D",secret,top,remote.get(top)))
    if heads and not force and (len(heads)>1 or base!=heads[0]):
        return Result("conflict",heads=heads)
    if data is None:
        raise SyncError("请先在已同步设备上处理冲突。")
    if count>=499:
        raise SyncError("已保留 499 个版本，请更换同步名后继续上传。")
    name = revision(data,heads)
    publish(remote,secret,name,data,active)
    latest = tips({upgraded(n) for n in remote.list(False)})
    if latest!=(name,):
        raise SyncError("云端存在并发更新，已保留各版本，请重新同步。")
    return Result("push",name)


def sync(account, *args, **kwargs):
    remote = Dav(account)
    try:
        return exchange(remote,*args,**kwargs)
    except HTTPError as exc:
        raise SyncError({401:"账号或应用密码不正确。",403:"请检查坚果云授权、目录权限或访问频率。",
                         429:"请求过于频繁，请稍后重试。"}.get(exc.status_code,"坚果云拒绝了请求，请稍后重试。")) from None
    finally:
        remote.close()
