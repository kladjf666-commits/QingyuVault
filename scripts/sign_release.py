"""Sign the release created from the exact version tag. Never writes a private key."""
import base64
import os
from pathlib import Path
import sys

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from release_info import ASSET, VERSION, metadata, payload, verify_manifest


def sign(directory,key,tag):
    if tag!="v"+VERSION:
        raise ValueError("Set VERSION in release_info.py before tagging")
    data=metadata((directory/ASSET).read_bytes())
    signed=payload(dict(data,signature=base64.b64encode(key.sign(payload(data))).decode()))
    verify_manifest(signed)
    (directory/"update.json").write_bytes(signed)
    (directory/"SHA256SUMS.txt").write_text(data["sha256"]+"  "+ASSET+"\n",encoding="ascii")


if __name__=="__main__":
    secret=base64.b64decode(os.environ.pop("QINGYU_RELEASE_KEY"),validate=True)
    sign(Path(sys.argv[1]),Ed25519PrivateKey.from_private_bytes(secret),sys.argv[2])

