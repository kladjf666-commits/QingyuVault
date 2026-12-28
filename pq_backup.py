"""Offline age backups. Only the Go adapter handles the raw age identity."""
import base64
import hashlib
import io
import json
from pathlib import Path
import re
import subprocess
import sys

from pykeepass import PyKeePass

from vault import LIMIT, Vault, write_file

_BASE = Path(__file__).resolve().parent
_DIR = _BASE if getattr(sys, "frozen", False) else _BASE / "build"
HELPER = _DIR / ("qingyu-age.exe" if sys.platform == "win32" else "qingyu-age")
MAX_BACKUP = LIMIT + 65536
AGE_HEADER = b"age-encryption.org/v1\n-> mlkem768x25519 "
KEY_HEADER = b"age-encryption.org/v1\n-> scrypt "


class BackupError(Exception):
    pass


def _read(path, limit):
    with path.open("rb") as stream:
        data = stream.read(limit + 1)
    if not data or len(data) > limit:
        raise BackupError("文件为空或超出大小限制。")
    return data


def _run(operation, data=b"", **fields):
    # No shell, PATH lookup, password arguments, logs or plaintext temp files.
    header = json.dumps(dict(Op=operation, **fields), ensure_ascii=False).encode()
    try:
        result = subprocess.run(
            [str(HELPER)], input=header + b"\n" + data, stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            timeout=60,
        )
    except (OSError, subprocess.TimeoutExpired):
        raise BackupError("后量子组件不可用或已超时，请检查安装。") from None
    if result.returncode or not result.stdout:
        raise BackupError({
            "generate": "密钥生成失败。",
            "seal": "备份失败，请确认选择了正确的后量子公钥。",
            "restore": "无法恢复，请检查私钥、恢复口令和备份文件是否匹配且完整。",
        }[operation])
    return result.stdout


def _recipient(raw):
    raw = raw.strip()
    if not re.fullmatch(rb"age1pq1[a-z0-9]{1952}", raw):
        raise BackupError("请选择青屿生成的单个后量子公钥文件（.agepub）。")
    return raw.decode("ascii")


def fingerprint(public):
    return hashlib.sha256(public.encode("ascii")).hexdigest()[:24].upper()


def read_public(path):
    return _recipient(_read(path, 4096))


def generate(folder, passphrase):
    if len(passphrase.strip()) < 12 or len(passphrase.encode()) > 1024:
        raise BackupError("恢复口令至少 12 个字符，最长 1024 字节。")
    public, _, secret = _run("generate", Passphrase=passphrase).partition(b"\n")
    recipient = _recipient(public)
    if not secret.startswith(KEY_HEADER):
        raise BackupError("未生成加密私钥。")
    name = "青屿-" + fingerprint(recipient)
    private_path = folder / (name + ".agekey.age")
    public_path = folder / (name + ".agepub")
    write_file(private_path, secret)
    try:
        write_file(public_path, public + b"\n")
    except OSError:
        raise BackupError("加密私钥已保存，但公钥写入失败。请换一个可写目录重新生成。") from None
    if _read(private_path, 4096) != secret or read_public(public_path) != recipient:
        raise BackupError("密钥文件写入后校验失败，请更换目录重新生成。")
    return public_path, private_path


def _verify(data, **credentials):
    if not 12 <= len(data) <= LIMIT or data[:8] != bytes.fromhex("03d9a29a67fb4bb5") or data[10:12] != b"\x04\0":
        raise BackupError("需要完整的 KDBX 4 加密库。")
    try:
        stream = io.BytesIO(data)
        kp = PyKeePass(stream, **credentials)
        if stream.tell() != len(data) or kp.version[0] != 4:
            raise ValueError
        return kp
    except Exception:
        raise BackupError("密码库验证失败，请检查备份时的主密码和文件完整性。") from None


def backup(vault, public, destination):
    if not isinstance(vault, Vault):
        raise BackupError("请先解锁密码库。")
    data = vault.data
    _verify(data, transformed_key=vault._key)
    encrypted = _run("seal", data, Recipient=_recipient(public.encode("ascii")))
    if not encrypted.startswith(AGE_HEADER) or len(encrypted) > MAX_BACKUP:
        raise BackupError("后量子备份格式错误。")
    write_file(destination, encrypted, limit=MAX_BACKUP)


def restore(source, private, passphrase, master, destination):
    encrypted = _read(source, MAX_BACKUP)
    secret = _read(private, 4096)
    if not encrypted.startswith(AGE_HEADER) or not secret.startswith(KEY_HEADER):
        raise BackupError("请分别选择后量子备份（.kdbx.age）和加密私钥（.agekey.age）。")
    if not passphrase or not master or len(passphrase.encode()) > 1024:
        raise BackupError("请填写恢复口令和备份时的主密码。")
    data = _run("restore", encrypted, Identity=base64.b64encode(secret).decode(), Passphrase=passphrase)
    verified = Vault(destination, data, _verify(data, password=master))
    write_file(destination, data)
    return verified
