"""QingyuVault signed release format. The public key is the trust anchor."""
import base64
import hashlib
import json
import re

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

VERSION = "1.3.2"
REPOSITORY = "kladjf666-commits/QingyuVault"
ASSET = "QingyuVault-windows-x64.exe"
PUBLIC_KEY = "b56c79c46b672dd7a13e7831fbb61456196e543b47698f66ce2d893b5bf08820"
MAX_BYTES = 150 * 1024 * 1024
BASE = f"https://github.com/{REPOSITORY}/releases"


def version_parts(value):
    if not isinstance(value,str) or not re.fullmatch(r"(?:0|[1-9][0-9]{0,5})(?:\.(?:0|[1-9][0-9]{0,5})){2}",value):
        raise ValueError("Invalid stable version")
    return tuple(map(int,value.split(".")))


def payload(data):
    return json.dumps(data,sort_keys=True,separators=(",",":")).encode("ascii")


def metadata(binary,version=VERSION):
    return dict(version=version,asset=ASSET,size=len(binary),sha256=hashlib.sha256(binary).hexdigest())


def verify_manifest(raw):
    if len(raw)>4096:
        raise ValueError("Manifest too large")
    parsed=json.loads(raw)
    signature=base64.b64decode(parsed.pop("signature"),validate=True)
    key=Ed25519PublicKey.from_public_bytes(bytes.fromhex(PUBLIC_KEY))
    key.verify(signature,payload(parsed))
    if (set(parsed)!={"version","asset","size","sha256"} or parsed["asset"]!=ASSET or
            type(parsed["size"]) is not int or not 0<parsed["size"]<=MAX_BYTES or
            not re.fullmatch("[a-f0-9]{64}",parsed["sha256"])):
        raise ValueError("Invalid metadata")
    version_parts(parsed["version"])
    return parsed


def verify_binary(raw,binary):
    data=verify_manifest(raw)
    if version_parts(data["version"])<=version_parts(VERSION):
        raise ValueError("Not a newer version")
    if data!=metadata(binary,data["version"]) or not binary.startswith(b"MZ"):
        raise ValueError("Release does not match manifest")
    return data

