"""Append-only synchronization of encrypted KDBX snapshots on Nutstore WebDAV."""
from dataclasses import dataclass
from hashlib import sha256
import io
import re

from pykeepass import PyKeePass
from webdav4.client import Client, ResourceNotFound, ResourceAlreadyExists, HTTPError
from vault import Vault

ENDPOINT = "https://dav.jianguoyun.com/dav/"
LIMIT = 16 * 1024 * 1024
MAGIC = bytes.fromhex("03d9a29a67fb4bb5")
PATTERN = re.compile(r"q[0-9a-f]{32}(?:-[0-9a-f]{32}){0,5}\.kdbx")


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


def revision(data, parents):
    check(data)
    suffix = "".join("-" + p[1:33] for p in sorted(parents))
    digest = sha256(suffix.encode("ascii") + b"\0" + data).hexdigest()[:32]
    return "q" + digest + suffix + ".kdbx"


def matches(name, data):
    return bool(PATTERN.fullmatch(name)) and revision(
        data, ["q"+s for s in name[:-5].split("-")[1:]]) == name


def tips(names):
    names = set(names)
    if len(names) >= 500:
        raise SyncError("同步目录已达安全上限，请在两端换用新的同步名。")
    if any(not PATTERN.fullmatch(n) for n in names):
        raise SyncError("同步目录含未知文件，请检查坚果云目录或换用其他同步名。")
    refs = {p for n in names for p in n[:-5].split("-")[1:]}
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
        if not PATTERN.fullmatch(name):
            raise SyncError("版本名无效。")
        buf = bytearray()
        with self.client.http.stream("GET",self.client.join_url(self.folder+name)) as r:
            if r.status_code != 200:
                raise SyncError("云端读取失败，请重新同步。")
            for chunk in r.iter_bytes(65536):
                if len(buf)+len(chunk)>LIMIT:
                    raise SyncError("云端密码库超过 16 MiB。")
                buf.extend(chunk)
        data = bytes(buf)
        if not matches(name,data):
            raise SyncError("云端文件校验失败，本机文件未被替换。")
        return data

    def put(self, name, snapshot):
        if not isinstance(snapshot,EncryptedSnapshot) or not matches(name,snapshot.data):
            raise SyncError("加密库校验失败。")
        self.client.request("PUT", self.folder+name, content=snapshot.data,
            headers={"Content-Type":"application/octet-stream","If-None-Match":"*"})

    def close(self):
        self.client.http.close()


@dataclass(frozen=True)
class Result:
    action: str
    name: str = ""
    data: bytes | None = None
    heads: tuple = ()


def exchange(remote, snapshot=None, base="", *, force=(), take=(), automatic=False):
    """Never overwrite an object. Recheck the exact heads after conflict confirmation."""
    if snapshot is not None and not isinstance(snapshot,EncryptedSnapshot):
        raise SyncError("拒绝同步未经验证的文件。")
    data=snapshot.data if snapshot is not None else None
    names = remote.list(data is not None and not base and not automatic)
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
            return Result("same",top)
        if data is None or take or (not force and base and matches(base,data)):
            return Result("pull",top,remote.get(top))
    if heads and not force and (len(heads)>1 or base!=heads[0]):
        return Result("conflict",heads=heads)
    if data is None:
        raise SyncError("请先在已同步设备上处理冲突。")
    if len(names)>=499:
        raise SyncError("已保留 499 个版本，请更换同步名后继续上传。")
    name = revision(data,heads)
    remote.put(name,snapshot)
    if remote.get(name)!=data:
        raise SyncError("云端回读校验失败，请稍后重试。")
    latest = tips(remote.list(False))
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
